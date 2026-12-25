"""Route that receives every change at runtime (C1 to C4).

``POST /api/adapt``   a change: makes a new run of the problem, chooses the adaptation (none,
                      A1, A2 or A3) and carries it out (see ``services.adaptation``).

The answer gives the new run, the change (C1 to C4), the adaptation and why. After none and A1
the run is ``done`` at once. A2 and A3 are solved in the background: poll the run until its
status is ``done``, ``no_plan`` or ``failed``. Every change is written to the change log
(``GET /api/problems/{problem_id}/log``).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from arch_plan_adaptation.deps import get_adapter, get_store
from arch_plan_adaptation.schemas import AdaptRequest, AdaptResponse
from arch_plan_adaptation.services.adaptation import Adapter
from arch_plan_adaptation.storage.problems import ProblemNotFoundError, ProblemStore

router = APIRouter(prefix="/api/adapt", tags=["adaptation"])

Store = Annotated[ProblemStore, Depends(get_store)]
ChangeAdapter = Annotated[Adapter, Depends(get_adapter)]


@router.post("", response_model=AdaptResponse, status_code=status.HTTP_201_CREATED)
def adapt(store: Store, adapter: ChangeAdapter, request: AdaptRequest) -> AdaptResponse:
    """Adapt a problem to a change. Without ``plan``, the plan saved for the parent run is used."""
    try:
        entry = adapter.adapt(request)
    except (ProblemNotFoundError, KeyError) as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'\"")) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return AdaptResponse(
        problem_id=request.problem_id,
        run_id=entry.run_id,
        parent_run_id=entry.parent_run_id or "",
        json_path=entry.json_path,
        json_file=str(store.absolute(entry.json_path)),
        output_dir=entry.output_dir,
        change=request.change_type.code,
        adaptation=entry.adaptation,
        adaptation_reason=entry.adaptation_reason,
        agents_with_new_plan=entry.agents_with_new_plan,
        status=entry.status,
    )
