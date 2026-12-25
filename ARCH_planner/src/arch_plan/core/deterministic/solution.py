"""Solution of a deterministic plan: per-agent actions read from a solved CP model.

``extract_solution`` reads the routes of a solved ``DeterministicCPModel``. The plan can
be written as a ``SequentialPlan`` text file::

    SequentialPlan:
        dotask(human1, harvest_row01, row01_start, row01_end) [00, 1530]
        move(human1, row01_end, row02_end) [1530, 1533]

``move`` lines are one per path travelled between tasks; ``dotask`` lines give the task
(run) with its entry and exit locations. Times are integer time units
(``1 / time_resolution`` minutes; seconds by default).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path as FilePath
from typing import Any, Literal

from arch_plan.core.deterministic.cp_model import DeterministicCPModel
from arch_plan.core.deterministic.problem import START, Visit, to_units


@dataclass(frozen=True)
class PlanAction:
    """One line of the plan: a move along a path or a task run, with its time interval."""

    kind: Literal["move", "dotask"]
    agent_id: str
    start_location: str
    end_location: str
    start: int
    end: int
    task: str | None = None

    def to_line(self) -> str:
        """The action as a SequentialPlan line, e.g. ``move(human1, a, b) [03, 04]``."""
        interval = f"[{self.start:02d}, {self.end:02d}]"
        if self.kind == "move":
            return f"move({self.agent_id}, {self.start_location}, {self.end_location}) {interval}"
        return f"dotask({self.agent_id}, {self.task}, {self.start_location}, {self.end_location}) {interval}"


@dataclass
class AgentMetrics:
    """Values of one agent in the plan, in JSON units (minutes, meters, fatigue units)."""

    end: float
    fatigue: float | None
    steps: float | None


@dataclass
class PlanSolution:
    """Actions, assignments and metrics of a solved deterministic plan."""

    actions: list[PlanAction]
    task_agent: dict[str, str]
    """Task run id -> agent id, for the runs that are done."""
    not_done: list[str]
    """Task runs that are not done (soft tasks and unused repetitions)."""
    agents: dict[str, AgentMetrics]
    timespan: float
    """Minutes."""
    objective: float
    """objective_deterministic_planning in JSON units."""
    status: str
    solve_time: float
    time_resolution: int = 60
    lateness: float = 0.0
    """Minutes the timespan goes past max_duration (only above 0 with a soft deadline)."""
    extra: dict[str, Any] = field(default_factory=dict)

    def to_plan_text(self) -> str:
        """The plan in ``SequentialPlan`` format, actions sorted by start time."""
        ordered = sorted(self.actions, key=lambda x: (x.start, x.agent_id, x.end))
        return "\n".join(["SequentialPlan:", *(f"    {action.to_line()}" for action in ordered)]) + "\n"

    def write_plan(self, file_path: str | FilePath) -> FilePath:
        """Write ``to_plan_text`` to ``file_path`` (folders are created) and return the path."""
        target = FilePath(file_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.to_plan_text(), encoding="utf-8")
        return target

    def summary(self) -> str:
        """Readable summary of the plan metrics."""
        lines = [
            f"status={self.status}  objective={self.objective:.2f}  timespan={self.timespan:.2f} min  lateness={self.lateness:.2f} min  "
            f"solve_time={self.solve_time:.2f}s  runs done={len(self.task_agent)}"
        ]
        for agent_id, m in self.agents.items():
            fatigue = "-" if m.fatigue is None else f"{m.fatigue:.2f}"
            steps = "-" if m.steps is None else f"{m.steps:.0f}"
            lines.append(f"  {agent_id:10s} end={m.end:7.2f} min  fatigue={fatigue:>8s}  steps={steps:>7s}")
        return "\n".join(lines)


def plan_output_path(mission_file: str | FilePath, file_name: str = "plan.txt") -> FilePath:
    """Where the plan of a mission JSON is saved: ``<json folder>/output_<json name>/plan.txt``."""
    mission_file = FilePath(mission_file)
    return mission_file.parent / f"output_{mission_file.stem}" / file_name


_PLAN_LINE = re.compile(r"^(move|dotask)\((.*)\)\s*\[\s*(\d+)\s*,\s*(\d+)\s*\]$")


def parse_plan_line(line: str) -> PlanAction:
    """Read one ``SequentialPlan`` line (the inverse of ``PlanAction.to_line``).

    Raises:
        ValueError: if the line is not a ``move`` or ``dotask`` action.
    """
    match = _PLAN_LINE.match(line.strip())
    if match is None:
        raise ValueError(f"Not a plan action: '{line.strip()}'")
    kind, arguments, start, end = match.groups()
    values = [value.strip() for value in arguments.split(",")]
    if kind == "move" and len(values) == 3:
        return PlanAction("move", values[0], values[1], values[2], int(start), int(end))
    if kind == "dotask" and len(values) == 4:
        return PlanAction("dotask", values[0], values[2], values[3], int(start), int(end), values[1])
    raise ValueError(f"Wrong number of arguments in plan action: '{line.strip()}'")


def parse_plan_text(text: str) -> list[PlanAction]:
    """Read the actions of a ``SequentialPlan`` text (header and blank lines are skipped).

    Raises:
        ValueError: if a line is neither the header, blank, nor a plan action.
    """
    lines = [line for line in text.splitlines() if line.strip()]
    if lines and lines[0].strip() == "SequentialPlan:":
        lines = lines[1:]
    return [parse_plan_line(line) for line in lines]


def _value(expression: Any) -> int:
    """Integer value of a solved cpmpy expression or of a constant."""
    return int(expression) if isinstance(expression, int) else int(expression.value())


def route_order(model: DeterministicCPModel, agent_id: str) -> list[Visit]:
    """Visits of an agent in route order, following the arcs set to 1 from its start visit."""
    order: list[Visit] = []
    current = model.start_visit(agent_id)
    while True:
        current = next(
            w for (u, w) in model.arcs(agent_id) if u == current and model.arc[agent_id, u, w].value()
        )
        if current.kind == START:
            return order
        order.append(current)


def move_actions(model: DeterministicCPModel, agent_id: str, start: str, end: str, departure: int) -> list[PlanAction]:
    """One ``move`` per path from ``start`` to ``end``, leaving at ``departure``."""
    problem = model.problem
    agent = model.mission.agents[agent_id]
    nodes = problem.route(agent_id, start, end).locations
    actions, elapsed = [], 0.0
    previous_time = departure
    for u, v in zip(nodes, nodes[1:], strict=False):
        elapsed += model.mission.locations.travel_time(agent, u, v)
        arrive = departure + to_units(elapsed, problem.time_resolution)
        actions.append(PlanAction("move", agent_id, u, v, previous_time, arrive))
        previous_time = arrive
    return actions


def run_label(model: DeterministicCPModel, run_id: str) -> str:
    """Task name shown in the plan: the task id, with ``#k`` for runs of repeatable tasks."""
    return run_id


def agent_actions(model: DeterministicCPModel, agent_id: str) -> tuple[list[PlanAction], list[str]]:
    """Moves and task runs of one agent, and the runs it does."""
    actions: list[PlanAction] = []
    runs: list[str] = []
    location = model.mission.agents[agent_id].initial_location
    departure = model.problem.available_at(agent_id)
    for v in route_order(model, agent_id):
        actions.extend(move_actions(model, agent_id, location, v.entry, departure))
        start, finish = _value(model.start_of(v)), _value(model.finish_of(v))
        actions.append(PlanAction("dotask", agent_id, v.entry, v.exit, start, finish, run_label(model, v.run_id)))
        runs.append(v.run_id)
        location, departure = v.exit, finish
    return actions, runs


def agent_metrics(model: DeterministicCPModel, agent_id: str) -> AgentMetrics:
    """End time, fatigue and steps of an agent, back in JSON units."""
    scale = model.scale
    tracks_fatigue = agent_id in model.fatigue_agents()
    tracks_steps = agent_id in model.steps_agents()
    return AgentMetrics(
        end=_value(model.agent_end[agent_id]) / scale,
        fatigue=_value(model.agent_fatigue(agent_id)) / scale if tracks_fatigue else None,
        steps=_value(model.agent_total_steps(agent_id)) / scale if tracks_steps else None,
    )


def extract_solution(model: DeterministicCPModel, objective: int, status: str, solve_time: float) -> PlanSolution:
    """Read actions, assignments and metrics from a solved model.

    Args:
        model: The CP model whose variables hold the solved values.
        objective: Objective value reported by the solver (integer, scaled).
        status: Solver exit status, e.g. "OPTIMAL" or "FEASIBLE".
        solve_time: Wall-clock solve time in seconds.
    """
    actions: list[PlanAction] = []
    task_agent: dict[str, str] = {}
    for agent_id in model.agent_ids:
        agent_plan, runs = agent_actions(model, agent_id)
        actions.extend(agent_plan)
        task_agent.update({run: agent_id for run in runs})
    return PlanSolution(
        actions=actions,
        task_agent=task_agent,
        not_done=[r for r in model.run_ids if r not in task_agent],
        agents={a: agent_metrics(model, a) for a in model.agent_ids},
        timespan=_value(model.timespan) / model.scale,
        objective=objective / model.objective_scale(),
        status=status,
        solve_time=solve_time,
        time_resolution=model.scale,
        lateness=_value(model.lateness) / model.scale,
    )
