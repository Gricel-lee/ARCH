"""Facts about one Pareto solution, as given to the explanation model.

Every number the model may quote is computed here, in Python (ranks, differences,
percentages), and rounded, so the model never has to do arithmetic. The context holds only
the selected solution and, for AI experts, a short summary of the rest of the Pareto front.

Times are in minutes. "Best case": the plan without retries (no task fails). "Worst case":
the plan with every retry of the solution used (every task fails as often as allowed), as
recomputed by the CP check of ``postprocessing_retries``.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class ContextModel(BaseModel):
    """Base of the context models: strict and immutable."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class MissionFacts(ContextModel):
    """The planning problem in a few lines."""

    name: str
    description: str = ""
    agents: dict[str, str] = Field(description="Agent id -> agent type.")
    tasks_in_mission: int = Field(ge=0)
    deadline_min: float = Field(description="constraints.max_duration.")
    deadline_formulation: str = Field(description="hard: must end by the deadline; soft: may end later, penalised.")
    min_probability_of_success: float = Field(ge=0, le=1)


class AgentSchedule(ContextModel):
    """The tasks of one agent in the plan without retries, in order."""

    agent: str
    agent_type: str
    tasks: list[str] = Field(description="'<task>: <from> -> <to>, <start>-<end> min', in time order.")


class AgentOutcome(ContextModel):
    """Values of one agent in the best or worst case."""

    agent: str
    agent_type: str
    end_min: float = Field(description="When the agent finishes its last task.")
    task_attempts: int = Field(ge=0, description="First attempts plus retries.")
    fatigue: float | None = Field(default=None, description="Only for agents that track fatigue.")
    steps: float | None = Field(default=None, description="Only for agents that count steps.")


class CaseOutcome(ContextModel):
    """Mission duration and per-agent values of the best or worst case."""

    case: str = Field(description="What the case assumes.")
    timespan_min: float | None = Field(description="When the last task ends (None: no schedule found).")
    lateness_min: float = Field(default=0.0, description="Minutes past the deadline.")
    agents: list[AgentOutcome] = Field(default_factory=list)


class PlanOverview(ContextModel):
    """What the plan does, without and with the retries of the solution."""

    schedule: list[AgentSchedule]
    best_case: CaseOutcome
    worst_case: CaseOutcome
    extra_time_worst_case_min: float | None = Field(
        default=None, description="Worst case timespan minus best case timespan."
    )


class TaskRetryFact(ContextModel):
    """Maximum retries of one task run."""

    agent: str
    task: str
    max_retries: int = Field(ge=0)


class RetryFacts(ContextModel):
    """Retries allowed by the solution."""

    total_retries: int = Field(ge=0)
    task_runs_with_retries: int = Field(ge=0)
    task_runs_without_retries: int = Field(ge=0)
    retries_per_agent: dict[str, int]
    most_retried_tasks: list[TaskRetryFact] = Field(description="Task runs with the most retries, most first.")
    all_task_retries: list[TaskRetryFact] = Field(
        default_factory=list, description="Every task run with at least one retry (high detail only)."
    )


class QualityOfService(ContextModel):
    """Metrics of the solution."""

    probability_of_success: float = Field(ge=0, le=1)
    probability_of_success_percent: float = Field(ge=0, le=100)
    expected_cost_min: float = Field(ge=0, description="Expected time of all moves and task attempts.")
    min_probability_of_success: float = Field(ge=0, le=1)
    meets_min_probability: bool
    retries: RetryFacts


class AgentHighlight(ContextModel):
    """An agent that stands out, and why."""

    agent: str
    reason: str
    value_best_case: float | None = None
    value_worst_case: float | None = None


class Highlights(ContextModel):
    """What to watch during execution."""

    most_fatigued_agent: AgentHighlight | None = None
    agent_with_most_attempts: AgentHighlight | None = None
    last_agent_to_finish_worst_case: AgentHighlight | None = None
    deadline_margin_worst_case_min: float | None = Field(
        default=None, description="Deadline minus worst case timespan (negative: late)."
    )


class FrontPoint(ContextModel):
    """One solution of the Pareto front (that passed the CP check)."""

    solution: int
    probability_of_success: float
    expected_cost_min: float
    worst_case_timespan_min: float | None = None
    total_retries: int


class FrontPosition(ContextModel):
    """Where the solution sits on the Pareto front, compared with the other solutions."""

    solutions_in_front: int = Field(ge=1)
    rank_by_probability: int = Field(ge=1, description="1 = highest probability of success.")
    rank_by_cost: int = Field(ge=1, description="1 = lowest expected cost.")
    cheapest_solution: int
    cost_above_cheapest_percent: float = Field(ge=0)
    cost_above_cheapest_min: float = Field(ge=0)
    most_reliable_solution: int
    probability_below_most_reliable_points: float = Field(
        ge=0, description="Percentage points of probability of success below the most reliable solution."
    )
    lowest_cost_meeting_min_probability: int | None = Field(
        default=None, description="The recommended solution: lowest expected cost meeting the minimum probability."
    )
    front: list[FrontPoint]


class ViolationFact(ContextModel):
    """A mission constraint not met by the plan with every retry."""

    kind: str
    hard: bool
    tasks: list[str] = Field(default_factory=list)
    message: str


class ConstraintFacts(ContextModel):
    """Constraints of the mission, met or not by the solution."""

    meets_min_probability: bool
    meets_all_constraints: bool = Field(description="Outcome of the CP check with every retry.")
    required_tasks_not_done: list[str]
    optional_tasks_not_done: list[str]
    alternative_tasks_not_chosen: int = Field(
        ge=0, description="Tasks left out because another task of the same XOR choice is done (not a violation)."
    )
    lateness_best_case_min: float = 0.0
    lateness_worst_case_min: float = 0.0
    violations: list[ViolationFact] = Field(default_factory=list)
    any_violation: bool


class ExplanationContext(ContextModel):
    """Everything the model is told about the selected solution."""

    solution: int = Field(description="paretoSolutionId.")
    mission: MissionFacts
    plan_overview: PlanOverview
    highlights: Highlights
    quality_of_service: QualityOfService
    front_position: FrontPosition | None = Field(default=None, description="Only for AI experts.")
    constraints: ConstraintFacts

    def to_prompt_json(self) -> str:
        """Compact JSON of the context (fields without a value are left out)."""
        return self.model_dump_json(exclude_none=True, indent=1)
