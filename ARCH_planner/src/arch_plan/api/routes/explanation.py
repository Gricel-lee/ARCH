"""Routes to explain a Pareto solution (checked with its retries) with the local model (Ollama).

``GET /api/explanation/options``      values of the user preferences, and the defaults
``GET /api/explanation/status``       whether Ollama runs and the model of config.json is pulled
``GET /api/explanation/preferences``  the ``user`` field of a stored mission (or the defaults)
``POST /api/explanation``             explain one solution and save ``output_<name>/explanation_<n>.md``
``GET /api/explanation/saved``        the explanations saved for a stored mission, newest first
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from arch_plan.api.deps import get_chat_client, get_store
from arch_plan.api.schemas import ExplanationOptions, ExplanationOut, ExplanationRequest
from arch_plan.core.explain.ollama_client import (
    ChatClient,
    ExplanationModelError,
    ModelStatus,
)
from arch_plan.core.explain.preferences import UserPreferences
from arch_plan.services.explanation import (
    SavedExplanation,
    explain_stored_solution,
    list_saved_explanations,
    mission_preferences,
)
from arch_plan.storage.store import MissionStore, StoreError

router = APIRouter(prefix="/api/explanation", tags=["explanation"])

Store = Annotated[MissionStore, Depends(get_store)]
Client = Annotated[ChatClient, Depends(get_chat_client)]


@router.get("/options", response_model=ExplanationOptions)
def options() -> ExplanationOptions:
    """Allowed values of each user preference, and the defaults."""
    return ExplanationOptions.default()


@router.get("/status", response_model=ModelStatus)
def model_status(client: Client) -> ModelStatus:
    """Whether the explanation model can be used, and what to do if not."""
    return client.status()


@router.get("/preferences", response_model=UserPreferences)
def preferences(store: Store, mission_path: Annotated[str, Query(min_length=1)]) -> UserPreferences:
    """The ``user`` field of the saved mission, or the default preferences."""
    try:
        return mission_preferences(store, mission_path)
    except StoreError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("", response_model=ExplanationOut)
def explain(request: Request, store: Store, client: Client, body: ExplanationRequest) -> ExplanationOut:
    """Explain one Pareto solution of the saved CP check and save it next to the mission."""
    try:
        explanation = explain_stored_solution(
            store, body.mission_path, body.solution_id, body.preferences, client, request.app.state.config_file
        )
    except StoreError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (FileNotFoundError, KeyError) as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'\"")) from exc
    except ExplanationModelError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"The solution cannot be explained: {exc}") from exc
    return ExplanationOut(mission_path=body.mission_path, explanation=explanation)


@router.get("/saved", response_model=list[SavedExplanation])
def saved(store: Store, mission_path: Annotated[str, Query(min_length=1)]) -> list[SavedExplanation]:
    """The explanations saved for a mission, newest first."""
    try:
        return list_saved_explanations(store, mission_path)
    except StoreError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
