"""Routes to list, open, create, check and save planning problem JSON files.

``GET /api/missions``            stored missions
``GET /api/missions/template``   empty mission to start from scratch
``GET /api/missions/file``       open a stored mission (also when it is not valid)
``POST /api/missions/check``     check a mission being edited
``PUT /api/missions/file``       save a mission (also when it is not valid, as a draft)
``GET /api/missions/background`` the background image of a mission

Every response with a mission includes its ``MissionCheck``: the list of issues, each
with the JSON location to fix.
"""

from __future__ import annotations

import json
from typing import Annotated, Any, get_args

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse

from arch_plan.api.deps import get_store
from arch_plan.api.schemas import (
    MissionDocument,
    MissionPayload,
    MissionVocabulary,
    SaveMissionRequest,
    SaveMissionResponse,
)
from arch_plan.core.mission_loader import (
    FATIGUE_VARIABLES,
    OBJECTIVE_VARIABLES,
    DependencyType,
    RequiredType,
)
from arch_plan.core.mission_loader.constants import DeadlineFormulation
from arch_plan.services.missions import check_mission_data, check_mission_text, mission_template
from arch_plan.storage.store import MissionFileInfo, MissionStore, StoreError

router = APIRouter(prefix="/api/missions", tags=["missions"])

Store = Annotated[MissionStore, Depends(get_store)]


def mission_json_text(data: dict[str, Any]) -> str:
    """Mission data as saved: 2-space indented JSON, keys in the editor's order."""
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def document_of(text: str, path: str | None = None) -> MissionDocument:
    """Parse and check ``text``."""
    data, check = check_mission_text(text)
    return MissionDocument(path=path, text=text, data=data, check=check)


def document_of_payload(payload: MissionPayload, path: str | None = None) -> MissionDocument:
    """Check a payload given as data or as text."""
    if payload.data is not None:
        return MissionDocument(
            path=path,
            text=mission_json_text(payload.data),
            data=payload.data,
            check=check_mission_data(payload.data),
        )
    assert payload.text is not None
    return document_of(payload.text, path)


@router.get("", response_model=list[MissionFileInfo])
def list_missions(store: Store) -> list[MissionFileInfo]:
    """Mission files in the data folder."""
    return store.list_missions()


@router.get("/vocabulary", response_model=MissionVocabulary)
def vocabulary() -> MissionVocabulary:
    """Allowed values of the mission fields with a fixed vocabulary (for the editor's menus)."""
    return MissionVocabulary(
        fatigue_variables=sorted(FATIGUE_VARIABLES),
        objective_variables=sorted(OBJECTIVE_VARIABLES),
        dependency_types=list(get_args(DependencyType)),
        required_types=list(get_args(RequiredType)),
        deadline_formulations=list(get_args(DeadlineFormulation)),
    )


@router.get("/template", response_model=MissionDocument)
def new_mission(name: Annotated[str, Query(min_length=1)] = "new_mission") -> MissionDocument:
    """An empty mission (not valid yet: its check lists what is missing)."""
    return document_of(mission_json_text(mission_template(name)))


@router.get("/file", response_model=MissionDocument)
def open_mission(store: Store, path: Annotated[str, Query(min_length=1)]) -> MissionDocument:
    """Open a stored mission; a file that is not valid JSON is returned as text with its error."""
    try:
        return document_of(store.read_text(path), path)
    except StoreError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/check", response_model=MissionDocument)
def check_mission(payload: MissionPayload) -> MissionDocument:
    """Check a mission being edited, given as data or as raw text."""
    return document_of_payload(payload)


@router.put("/file", response_model=SaveMissionResponse)
def save_mission(store: Store, request: SaveMissionRequest) -> SaveMissionResponse:
    """Save a mission (valid or not) and return its check."""
    document = document_of_payload(request, request.path)
    try:
        if not request.overwrite and store.exists(request.path):
            raise HTTPException(status_code=409, detail=f"'{request.path}' already exists")
        saved = store.write_text(request.path, document.text)
    except StoreError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return SaveMissionResponse(path=store.relative(saved), check=document.check)


@router.get("/background", response_class=FileResponse)
def background_image(
    store: Store,
    image: Annotated[str, Query(min_length=1, description="background.path of the mission.")],
    mission_path: Annotated[str | None, Query(description="Mission the image path is relative to.")] = None,
) -> FileResponse:
    """The background image of a mission (only image files inside the data folder are served)."""
    try:
        return FileResponse(store.resolve_image(image, mission_path))
    except StoreError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
