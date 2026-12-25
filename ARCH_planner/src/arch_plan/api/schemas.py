"""Request and response models of the HTTP API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from arch_plan.core.deterministic.solution import PlanAction, PlanSolution
from arch_plan.core.explain.explainer import Explanation
from arch_plan.core.explain.preferences import (
    FORMATS,
    LEVELS_OF_DETAIL,
    ROLES,
    TONES,
    UserPreferences,
)
from arch_plan.core.postprocessing_retries import PlanAlternativesRetries
from arch_plan.core.uncertainty.config import EvolutionParams
from arch_plan.core.uncertainty.solution import PlanAlternatives
from arch_plan.services.missions import MissionCheck
from arch_plan.services.pareto import ParetoRun
from arch_plan.services.runs import PlanOptions

# ---------------------------------------------------------------------------
# Missions
# ---------------------------------------------------------------------------


class MissionDocument(BaseModel):
    """A mission as stored (``text``), parsed (``data``, None if not JSON) and checked."""

    path: str | None = None
    """Path relative to the data folder; None for a document that is not stored."""
    text: str
    data: dict[str, Any] | None = None
    check: MissionCheck


class MissionPayload(BaseModel):
    """A mission sent by the editor: either parsed ``data`` or raw ``text`` (exactly one)."""

    data: dict[str, Any] | None = None
    text: str | None = None

    @model_validator(mode="after")
    def _one_source(self) -> MissionPayload:
        """Exactly one of ``data`` and ``text`` must be given."""
        if (self.data is None) == (self.text is None):
            raise ValueError("Give exactly one of 'data' and 'text'")
        return self


class SaveMissionRequest(MissionPayload):
    """Save a mission under ``path``; invalid missions are saved too, so drafts can be kept."""

    path: str = Field(min_length=1, description="Path relative to the data folder, ending with .json.")
    overwrite: bool = Field(default=True, description="False: refuse to replace an existing file.")


class MissionVocabulary(BaseModel):
    """Allowed values of the mission fields with a fixed vocabulary."""

    fatigue_variables: list[str]
    objective_variables: list[str]
    dependency_types: list[str]
    required_types: list[str]
    deadline_formulations: list[str]


class SaveMissionResponse(BaseModel):
    """Where the mission was saved and its check."""

    path: str
    check: MissionCheck


# ---------------------------------------------------------------------------
# Plans
# ---------------------------------------------------------------------------


class PlanActionOut(BaseModel):
    """One plan action; times in integer units of ``1 / time_resolution`` minutes."""

    kind: Literal["move", "dotask"]
    agent_id: str
    start_location: str
    end_location: str
    start: int
    end: int
    task: str | None = None

    @classmethod
    def from_action(cls, action: PlanAction) -> PlanActionOut:
        """Copy a ``PlanAction``."""
        return cls(
            kind=action.kind,
            agent_id=action.agent_id,
            start_location=action.start_location,
            end_location=action.end_location,
            start=action.start,
            end=action.end,
            task=action.task,
        )


class AgentMetricsOut(BaseModel):
    """End time (minutes), fatigue and steps of one agent (None when not tracked)."""

    end: float
    fatigue: float | None = None
    steps: float | None = None


class PlanRequest(BaseModel):
    """Solve a mission. With ``mission_path`` and ``save_plan``, the plan is saved next to it."""

    mission: dict[str, Any]
    options: PlanOptions = Field(default_factory=PlanOptions)
    mission_path: str | None = None
    save_plan: bool = False


class PlanResult(BaseModel):
    """Outcome of a planning run."""

    found: bool
    message: str = ""
    status: str | None = None
    objective: float | None = None
    timespan: float | None = None
    """Minutes."""
    lateness: float | None = None
    """Minutes past max_duration."""
    solve_time: float | None = None
    """Seconds."""
    time_resolution: int = 60
    actions: list[PlanActionOut] = Field(default_factory=list)
    task_agent: dict[str, str] = Field(default_factory=dict)
    not_done: list[str] = Field(default_factory=list)
    agents: dict[str, AgentMetricsOut] = Field(default_factory=dict)
    plan_text: str = ""
    plan_file: str | None = None
    """Path of the saved plan relative to the data folder, when it was saved."""

    @classmethod
    def from_solution(cls, solution: PlanSolution, plan_file: str | None = None) -> PlanResult:
        """Response for a found plan."""
        return cls(
            found=True,
            status=solution.status,
            objective=solution.objective,
            timespan=solution.timespan,
            lateness=solution.lateness,
            solve_time=solution.solve_time,
            time_resolution=solution.time_resolution,
            actions=[PlanActionOut.from_action(a) for a in solution.actions],
            task_agent=solution.task_agent,
            not_done=solution.not_done,
            agents={
                agent_id: AgentMetricsOut(end=m.end, fatigue=m.fatigue, steps=m.steps)
                for agent_id, m in solution.agents.items()
            },
            plan_text=solution.to_plan_text(),
            plan_file=plan_file,
        )


class SavedPlan(BaseModel):
    """A plan read back from a saved ``plan.txt`` (only actions; metrics are not saved)."""

    mission_path: str
    plan_file: str
    plan_text: str
    actions: list[PlanActionOut]
    time_resolution: int = 60
    """Assumed time units per minute of the saved plan."""


# ---------------------------------------------------------------------------
# Pareto front (EvoChecker)
# ---------------------------------------------------------------------------


class ParetoConfigOut(BaseModel):
    """The ``EVOLUTION_PARAMS`` of ``config.json`` and where the file is."""

    config_file: str
    evolution_params: EvolutionParams


class ParetoRunRequest(BaseModel):
    """Generate the Pareto front of a stored mission's saved plan."""

    mission_path: str = Field(min_length=1, description="Mission path relative to the data folder.")
    evolution_params: EvolutionParams | None = Field(
        default=None, description="Values to use instead of EVOLUTION_PARAMS of config.json (None = the file's)."
    )


class ParetoRunOut(BaseModel):
    """Progress of the current (or last) Pareto front run."""

    state: Literal["idle", "running", "done", "error"]
    """``idle``: no run was started since the server started."""
    mission_path: str | None = None
    elapsed: float = 0.0
    """Seconds since the start of the run (until its end once finished)."""
    message: str = ""
    log_tail: list[str] = Field(default_factory=list)
    """Last lines of the EvoChecker log."""

    @classmethod
    def from_run(cls, run: ParetoRun | None) -> ParetoRunOut:
        """Response for a run (``idle`` if there is none)."""
        if run is None:
            return cls(state="idle")
        return cls(
            state=run.state,
            mission_path=run.mission_path,
            elapsed=run.elapsed,
            message=run.message,
            log_tail=run.log_tail(),
        )


class SavedPareto(BaseModel):
    """The Pareto front saved next to a mission (``plan_alternatives.json``)."""

    mission_path: str
    alternatives_file: str
    alternatives: PlanAlternatives
    plan_is_newer: bool = False
    """True if the plan was saved after this front was made (the front is out of date)."""


# ---------------------------------------------------------------------------
# CP check of the Pareto front with retries
# ---------------------------------------------------------------------------


class RetryCheckRequest(BaseModel):
    """Check the saved Pareto front of a stored mission with CP, with every retry in the plan."""

    mission_path: str = Field(min_length=1, description="Mission path relative to the data folder.")


class SavedRetries(BaseModel):
    """The CP check saved next to a mission (``plan_alternatives_retriesOK.json``).

    ``alternatives`` holds only the Pareto solutions that passed the check.
    """

    mission_path: str
    alternatives_file: str
    alternatives: PlanAlternativesRetries
    checked: int = Field(ge=0, description="Pareto solutions checked.")
    passed: int = Field(
        ge=0, description="Pareto solutions that meet every mission constraint with their retries."
    )
    front_is_newer: bool = False
    """True if the Pareto front was saved after this check (the check is out of date)."""

    @classmethod
    def from_check(
        cls,
        mission_path: str,
        alternatives_file: str,
        alternatives: PlanAlternativesRetries,
        front_is_newer: bool,
    ) -> SavedRetries:
        """Response with only the solutions that passed the check."""
        passed = alternatives.only_passed()
        return cls(
            mission_path=mission_path,
            alternatives_file=alternatives_file,
            alternatives=passed,
            checked=len(alternatives.pareto),
            passed=len(passed.pareto),
            front_is_newer=front_is_newer,
        )


# ---------------------------------------------------------------------------
# Explanation of a Pareto solution (local model through Ollama)
# ---------------------------------------------------------------------------


class ExplanationOptions(BaseModel):
    """Allowed values of each user preference, and the defaults."""

    roles: list[str]
    tones: list[str]
    formats: list[str]
    levels_of_detail: list[str]
    defaults: UserPreferences

    @classmethod
    def default(cls) -> ExplanationOptions:
        """The values of ``UserPreferences``."""
        return cls(
            roles=list(ROLES),
            tones=list(TONES),
            formats=list(FORMATS),
            levels_of_detail=list(LEVELS_OF_DETAIL),
            defaults=UserPreferences(),
        )


class ExplanationRequest(BaseModel):
    """Explain one Pareto solution of the saved CP check of a stored mission."""

    mission_path: str = Field(min_length=1, description="Mission path relative to the data folder.")
    solution_id: int = Field(ge=1, description="paretoSolutionId of the solution to explain.")
    preferences: UserPreferences | None = Field(
        default=None, description="Who the explanation is for (None = the 'user' field of the mission)."
    )


class ExplanationOut(BaseModel):
    """An explanation, saved next to the mission (``explanation.file``, relative to the data folder)."""

    mission_path: str
    explanation: Explanation
