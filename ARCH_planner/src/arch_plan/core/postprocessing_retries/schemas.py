"""JSON models of the CP check of the Pareto solutions, with their retries in the plan.

``plan_alternatives_retriesOK.json`` keeps the layout of ``plan_alternatives.json``
(``plan``, ``pareto``, ``minProbability``). Each Pareto solution also holds the outcome of
the check and its plan with retries::

    {"paretoSolutionId": 1, "QoS": {...}, "tasksRetries": [...],
     "meetsAllConstraints": true,
     "retryCheck": {"status": "OPTIMAL", "timespan": 131.2, "lateness": 0.0, "maxDuration": 480.0,
                    "totalRetries": 32, "agents": {...}, "violations": [], "plan": [...]}}

Times of the plans are in plan time units (``timeResolution`` units per minute); every
other time is in minutes.
"""

from __future__ import annotations

from pathlib import Path as FilePath
from typing import Literal

from pydantic import Field

from arch_plan.core.uncertainty.solution import (
    AlternativesModel,
    ParetoSolution,
    PlanStepOut,
    QoS,
    TaskRetry,
)

ViolationKind = Literal[
    "deadline", "dependencies", "predecessor_start", "item_stock", "no_shared_paths", "no_schedule"
]
"""Mission constraint that does not hold. ``no_schedule``: the solver found no schedule at all."""


class ConstraintViolation(AlternativesModel):
    """A mission constraint that the plan with retries does not meet."""

    kind: ViolationKind
    tasks: list[str] = Field(default_factory=list, description="Task runs involved in the constraint.")
    message: str = Field(description="Why the constraint does not hold.")
    hard: bool = Field(
        default=True,
        description="False only for a deadline with deadline_formulation 'soft' (allowed, but penalised).",
    )


class AgentRetryMetrics(AlternativesModel):
    """Values of one agent in the plan with retries."""

    end: float = Field(ge=0, description="Minutes at which the agent finishes its last task.")
    attempts: int = Field(ge=0, description="Task attempts: first attempts plus retries.")
    fatigue: float | None = Field(default=None, description="Fatigue (None if the agent does not track it).")
    steps: float | None = Field(default=None, description="Steps (None if the agent does not track them).")


class RetryCheck(AlternativesModel):
    """Outcome of the CP check of one Pareto solution."""

    status: str = Field(
        description="Solver status, e.g. OPTIMAL, FEASIBLE, UNKNOWN (time limit) or UNSATISFIABLE."
    )
    solveTime: float = Field(ge=0, description="Seconds spent by the solver.")
    timespan: float | None = Field(
        default=None, description="Minutes until every task with its retries ends."
    )
    lateness: float = Field(default=0.0, ge=0, description="Minutes the timespan goes past maxDuration.")
    maxDuration: float = Field(gt=0, description="Mission deadline (constraints.max_duration), in minutes.")
    totalRetries: int = Field(ge=0, description="Retries added to the plan.")
    agents: dict[str, AgentRetryMetrics] = Field(default_factory=dict)
    violations: list[ConstraintViolation] = Field(default_factory=list)
    plan: list[PlanStepOut] = Field(
        default_factory=list, description="Plan with retries; a retry is a dotask named '<task>#retry<k>'."
    )

    @property
    def meets_all_constraints(self) -> bool:
        """True if a schedule was found and no hard mission constraint is violated."""
        return self.timespan is not None and not any(v.hard for v in self.violations)


class CheckedParetoSolution(AlternativesModel):
    """A Pareto solution of EvoChecker and the outcome of its CP check."""

    paretoSolutionId: int = Field(ge=1)
    QoS: QoS
    tasksRetries: list[TaskRetry]
    meetsAllConstraints: bool = Field(
        description="True if the plan with every retry meets all mission constraints."
    )
    retryCheck: RetryCheck

    @classmethod
    def from_check(cls, solution: ParetoSolution, check: RetryCheck) -> CheckedParetoSolution:
        """The Pareto solution ``solution`` with the outcome ``check`` of its CP check."""
        return cls(
            paretoSolutionId=solution.paretoSolutionId,
            QoS=solution.QoS,
            tasksRetries=solution.tasksRetries,
            meetsAllConstraints=check.meets_all_constraints,
            retryCheck=check,
        )


class PlanAlternativesRetries(AlternativesModel):
    """The plan and its Pareto solutions, each checked with CP with its retries in the plan."""

    plan: list[PlanStepOut] = Field(description="Plan without retries (as in plan_alternatives.json).")
    pareto: list[CheckedParetoSolution]
    minProbability: float = Field(ge=0, le=1, description="mission_probability_of_success.")
    timeResolution: int = Field(default=60, ge=1, description="Plan time units per minute.")

    def passed(self) -> list[CheckedParetoSolution]:
        """Solutions whose plan with retries meets all mission constraints."""
        return [s for s in self.pareto if s.meetsAllConstraints]

    def only_passed(self) -> PlanAlternativesRetries:
        """A copy that keeps only the solutions that passed the CP check."""
        return self.model_copy(update={"pareto": self.passed()})

    def write(self, file_path: str | FilePath) -> FilePath:
        """Save the JSON to ``file_path`` (folders are created) and return the path."""
        target = FilePath(file_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.model_dump_json(indent=4), encoding="utf-8")
        return target


def load_alternatives_retries(file_path: str | FilePath) -> PlanAlternativesRetries:
    """Read and validate a saved ``plan_alternatives_retriesOK.json``."""
    return PlanAlternativesRetries.model_validate_json(FilePath(file_path).read_text(encoding="utf-8"))
