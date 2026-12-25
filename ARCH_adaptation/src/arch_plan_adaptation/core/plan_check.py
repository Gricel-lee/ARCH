"""Check that a plan still meets the mission constraints that depend on time.

* **Dependencies**: a task starts after the tasks it depends on have ended.
* **Items**: the stock of an item at a location never goes below 0. Items are consumed when a
  task starts and produced when it ends.
* **Shared paths**: two agents never do tasks on the same path at the same time (if the mission
  has ``no_shared_paths``).
* **Deadline**: the mission ends by ``max_duration``.

Who does which task is not checked: a shift does not change it. The rules are those of the
planner, read from the mission JSON.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from itertools import combinations
from typing import Any

from arch_plan_adaptation.core.plan_text import PlanAction, minutes_to_units, units_to_minutes
from arch_plan_adaptation.core.task_paths import TaskPaths

Mission = Mapping[str, Any]


def broken_constraints(mission: Mission, before: Iterable[PlanAction], after: Iterable[PlanAction]) -> list[str]:
    """What the changed plan ``after`` does not meet, one sentence each (empty: the plan is valid).

    Args:
        mission: The mission JSON both plans were made for.
        before: The plan before the change; only used for the deadline.
        after: The plan to check.
    """
    runs = _task_runs(after)
    return [
        *broken_dependencies(mission, runs),
        *missing_items(mission, runs),
        *shared_paths(mission, runs),
        *missed_deadline(mission, _task_runs(before), runs),
    ]


def mission_end(actions: Iterable[PlanAction]) -> int:
    """End of the last task run, in plan units."""
    return max((run.end for run in _task_runs(actions)), default=0)


def lateness(mission: Mission, actions: Iterable[PlanAction]) -> int:
    """Time the plan goes past ``max_duration``, in plan units (0 if it is on time)."""
    return max(0, mission_end(actions) - minutes_to_units(mission["constraints"]["max_duration"]))


# ----------------------------------------------------------------------
# One function per constraint
# ----------------------------------------------------------------------


def broken_dependencies(mission: Mission, runs: Sequence[PlanAction]) -> list[str]:
    """Task runs that start before a task they depend on has ended."""
    last_run: dict[str, PlanAction] = {}
    for run in sorted(runs, key=lambda r: r.end):
        last_run[run.task_id or ""] = run
    broken = []
    for run in runs:
        for task_id in sorted(tasks_before(mission, run.task_id or "")):
            previous = last_run.get(task_id)
            if previous is not None and previous.end > run.start:
                broken.append(
                    f"{run.task} starts at {_minute(run.start)}, before {previous.task} ends at {_minute(previous.end)}"
                )
    return broken


def missing_items(mission: Mission, runs: Sequence[PlanAction]) -> list[str]:
    """Task runs that start without the items they consume."""
    stock = {
        (location["id"], item): count
        for location in mission["locations"]
        for item, count in location.get("initial_stock", {}).items()
    }
    missing = []
    for _, is_start, run in _starts_and_ends(runs):
        task = task_definition(mission, run)
        place = run.start_location if is_start else run.end_location
        for item, count in task.get("consumes" if is_start else "produces", {}).items():
            left = stock.get((place, item), 0) + (-count if is_start else count)
            stock[place, item] = left
            if is_start and left < 0:
                missing.append(f"{run.task} starts at {_minute(run.start)} without enough '{item}' at {place}")
    return missing


def shared_paths(mission: Mission, runs: Sequence[PlanAction]) -> list[str]:
    """Pairs of task runs of two agents on the same path at the same time."""
    if not mission["constraints"].get("no_shared_paths", True):
        return []
    paths = TaskPaths(mission)
    clashes = []
    for a, b in combinations(runs, 2):
        if a.agent_id == b.agent_id or a.end <= b.start or b.end <= a.start:
            continue
        common = paths.used_by(a) & paths.used_by(b)
        if common:
            clashes.append(
                f"{a.task} and {b.task} use path {', '.join(sorted(common))} at the same time, "
                f"from {_minute(max(a.start, b.start))}"
            )
    return clashes


def missed_deadline(mission: Mission, before: Sequence[PlanAction], after: Sequence[PlanAction]) -> list[str]:
    """The deadline, if the changed plan ends after it.

    With a soft deadline, a plan that was already late before the change may end later.
    """
    if lateness(mission, after) == 0:
        return []
    is_soft = mission["constraints"].get("deadline_formulation", "hard") == "soft"
    if is_soft and lateness(mission, before) > 0:
        return []
    limit = mission["constraints"]["max_duration"]
    return [f"the mission ends at {_minute(mission_end(after))}, after max_duration ({limit:g} min)"]


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------


def _task_runs(actions: Iterable[PlanAction]) -> list[PlanAction]:
    """The task runs of a plan, by start time."""
    return sorted((a for a in actions if a.is_task), key=lambda a: a.start)


def task_definition(mission: Mission, run: PlanAction) -> Mapping[str, Any]:
    """Definition of the task of a run.

    Raises:
        ValueError: if the mission has no such task.
    """
    for task in mission["tasks"]:
        if task["id"] == run.task_id:
            return task
    raise ValueError(f"The plan has task '{run.task_id}', which is not in the mission")


def tasks_before(mission: Mission, node: str) -> set[str]:
    """Tasks a node depends on; a virtual task stands for the tasks it depends on itself."""
    task_ids = {task["id"] for task in mission["tasks"]}
    graph = mission.get("task_graph", {})
    tasks: set[str] = set()
    to_visit = list(graph.get(node, {}).get("depends_on", []))
    while to_visit:
        dependency = to_visit.pop()
        if dependency in task_ids:
            tasks.add(dependency)
        else:
            to_visit.extend(graph.get(dependency, {}).get("depends_on", []))
    return tasks


def _starts_and_ends(runs: Iterable[PlanAction]) -> list[tuple[int, bool, PlanAction]]:
    """(time, is it a start, run) in time order. At the same time, ends come first."""
    events = [(run.start, True, run) for run in runs] + [(run.end, False, run) for run in runs]
    return sorted(events, key=lambda event: event[:2])


def _minute(units: int) -> str:
    """A plan time in words: ``minute 42.5``."""
    return f"minute {units_to_minutes(units):.1f}"
