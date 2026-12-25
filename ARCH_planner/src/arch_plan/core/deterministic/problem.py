"""Planning problem extracted from a ``Mission``, ready to be turned into constraints.

Everything the constraint model needs is computed here as integers (CP-SAT is
integer-only):

* task runs: one per task, or ``max_repetitions`` runs for repeatable tasks;
* visits: per agent, one per (task run, direction) it may do, plus its start visit;
* per agent and pair of locations: travel time, steps and height change;
* per visit: task time, fatigue, steps and height change;
* per agent: the time it becomes available (``available_at``);
* per location and item: the initial stock.

Time is counted in integer units of ``1 / time_resolution`` minutes (default: seconds).
Fatigue, steps and height change are scaled by the same ``time_resolution`` so that an
objective that mixes them keeps its relative weights (see ``DeterministicCPModel``).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from arch_plan.core.mission_loader import Agent, Mission, Route, Task, TaskCapability

START = "start"
TASK = "task"


@dataclass(frozen=True)
class TaskRun:
    """One execution of a task. Repeatable tasks have runs 1..max_repetitions."""

    id: str
    task_id: str
    run: int
    repeated: bool

    @property
    def is_first(self) -> bool:
        """True for the first (or only) run of a task."""
        return self.run == 1


@dataclass(frozen=True)
class Visit:
    """A possible stop on one agent's route: its start, or a task run in one direction."""

    name: str
    kind: str
    agent_id: str
    run_id: str | None
    entry: str
    exit: str


def to_units(value: float, scale: int) -> int:
    """Round ``value * scale`` up to an integer (tiny float errors are ignored)."""
    return math.ceil(value * scale - 1e-9)


def to_scaled(value: float, scale: int) -> int:
    """Round ``value * scale`` to the nearest integer."""
    return round(value * scale)


class PlanningProblem:
    """A mission plus the integer data its constraint model needs."""

    def __init__(self, mission: Mission, time_resolution: int = 60) -> None:
        """Compute task runs, routes and visits.

        Args:
            mission: The validated mission.
            time_resolution: Integer time units per minute (60 = seconds).
        """
        self.mission: Mission = mission
        self.time_resolution: int = time_resolution
        self.runs: dict[str, TaskRun] = self._task_runs()
        self.routes: dict[str, dict[tuple[str, str], Route]] = {
            agent_id: self._agent_routes(agent) for agent_id, agent in mission.agents.items()
        }
        self.visits: dict[str, list[Visit]] = {
            agent_id: self._agent_visits(agent) for agent_id, agent in mission.agents.items()
        }

    # ------------------------------------------------------------------
    # Tasks and runs
    # ------------------------------------------------------------------

    def _task_runs(self) -> dict[str, TaskRun]:
        """One run per task, ``max_repetitions`` runs for repeatable tasks."""
        runs: dict[str, TaskRun] = {}
        for task in self.mission.spec.tasks:
            repeated = task.max_repetitions > 1
            for k in range(1, task.max_repetitions + 1):
                run_id = f"{task.id}#{k}" if repeated else task.id
                runs[run_id] = TaskRun(id=run_id, task_id=task.id, run=k, repeated=repeated)
        return runs

    def task(self, run_id: str) -> Task:
        """The task of a run."""
        return self.mission.tasks[self.runs[run_id].task_id]

    def runs_of(self, task_id: str) -> list[TaskRun]:
        """Runs of a task, in run order."""
        return [r for r in self.runs.values() if r.task_id == task_id]

    def predecessors(self, task_id: str) -> tuple[str, ...]:
        """Tasks (not virtual) that ``task_id`` depends on directly."""
        node = self.mission.task_graph[task_id]
        return tuple(d for d in node.depends_on if d in self.mission.tasks)

    def legs(self, task: Task) -> list[tuple[str, str]]:
        """Possible (entry, exit) locations of a task.

        Interchangeable tasks can go both ways. A task that starts at its predecessor's
        end may start at any exit of its predecessors.
        """
        if task.starts_at_predecessor_end:
            entries = {
                exit_
                for predecessor in self.predecessors(task.id)
                for _, exit_ in self.legs(self.mission.tasks[predecessor])
            }
            return [(entry, task.end_location) for entry in sorted(entries) if entry != task.end_location]
        legs = [(task.start_location, task.end_location)]
        if task.start_end_location_interchangeable:
            legs.append((task.end_location, task.start_location))
        return legs

    # ------------------------------------------------------------------
    # Agents
    # ------------------------------------------------------------------

    def can_take(self, agent: Agent, task: Task) -> bool:
        """Capability, min_assignment_probability and capacity allow ``agent`` to do ``task``."""
        capability = agent.capability(task.task_type)
        if capability is None:
            return False
        if capability.probability_of_success < self.mission.constraints.min_assignment_probability:
            return False
        return all(agent.capacity.get(item, amount) >= amount for item, amount in task.consumes.items())

    def _agent_routes(self, agent: Agent) -> dict[tuple[str, str], Route]:
        """Fastest route between every pair of mission locations the agent can travel."""
        routes: dict[tuple[str, str], Route] = {}
        for start in self.mission.locations.graph.nodes:
            for end, route in self.mission.locations.routes_from(agent, start).items():
                routes[start, end] = route
        return routes

    def reachable(self, agent_id: str, start: str, end: str) -> bool:
        """True if the agent can travel from ``start`` to ``end``."""
        return (start, end) in self.routes[agent_id]

    def _agent_visits(self, agent: Agent) -> list[Visit]:
        """Start visit, then one visit per (task run, direction) the agent can take and reach."""
        start = agent.initial_location
        visits = [Visit(f"start({agent.id})", START, agent.id, None, start, start)]
        for run in self.runs.values():
            task = self.mission.tasks[run.task_id]
            if not self.can_take(agent, task):
                continue
            for entry, exit_ in self.legs(task):
                if self.reachable(agent.id, start, entry) and self.reachable(agent.id, entry, exit_):
                    name = f"{run.id}[{entry}->{exit_}]"
                    visits.append(Visit(name, TASK, agent.id, run.id, entry, exit_))
        return visits

    # ------------------------------------------------------------------
    # Integer data
    # ------------------------------------------------------------------

    @property
    def deadline(self) -> int:
        """max_duration in time units."""
        return to_units(self.mission.constraints.max_duration, self.time_resolution)

    @property
    def horizon(self) -> int:
        """Upper bound of every time in the model.

        With a hard deadline it is the deadline. With a soft deadline it is the larger of
        the deadline and the time to do every task run one at a time, once every agent is
        available (``latest_available_at + sequential_bound``).
        """
        if self.mission.constraints.deadline_formulation == "hard":
            return self.deadline
        return max(self.deadline, self.latest_available_at() + self.sequential_bound())

    def sequential_bound(self) -> int:
        """Time units to do every task run one after another, each by its slowest visit.

        Each run counts the longest travel of its agent to the run's entry plus the task
        time, so any assignment executed one run at a time ends within this bound.
        """
        slowest: dict[str, int] = {}
        for agent_id, visits in self.visits.items():
            longest_travel = self.longest_travel_to(agent_id)
            for v in visits:
                if v.run_id is not None:
                    cost = longest_travel[v.entry] + self.task_time(v)
                    slowest[v.run_id] = max(slowest.get(v.run_id, 0), cost)
        return sum(slowest.values())

    def available_at(self, agent_id: str) -> int:
        """Time units at which the agent can first move or start a task."""
        return to_units(self.mission.agents[agent_id].available_at, self.time_resolution)

    def latest_available_at(self) -> int:
        """Time units at which the last agent becomes available."""
        return max((self.available_at(agent_id) for agent_id in self.mission.agents), default=0)

    def initial_stock(self, location: str, item: str) -> int:
        """Items of type ``item`` at ``location`` when the mission starts."""
        return self.mission.spec.location_by_id[location].initial_stock.get(item, 0)

    def longest_travel_to(self, agent_id: str) -> dict[str, int]:
        """Per location, the longest travel time (units) of the agent to it from any location."""
        longest: dict[str, int] = {}
        for (start, end) in self.routes[agent_id]:
            longest[end] = max(longest.get(end, 0), self.travel_time(agent_id, start, end))
        return longest

    def route(self, agent_id: str, start: str, end: str) -> Route:
        """Fastest route of an agent between two locations (empty route if they are equal)."""
        return self.routes[agent_id][start, end]

    def travel_time(self, agent_id: str, start: str, end: str) -> int:
        """Time units to move between tasks from ``start`` to ``end``."""
        return to_units(self.route(agent_id, start, end).travel_time, self.time_resolution)

    def travel_steps(self, agent_id: str, start: str, end: str) -> int:
        """Steps (scaled) when moving between tasks from ``start`` to ``end``."""
        return self.route(agent_id, start, end).steps * self.time_resolution

    def travel_height(self, agent_id: str, start: str, end: str) -> int:
        """Height change (ascent + descent, scaled) when moving from ``start`` to ``end``."""
        return to_scaled(self.route(agent_id, start, end).altitude_travelled, self.time_resolution)

    def task_time(self, visit: Visit) -> int:
        """Time units to do the visit's task run: duration_per_meter * route length."""
        capability = self._capability(visit)
        length = self.route(visit.agent_id, visit.entry, visit.exit).length_m
        return to_units(capability.duration_per_meter * length, self.time_resolution)

    def task_fatigue(self, visit: Visit) -> int:
        """Fatigue (scaled) of the visit's task run: fatigue_per_meter * route length."""
        capability = self._capability(visit)
        length = self.route(visit.agent_id, visit.entry, visit.exit).length_m
        return to_scaled(capability.fatigue_per_meter * length, self.time_resolution)

    def task_steps(self, visit: Visit) -> int:
        """Steps (scaled) of the visit's task route."""
        return self.travel_steps(visit.agent_id, visit.entry, visit.exit)

    def task_height(self, visit: Visit) -> int:
        """Height change (scaled) of the visit's task route."""
        return self.travel_height(visit.agent_id, visit.entry, visit.exit)

    def path_ids(self, visit: Visit) -> set[str]:
        """Paths the agent uses while doing the visit's task run."""
        return set(self.route(visit.agent_id, visit.entry, visit.exit).path_ids)

    def _capability(self, visit: Visit) -> TaskCapability:
        """Capability of the visit's agent for its task."""
        assert visit.run_id is not None
        return self.mission.capability(visit.agent_id, self.runs[visit.run_id].task_id)
