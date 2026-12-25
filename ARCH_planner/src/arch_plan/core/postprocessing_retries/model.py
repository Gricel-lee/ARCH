"""CPMpy model of a plan with retries: same agents, same task order, new start and end times.

The model wraps ``DeterministicCPModel`` (composition) and reuses its constraint families:

* kept as they are (hard): assignment, repetitions, route_flow, visit_order, travel_times,
  mission_end and the lateness definition (deadline);
* replaced: task_durations becomes ``retry_durations`` (n retries make a task run take
  (n + 1) x its time);
* added (hard): ``fixed_assignment`` and ``fixed_order`` (each agent does the task runs of the
  plan, in the plan's order and direction), and ``no_earlier_than_plan`` (retries only
  push task runs later: no task run starts earlier than in the plan);
* made soft: the mission constraints dependencies, predecessor_start, item_stock and
  no_shared_paths (one flag per constraint), and the deadline (one flag per task run that
  ends after max_duration).

The objective is lexicographic: first the number of violated mission constraints, then the
number of task runs that end after max_duration, then start every task run as early as
possible.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import cpmpy as cp

from arch_plan.core.deterministic.cp_model import DeterministicCPModel, Expr
from arch_plan.core.deterministic.problem import PlanningProblem, Visit
from arch_plan.core.deterministic.solution import PlanAction


@dataclass(frozen=True)
class SoftConstraint:
    """A mission constraint and the flag that is 1 when the solution meets it."""

    family: str
    constraint: Expr
    holds: Expr


@dataclass(frozen=True)
class PlannedVisit:
    """A task run of the plan: the visit of the model that does it, and the plan action."""

    visit: Visit
    action: PlanAction


class ExtendedHorizon:
    """A ``PlanningProblem`` with a longer horizon; every other attribute is the problem's own.

    Retries make a plan longer than the deterministic horizon (which is ``max_duration`` for a
    hard deadline), so the times of the model need a larger upper bound.
    """

    def __init__(self, problem: PlanningProblem, horizon: int) -> None:
        """Wrap ``problem`` with ``horizon`` as the upper bound of every time."""
        self._problem: PlanningProblem = problem
        self._horizon: int = horizon

    @property
    def horizon(self) -> int:
        """Upper bound of every time in the model, in time units."""
        return self._horizon

    def __getattr__(self, name: str) -> Any:
        """Every other attribute comes from the wrapped problem."""
        return getattr(self._problem, name)


def planned_visits(problem: PlanningProblem, actions: Sequence[PlanAction]) -> dict[str, list[PlannedVisit]]:
    """Per agent, the visits of the model that do the plan's task runs, in time order.

    Raises:
        ValueError: if a task run of the plan (agent, run, direction) is not a visit of the
            model, e.g. the plan was made for another version of the mission.
    """
    by_key = {
        (v.agent_id, v.run_id, v.entry, v.exit): v for visits in problem.visits.values() for v in visits
    }
    per_agent: dict[str, list[PlannedVisit]] = {}
    for action in sorted(actions, key=lambda a: (a.start, a.end)):
        if action.kind != "dotask":
            continue
        key = (action.agent_id, action.task, action.start_location, action.end_location)
        if key not in by_key:
            raise ValueError(
                f"Plan action {action.to_line()} does not match the mission: no such agent, task run or direction"
            )
        per_agent.setdefault(action.agent_id, []).append(PlannedVisit(by_key[key], action))
    return per_agent


def retry_horizon(problem: PlanningProblem, actions: Sequence[PlanAction], retries: Mapping[str, int]) -> int:
    """Upper bound of the plan with retries: the latest of the deterministic horizon and the
    plan's end, plus the time of every retry (each retry delays the rest of the plan at most
    by its own time)."""
    visits = planned_visits(problem, actions)
    extra = sum(
        retries.get(p.action.task or "", 0) * problem.task_time(p.visit)
        for planned in visits.values()
        for p in planned
    )
    plan_end = max((a.end for a in actions), default=0)
    return max(problem.horizon, problem.deadline, plan_end) + extra


class RetryCPModel:
    """CPMpy model of a plan with retries, one constraint family per method."""

    def __init__(
        self,
        problem: PlanningProblem,
        actions: Sequence[PlanAction],
        retries: Mapping[str, int],
        no_shared_paths: bool | None = None,
    ) -> None:
        """Create the variables.

        Args:
            problem: Mission plus integer data (same ``time_resolution`` as the plan's times).
            actions: The plan (moves and task runs); only the task runs are used.
            retries: Retries per task run of the plan (missing runs get 0).
            no_shared_paths: Override the mission's no_shared_paths constraint (None = keep it).

        Raises:
            ValueError: if the plan does not match the mission (see ``planned_visits``).
        """
        self.problem: PlanningProblem = problem
        self.actions: list[PlanAction] = list(actions)
        self.retries: dict[str, int] = dict(retries)
        self.planned: dict[str, list[PlannedVisit]] = planned_visits(problem, self.actions)
        horizon = retry_horizon(problem, self.actions, self.retries)
        self.base: DeterministicCPModel = DeterministicCPModel(
            ExtendedHorizon(problem, horizon), no_shared_paths
        )
        self.late: dict[str, Expr] = {
            p.visit.run_id: cp.boolvar(name=f"late[{p.visit.run_id}]") for p in self.plan_runs()
        }
        self.soft: list[SoftConstraint] = []

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def plan_runs(self) -> list[PlannedVisit]:
        """Every task run of the plan, agents in mission order."""
        return [p for agent_id in self.base.agent_ids for p in self.planned.get(agent_id, [])]

    def attempts(self, run_id: str) -> int:
        """Attempts of a task run: the first one plus its retries."""
        return 1 + self.retries.get(run_id, 0)

    def attempt_time(self, visit: Visit) -> int:
        """Time units of one attempt of the visit's task run."""
        return self.problem.task_time(visit)

    def planned_arcs(self, agent_id: str) -> list[tuple[Visit, Visit]]:
        """Arcs of the agent's route in the plan: start -> first task -> ... -> last task -> start."""
        start = self.base.start_visit(agent_id)
        route = [start, *(p.visit for p in self.planned.get(agent_id, [])), start]
        return list(zip(route, route[1:], strict=False))

    # ------------------------------------------------------------------
    # Constraints that fix the plan
    # ------------------------------------------------------------------

    def fixed_assignment(self) -> list[Expr]:
        """Each agent does exactly the task runs (and directions) it does in the plan."""
        chosen = {(p.visit.agent_id, p.visit) for p in self.plan_runs()}
        return [
            self.base.visited[a, v] == int((a, v) in chosen)
            for a in self.base.agent_ids
            for v in self.base.task_visits(a)
        ]

    def fixed_order(self) -> list[Expr]:
        """Each agent does its task runs in the plan's order.

        Raises:
            ValueError: if two consecutive task runs of the plan cannot follow each other.
        """
        constraints = []
        for a in self.base.agent_ids:
            for u, w in self.planned_arcs(a):
                if (a, u, w) not in self.base.arc:
                    raise ValueError(f"Agent {a} cannot go from {u.name} to {w.name}")
                constraints.append(self.base.arc[a, u, w] == 1)
        return constraints

    def retry_durations(self) -> list[Expr]:
        """A task run of the plan takes (1 + retries) x its time; runs not in the plan take none."""
        durations = {
            p.visit.run_id: self.attempts(p.visit.run_id) * self.attempt_time(p.visit)
            for p in self.plan_runs()
        }
        return [
            self.base.run_finish[r] == self.base.run_start[r] + durations.get(r, 0) for r in self.base.run_ids
        ]

    def no_earlier_than_plan(self) -> list[Expr]:
        """A task run starts no earlier than in the plan."""
        return [self.base.run_start[p.visit.run_id] >= p.action.start for p in self.plan_runs()]

    def late_runs(self) -> list[Expr]:
        """``late[r]`` is 1 exactly when task run r ends after max_duration."""
        deadline = self.problem.deadline
        return [self.late[r] == (self.base.run_finish[r] > deadline) for r in self.late]

    # ------------------------------------------------------------------
    # Families
    # ------------------------------------------------------------------

    def hard_families(self) -> dict[str, list[Expr]]:
        """Constraint families that always hold: they define the plan and its times."""
        families = {
            "assignment": self.base.assignment(),
            "repetitions": self.base.repetitions(),
            "route_flow": self.base.route_flow(),
            "visit_order": self.base.visit_order(),
            "travel_times": self.base.travel_times(),
            "mission_end": self.base.mission_end(),
            "deadline": self.base.deadline(),
            "fixed_assignment": self.fixed_assignment(),
            "fixed_order": self.fixed_order(),
            "retry_durations": self.retry_durations(),
            "late_runs": self.late_runs(),
            "no_earlier_than_plan": self.no_earlier_than_plan(),
        }
        return families

    def soft_families(self) -> dict[str, list[Expr]]:
        """Mission constraint families that may be violated once retries are added."""
        families = {
            "dependencies": self.base.dependencies(),
            "predecessor_start": self.base.predecessor_start(),
            "item_stock": self.base.item_stock(),
        }
        if self.base.no_shared_paths:
            families["no_shared_paths"] = self.base.no_shared_path_use()
        return families

    def soften(self, families: Mapping[str, list[Expr]]) -> list[SoftConstraint]:
        """One flag per constraint: the constraint must hold when its flag is 1."""
        soft = []
        for family, constraints in families.items():
            for k, constraint in enumerate(constraints):
                soft.append(SoftConstraint(family, constraint, cp.boolvar(name=f"holds[{family},{k}]")))
        return soft

    # ------------------------------------------------------------------
    # Objective
    # ------------------------------------------------------------------

    def mission_violations(self) -> Expr:
        """Number of violated soft constraints (dependencies, item stock, predecessor start, shared paths)."""
        return cp.sum(1 - s.holds for s in self.soft)

    def late_count(self) -> Expr:
        """Number of task runs that end after max_duration."""
        return cp.sum(self.late.values())

    def schedule_cost(self) -> Expr:
        """Timespan plus the start of every task run of the plan: smaller is earlier."""
        return self.base.timespan + cp.sum(self.base.run_start[r] for r in self.late)

    def late_weight(self) -> int:
        """Weight of one late task run: larger than any schedule cost."""
        return (len(self.late) + 1) * self.base.horizon + 1

    def mission_weight(self) -> int:
        """Weight of one mission violation: larger than every late task run plus any schedule cost."""
        return (len(self.late) + 1) * self.late_weight()

    def objective(self) -> Expr:
        """Lexicographic: mission violations, then late task runs, then the schedule cost.

        Delaying task runs can always keep dependencies, item stock and shared paths in a
        plan with a fixed order, so they are never traded for meeting the deadline.
        """
        return (
            self.mission_weight() * self.mission_violations()
            + self.late_weight() * self.late_count()
            + self.schedule_cost()
        )

    # ------------------------------------------------------------------
    # Model
    # ------------------------------------------------------------------

    def build(self) -> cp.Model:
        """The full model: hard families, soft families with their flags, and the objective."""
        model = cp.Model()
        for constraints in self.hard_families().values():
            model += constraints
        self.soft = self.soften(self.soft_families())
        for s in self.soft:
            model += s.holds.implies(s.constraint)
        model.minimize(self.objective())
        return model
