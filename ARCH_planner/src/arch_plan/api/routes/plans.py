"""Routes to plan a mission and to read saved plans.

``POST /api/plans``         validate and solve a mission (optionally save the plan)
``GET /api/plans/saved``    the plan saved for a stored mission

An invalid mission is answered with status 422 and ``detail = {"message", "check"}``,
where ``check`` is the full ``MissionCheck``.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from arch_plan.api.deps import get_store
from arch_plan.api.schemas import PlanActionOut, PlanRequest, PlanResult, SavedPlan
from arch_plan.core.deterministic.solution import parse_plan_text
from arch_plan.services.missions import InvalidMissionError
from arch_plan.services.runs import plan_mission, save_plan
from arch_plan.storage.store import MissionStore, StoreError

router = APIRouter(prefix="/api/plans", tags=["plans"])

Store = Annotated[MissionStore, Depends(get_store)]


def _time_limit_text(request: PlanRequest) -> str:
    """Readable solver time limit of a request: the option if set, else the mission's constraint."""
    if request.options.time_limit is not None:
        return f"{request.options.time_limit:g} s"
    minutes = request.mission.get("constraints", {}).get("solver_time_limit_minutes", 1.0)
    return f"{minutes:g} min"


@router.post("", response_model=PlanResult)
def create_plan(store: Store, request: PlanRequest) -> PlanResult:
    """Solve the mission. Runs in a worker thread, so the server stays responsive."""
    try:
        solution = plan_mission(request.mission, request.options)
    except InvalidMissionError as exc:
        raise HTTPException(
            status_code=422, detail={"message": str(exc), "check": exc.check.model_dump(mode="json")}
        ) from exc
    if solution is None:
        return PlanResult(
            found=False,
            message=f"No plan found within {_time_limit_text(request)} "
            "(the mission may be infeasible, or need a longer time limit).",
        )
    plan_file = None
    if request.save_plan and request.mission_path:
        try:
            plan_file = save_plan(store, request.mission_path, solution)
        except StoreError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    return PlanResult.from_solution(solution, plan_file)


@router.get("/saved", response_model=SavedPlan)
def saved_plan(
    store: Store,
    mission_path: Annotated[str, Query(min_length=1)],
    time_resolution: Annotated[int, Query(ge=1)] = 60,
) -> SavedPlan:
    """The plan saved next to a stored mission, read from its ``plan.txt``."""
    try:
        text = store.read_plan_text(mission_path)
        actions = parse_plan_text(text)
    except StoreError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"Saved plan cannot be read: {exc}") from exc
    return SavedPlan(
        mission_path=mission_path,
        plan_file=store.relative(store.plan_file(mission_path)),
        plan_text=text,
        actions=[PlanActionOut.from_action(a) for a in actions],
        time_resolution=time_resolution,
    )
