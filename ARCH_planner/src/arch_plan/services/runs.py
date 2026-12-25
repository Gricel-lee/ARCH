"""Plan a mission given as JSON data: validate it, solve it and optionally save the plan.

This is the use case behind the ``/api/plans`` routes; it ties the mission checks
(``services.missions``), the deterministic solver and the file store together.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from arch_plan.core.deterministic.solution import PlanSolution
from arch_plan.core.deterministic.solver import solve_deterministic
from arch_plan.services.missions import validated_mission
from arch_plan.storage.store import MissionStore


class PlanOptions(BaseModel):
    """Solver settings for one planning run."""

    model_config = ConfigDict(frozen=True)

    time_limit: float | None = Field(
        default=None,
        gt=0,
        le=36000,
        description="Solver time limit in seconds (None = the mission's constraints.solver_time_limit_minutes).",
    )
    solver: str = Field(default="ortools", min_length=1, description="CPMpy solver name.")
    time_resolution: int = Field(default=60, ge=1, le=3600, description="Integer time units per minute.")
    no_shared_paths: bool | None = Field(
        default=None, description="Override the mission's no_shared_paths constraint (None = keep it)."
    )


def plan_mission(data: Mapping[str, Any], options: PlanOptions | None = None) -> PlanSolution | None:
    """Validate and solve a mission.

    Args:
        data: The mission as a parsed JSON object (``_`` comment keys are allowed).
        options: Solver settings (defaults of ``PlanOptions`` if None).

    Returns:
        The best plan found, or None if the solver found none within the time limit.

    Raises:
        InvalidMissionError: if ``data`` is not a valid mission (carries the full check).
    """
    options = options or PlanOptions()
    mission = validated_mission(data)
    return solve_deterministic(
        mission,
        time_limit=options.time_limit,
        solver=options.solver,
        time_resolution=options.time_resolution,
        no_shared_paths=options.no_shared_paths,
    )


def save_plan(store: MissionStore, mission_path: str, solution: PlanSolution) -> str:
    """Save the plan of a stored mission next to it and return the plan path (relative)."""
    return store.relative(store.write_plan_text(mission_path, solution.to_plan_text()))
