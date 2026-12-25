"""Mission JSON of what is left to do after a task failure, as an ordinary mission for the planner.

The planner never learns that something failed: the new mission only describes the state of
the world when each agent becomes free, on the original clock (times are not shifted).

* **Tasks.** Executed tasks are removed. A repeatable task keeps the runs that are left.
  The failed task stays.
* **Task graph.** Dependencies on executed tasks are met, so they are dropped. A virtual
  task whose dependencies are met is dropped too. When one task of an XOR is executed, the
  other tasks of that XOR must not be done: they are removed.
* **Tasks that start at their predecessor's end.** If the predecessor was executed, the task
  starts where that predecessor ended.
* **Agents.** ``initial_location`` and ``available_at``: where and when the agent is free.
* **Items.** Items produced and consumed by executed tasks change the ``initial_stock`` of
  their locations.

``remaining_plan`` names the task runs of the plan left to do as in the remaining mission.
``with_retries_left`` lowers the retries of tasks that already failed, for a new Pareto front, and
``with_probability`` sets the probability of success of one agent for one task (C4).

Not updated: ``init_fatigue``, ``init_steps`` and ``battery_level`` keep their values.
"""

from __future__ import annotations

import copy
from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any

from arch_plan_adaptation.core.plan_split import PlanSplit
from arch_plan_adaptation.core.plan_text import PlanAction, run_name, units_to_minutes

Mission = dict[str, Any]


def remaining_mission(mission: Mission, split: PlanSplit) -> Mission:
    """The mission of the tasks left to do after the failure (``mission`` is not changed).

    Args:
        mission: The mission JSON the plan was made for.
        split: The plan of ``mission`` split at the failure time.
    """
    result = copy.deepcopy(mission)
    definitions = {task["id"]: task for task in mission["tasks"]}
    executed_tasks = [a for a in split.executed_tasks() if a.task_id in definitions]
    executed_runs = Counter(a.task_id for a in executed_tasks)
    graph = _TaskGraph(result, executed_runs)
    result["tasks"] = _remaining_tasks(result, executed_runs, graph.forbidden_tasks())
    result["task_graph"] = graph.remaining_entries(set(_task_ids(result)))
    _start_where_predecessors_ended(result, mission.get("task_graph", {}), executed_tasks)
    _place_agents(result, split)
    _add_stock_of_executed_tasks(result, executed_tasks, definitions)
    return result


def remaining_plan(split: PlanSplit, mission: Mission) -> list[PlanAction]:
    """Task runs of the split's remaining part, named as in ``mission`` (the remaining mission).

    Runs of repeatable tasks are numbered again (``#1``, ``#2``, ...) in time order, since the
    remaining mission has fewer runs. Retry numbers are dropped: a retry is a run like any other.
    """
    tasks = {task["id"]: task for task in mission["tasks"]}
    runs: Counter[str] = Counter()
    plan = []
    for action in sorted(split.remaining, key=lambda a: a.start):
        task_id = action.task_id
        if task_id not in tasks:
            continue
        runs[task_id] += 1
        plan.append(action.renamed(run_name(task_id, runs[task_id], _is_repeatable(tasks[task_id]))))
    return plan


def capability(mission: Mission, agent_id: str, task_id: str) -> dict[str, Any]:
    """The capability of an agent for the type of a task.

    Raises:
        ValueError: if the agent or the task does not exist, or the agent cannot do the task.
    """
    agent = next((a for a in mission["agents"] if a["id"] == agent_id), None)
    task = next((t for t in mission["tasks"] if t["id"] == task_id), None)
    if agent is None:
        raise ValueError(f"The mission has no agent '{agent_id}'")
    if task is None:
        raise ValueError(f"The mission has no task '{task_id}'")
    for entry in agent["tasks"]:
        if entry["id"] == task["task_type"]:
            return entry
    raise ValueError(f"Agent '{agent_id}' cannot do task '{task_id}' (task type '{task['task_type']}')")


def with_probability(mission: Mission, agent_id: str, task_id: str, probability: float) -> Mission:
    """The mission where ``agent_id`` succeeds in ``task_id`` with ``probability``.

    Probabilities are set per agent and task type, so a task that shares its type with other
    tasks gets a type of its own (``<type>_<task>``), and only that agent's capability changes.

    Raises:
        ValueError: if the agent or the task does not exist, or the agent cannot do the task.
    """
    capability(mission, agent_id, task_id)
    result = copy.deepcopy(mission)
    task = next(t for t in result["tasks"] if t["id"] == task_id)
    _own_task_type(result, task)
    capability(result, agent_id, task_id)["probability_of_success"] = probability
    return result


def with_retries_left(mission: Mission, failures: Mapping[str, int]) -> Mission:
    """The mission where a task that failed X times may retry at most ``max(0, N - X)`` more times.

    N is the ``number_of_retries`` of the agent that does the task. Retries are set per agent
    and task type, so a failed task that shares its type with other tasks gets a type of its
    own (``<type>_<task>``), with the same capabilities and fewer retries.

    Args:
        mission: The mission JSON (not changed).
        failures: Failures per task id.
    """
    result = copy.deepcopy(mission)
    tasks = {task["id"]: task for task in result["tasks"]}
    for task_id, count in failures.items():
        if count > 0 and task_id in tasks:
            task_type = _own_task_type(result, tasks[task_id])
            for capability in _capabilities_of(result, task_type):
                capability["number_of_retries"] = max(0, capability.get("number_of_retries", 0) - count)
    return result


# ----------------------------------------------------------------------
# Tasks
# ----------------------------------------------------------------------


def _task_ids(mission: Mission) -> list[str]:
    """Ids of the tasks of a mission."""
    return [task["id"] for task in mission["tasks"]]


def _is_repeatable(task: Mapping[str, Any]) -> bool:
    """True if the task has several runs."""
    return task.get("max_repetitions", 1) > 1


def _remaining_tasks(mission: Mission, executed: Counter[str], forbidden: set[str]) -> list[dict[str, Any]]:
    """Tasks with runs left: not executed (repeatable: runs not used yet), and not forbidden."""
    remaining = []
    for task in mission["tasks"]:
        runs_left = task.get("max_repetitions", 1) - executed[task["id"]]
        if runs_left <= 0 or task["id"] in forbidden:
            continue
        if _is_repeatable(task):
            task["max_repetitions"] = runs_left
        remaining.append(task)
    return remaining


def _own_task_type(mission: Mission, task: dict[str, Any]) -> str:
    """The task type of ``task``, made its own if other tasks share it."""
    task_type = task["task_type"]
    if sum(1 for t in mission["tasks"] if t["task_type"] == task_type) == 1:
        return task_type
    own_type = f"{task_type}_{task['id']}"
    mission["task_types"].append({"id": own_type, "description": f"{task_type}, only for {task['id']}"})
    for capability in list(_capabilities_of(mission, task_type)):
        # identity, not ==: two agents (e.g. two identical drones) can have equal capabilities
        agent = next(a for a in mission["agents"] if any(c is capability for c in a["tasks"]))
        agent["tasks"].append({**copy.deepcopy(capability), "id": own_type})
    task["task_type"] = own_type
    return own_type


def _capabilities_of(mission: Mission, task_type: str) -> list[dict[str, Any]]:
    """Capabilities of every agent for ``task_type``."""
    return [c for agent in mission["agents"] for c in agent["tasks"] if c["id"] == task_type]


# ----------------------------------------------------------------------
# Task graph
# ----------------------------------------------------------------------


class _TaskGraph:
    """The task graph of a mission, with the tasks executed so far."""

    def __init__(self, mission: Mission, executed: Counter[str]) -> None:
        """Read the task graph of ``mission``; ``executed`` counts the executed runs per task."""
        self.entries: dict[str, dict[str, Any]] = mission.get("task_graph", {})
        self.task_ids: set[str] = set(_task_ids(mission))
        self.executed: set[str] = {task_id for task_id, runs in executed.items() if runs > 0}
        self._met: dict[str, bool] = {}

    def is_met(self, node: str) -> bool:
        """True if a task was executed, or if a virtual task's dependencies are met (AND: all, XOR: one)."""
        if node not in self._met:
            self._met[node] = self._compute_met(node)
        return self._met[node]

    def _compute_met(self, node: str) -> bool:
        """``is_met`` without the cache."""
        if node in self.task_ids:
            return node in self.executed
        entry = self.entries.get(node)
        if entry is None:
            return False
        met = [self.is_met(d) for d in entry.get("depends_on", [])]
        return any(met) if _is_xor(entry) else all(met)

    def forbidden_tasks(self) -> set[str]:
        """Tasks that must not be done: the other tasks of an XOR one of whose tasks is met."""
        forbidden = set()
        for entry in self.entries.values():
            depends_on = entry.get("depends_on", [])
            if _is_xor(entry) and any(self.is_met(d) for d in depends_on):
                forbidden |= {d for d in depends_on if d in self.task_ids and not self.is_met(d)}
        return forbidden

    def remaining_entries(self, remaining_tasks: set[str]) -> dict[str, dict[str, Any]]:
        """Task graph of the remaining mission: met dependencies and nodes are dropped."""
        graph = {}
        for node, entry in self.entries.items():
            if self.is_met(node) or (node in self.task_ids and node not in remaining_tasks):
                continue
            depends_on = [d for d in entry.get("depends_on", []) if self._still_needed(d, remaining_tasks)]
            if depends_on:
                graph[node] = {**entry, "depends_on": depends_on}
        return graph

    def _still_needed(self, node: str, remaining_tasks: set[str]) -> bool:
        """True if a dependency is not met yet and still exists in the remaining mission."""
        if self.is_met(node):
            return False
        return node in remaining_tasks or (node not in self.task_ids and node in self.entries)


def _is_xor(entry: Mapping[str, Any]) -> bool:
    """True for an XOR dependency."""
    return entry.get("dependency_type", "AND") == "XOR"


def _start_where_predecessors_ended(
    mission: Mission, original_graph: Mapping[str, Any], executed_tasks: Iterable[PlanAction]
) -> None:
    """A task that starts at its predecessor's end, and whose predecessors are no longer in the
    mission, starts where its last executed predecessor ended."""
    ended_at = {a.task_id: a.end_location for a in sorted(executed_tasks, key=lambda a: a.end)}
    remaining = set(_task_ids(mission))
    for task in mission["tasks"]:
        predecessors = original_graph.get(task["id"], {}).get("depends_on", [])
        if not task.get("starts_at_predecessor_end") or any(p in remaining for p in predecessors):
            continue
        executed = [p for p in predecessors if p in ended_at]
        if executed:
            task["start_location"] = ended_at[executed[-1]]
            task["starts_at_predecessor_end"] = False


# ----------------------------------------------------------------------
# Agents and items
# ----------------------------------------------------------------------


def _place_agents(mission: Mission, split: PlanSplit) -> None:
    """Every agent starts where and when it is free: never before the failure time."""
    for agent in mission["agents"]:
        state = split.agents.get(agent["id"])
        if state is not None and state.location is not None:
            agent["initial_location"] = state.location
        free_at = state.free_at if state is not None else split.time
        agent["available_at"] = max(units_to_minutes(free_at), agent.get("available_at", 0))


def _add_stock_of_executed_tasks(
    mission: Mission, executed_tasks: Iterable[PlanAction], definitions: Mapping[str, Mapping[str, Any]]
) -> None:
    """Initial stock of each location: what was there, plus what executed tasks produced there,
    minus what they consumed there (at the locations where they started and ended)."""
    stock: Counter[tuple[str, str]] = Counter()
    for location in mission["locations"]:
        for item, count in location.get("initial_stock", {}).items():
            stock[location["id"], item] += count
    for action in executed_tasks:
        task = definitions[action.task_id or ""]
        for item, count in task.get("consumes", {}).items():
            stock[action.start_location, item] -= count
        for item, count in task.get("produces", {}).items():
            stock[action.end_location, item] += count
    for location in mission["locations"]:
        items = {item: count for (loc, item), count in sorted(stock.items()) if loc == location["id"] and count > 0}
        if items:
            location["initial_stock"] = items
        else:
            location.pop("initial_stock", None)
