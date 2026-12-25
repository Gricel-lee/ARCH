"""Data models: the manifest of a problem (its runs) and the requests and responses of the API."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from arch_plan_adaptation.core.decisions import Adaptation
from arch_plan_adaptation.services.ids import PROBLEM_ID_PATTERN, RUN_ID_PATTERN
from arch_plan_adaptation.trigger import ChangeType, ChangeValues

RunStatus = Literal["created", "queued", "running", "done", "no_plan", "failed"]
"""``created``: JSON written, not solved yet. ``queued``/``running``: being solved.
``done``: every requested step ended well. ``no_plan``: the planner found no plan.
``failed``: a step failed (see ``message``)."""

RunStep = Literal["plan", "pareto", "retries", "shift", "join"]
"""Steps of a run: deterministic plan, Pareto front (EvoChecker), CP check of the retries;
after a task failure also ``shift`` (push later what has to wait for the failed task), and after
A2 or A3 ``join`` (join the executed part with the new plan)."""

def now() -> datetime:
    """Current time, in UTC."""
    return datetime.now(UTC)


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------


class PlanSummary(BaseModel):
    """Outcome of the deterministic plan of a run, as given by the planner."""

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
    plan_file: str | None = None
    """Saved ``plan.txt``, relative to the data folder."""


class RunEntry(BaseModel):
    """One run of a problem: one mission JSON and the outputs the planner saved for it."""

    run_id: str = Field(pattern=RUN_ID_PATTERN)
    parent_run_id: str | None = Field(default=None, pattern=RUN_ID_PATTERN)
    """The run this one was adapted from (None for the initial run)."""
    json_path: str
    """Mission JSON, relative to the data folder (the ``mission_path`` of the planner)."""
    output_dir: str
    """Folder of the planner outputs, relative to the data folder."""
    time_of_change: float | None = None
    """Minutes since the start of the mission (None for the initial run)."""
    change_description: str | None = None
    change_type: ChangeType | None = None
    """Kind of change that made this run (None for the initial run)."""
    change_values: dict[str, Any] = Field(default_factory=dict)
    """The new values of the change (e.g. ``failed_task`` for C1, ``new_probability_of_success`` for C4)."""
    failed_task: str | None = None
    """Task that failed (only for C1)."""
    adaptation: Adaptation | None = None
    """How the change was adapted to: ``none``, ``A1``, ``A2`` or ``A3`` (None for the initial run)."""
    adaptation_reason: str | None = None
    """Why that adaptation was chosen."""
    agents_with_new_plan: list[str] = Field(default_factory=list)
    """Agents that must get their new plan: after A1, the agents the right-shift delays; after A2
    or A3, every agent with something left to do."""
    plan_at_change: str | None = None
    """Plan given with the change, saved relative to the data folder (None if none given)."""
    created_at: datetime = Field(default_factory=now)
    updated_at: datetime = Field(default_factory=now)
    status: RunStatus = "created"
    step: RunStep | None = None
    """Step being run, or the last step run."""
    message: str = ""
    """Error message, or a short summary."""
    solve_options: dict[str, Any] | None = None
    """Options of the last solve request."""
    plan: PlanSummary | None = None
    pareto_message: str | None = None
    retries_message: str | None = None


class Manifest(BaseModel):
    """All runs of one problem, saved as ``<data dir>/<problem_id>/manifest.json``."""

    problem_id: str = Field(pattern=PROBLEM_ID_PATTERN)
    source_json: str
    """The JSON the problem was started from, relative to the data folder (e.g. ``../ARCH_planner/data/...``)."""
    json_stem: str
    """Name of the source JSON without ``.json``; used in the names of every mission JSON."""
    created_at: datetime = Field(default_factory=now)
    runs: list[RunEntry] = Field(default_factory=list)

    def run(self, run_id: str) -> RunEntry:
        """The run with ID ``run_id``.

        Raises:
            KeyError: if the problem has no such run.
        """
        for entry in self.runs:
            if entry.run_id == run_id:
                return entry
        raise KeyError(f"Problem {self.problem_id} has no run '{run_id}'")

    def latest(self) -> RunEntry:
        """The last run created."""
        if not self.runs:
            raise KeyError(f"Problem {self.problem_id} has no runs")
        return self.runs[-1]


class ProblemSummary(BaseModel):
    """Short description of a problem, for listings."""

    problem_id: str
    source_json: str
    created_at: datetime
    runs: int
    latest_run_id: str | None
    latest_status: RunStatus | None

    @classmethod
    def of(cls, manifest: Manifest) -> ProblemSummary:
        """Summary of ``manifest``."""
        latest = manifest.runs[-1] if manifest.runs else None
        return cls(
            problem_id=manifest.problem_id,
            source_json=manifest.source_json,
            created_at=manifest.created_at,
            runs=len(manifest.runs),
            latest_run_id=latest.run_id if latest else None,
            latest_status=latest.status if latest else None,
        )


# ---------------------------------------------------------------------------
# Requests and responses
# ---------------------------------------------------------------------------


class SolveRequest(BaseModel):
    """What the planner should do with the mission JSON of a run."""

    plan_options: dict[str, Any] = Field(
        default_factory=dict,
        description="Options of the planner's POST /api/plans (e.g. {'time_limit': 60}); empty = the JSON's.",
    )
    run_pareto: bool = Field(default=True, description="Generate the Pareto front after the plan.")
    evolution_params: dict[str, Any] | None = Field(
        default=None, description="EvoChecker parameters instead of the planner's config.json (None = the file's)."
    )
    check_retries: bool = Field(
        default=False, description="Check the Pareto solutions with all their retries (needs run_pareto)."
    )


class StartRequest(BaseModel):
    """Start a new problem from a mission JSON, and solve it."""

    source_json_path: str = Field(
        min_length=1,
        description="Mission JSON to start from: absolute, or relative to the working folder of this app.",
    )
    solve: SolveRequest | None = Field(
        default_factory=SolveRequest, description="How to solve the initial run (None = do not solve now)."
    )


class StartResponse(BaseModel):
    """The new problem and its initial run."""

    problem_id: str
    run_id: str
    json_path: str
    """Relative to the data folder."""
    json_file: str
    """Absolute path."""
    output_dir: str
    status: RunStatus


class AdaptRequest(ChangeValues):
    """A change at runtime (C1 to C4), with the new values of its type."""

    problem_id: str = Field(pattern=PROBLEM_ID_PATTERN)
    change_type: ChangeType = Field(description="Kind of change: C1 to C4 (see trigger.ChangeType).")
    time_of_change: float = Field(ge=0, description="Minutes since the start of the mission.")
    change_description: str = Field(min_length=1)
    plan: str | None = Field(
        default=None,
        description="Plan of the parent run's mission being executed (plan.txt text); None = the plan saved for the parent run.",
    )
    parent_run_id: str | None = Field(
        default=None, pattern=RUN_ID_PATTERN, description="Run to adapt (None = the latest run)."
    )
    solve: SolveRequest = Field(
        default_factory=lambda: SolveRequest(check_retries=True),
        description="A2 and A3: how to solve the new mission.",
    )

    @model_validator(mode="after")
    def _has_its_values(self) -> AdaptRequest:
        """A change comes with the new values of its type (e.g. ``failed_task`` for C1)."""
        missing = self.missing_for(self.change_type)
        if missing:
            raise ValueError(f"change_type '{self.change_type.value}' needs {', '.join(missing)}")
        return self


class AdaptResponse(BaseModel):
    """The new mission JSON and its run ID."""

    problem_id: str
    run_id: str
    parent_run_id: str
    json_path: str
    """Relative to the data folder: pass it to the planner as ``mission_path``."""
    json_file: str
    """Absolute path."""
    output_dir: str
    change: str
    """``C1`` to ``C4``."""
    adaptation: Adaptation | None = None
    """``none`` or ``A1``: the run is done. ``A2`` or ``A3``: the run is solved in the background:
    poll it until it is done (an A2 that finds no solution goes on as A3)."""
    adaptation_reason: str | None = None
    agents_with_new_plan: list[str] = Field(default_factory=list)
    """Agents that must get their new plan (empty until an A2 or A3 run is solved)."""
    status: RunStatus = "created"
