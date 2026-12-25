"""Explain a Pareto solution of a stored mission with the local model (Ollama).

This is the use case behind the ``/api/explanation`` routes. The explanation uses the saved
mission file and its saved CP check (``output_<name>/plan_alternatives_retriesOK.json``),
and is saved as ``output_<name>/explanation_<n>.md``. The model answers within the request
(from a few seconds to a few minutes, depending on the model and the machine).
"""

from __future__ import annotations

import json
from pathlib import Path as FilePath

from pydantic import BaseModel, ConfigDict, ValidationError

from arch_plan.core.explain.explainer import Explanation, explain_mission_file
from arch_plan.core.explain.ollama_client import ChatClient
from arch_plan.core.explain.output import explanation_number, saved_explanations
from arch_plan.core.explain.preferences import UserPreferences
from arch_plan.storage.store import MissionStore


class SavedExplanation(BaseModel):
    """An ``explanation_<n>.md`` file saved next to a mission."""

    model_config = ConfigDict(frozen=True)

    number: int
    file: str
    """Path relative to the data folder."""
    markdown: str


def explanation_folder(store: MissionStore, mission_path: str) -> FilePath:
    """Where the explanations of a mission are saved: ``output_<name>/``."""
    return store.plan_file(mission_path).parent


def mission_preferences(store: MissionStore, mission_path: str) -> UserPreferences:
    """The ``user`` field of the saved mission, or the default preferences if it has none.

    Raises:
        FileNotFoundError: if the mission does not exist.
        StoreError: if the mission path is refused.
        ValueError: if the file is not JSON or its ``user`` field is not valid.
    """
    data = json.loads(store.read_text(mission_path))
    user = data.get("user") if isinstance(data, dict) else None
    try:
        return UserPreferences.model_validate(user) if user is not None else UserPreferences()
    except ValidationError as error:
        raise ValueError(f"The 'user' field of '{mission_path}' is not valid: {error}") from error


def explain_stored_solution(
    store: MissionStore,
    mission_path: str,
    solution_id: int,
    preferences: UserPreferences | None,
    client: ChatClient,
    config_file: FilePath,
) -> Explanation:
    """Explain one solution of the saved CP check of a mission, and save the Markdown.

    Args:
        store: The data folder.
        mission_path: Mission path relative to the data folder.
        solution_id: ``paretoSolutionId`` of the solution to explain.
        preferences: Who the explanation is for (None = the mission's ``user`` field).
        client: Model client.
        config_file: ``config.json`` (only used if ``client`` needs it).

    Raises:
        StoreError: if the mission path is refused.
        FileNotFoundError: if the mission or its checked Pareto front does not exist.
        KeyError: if there is no solution ``solution_id``.
        ExplanationModelError: if the model cannot answer.
    """
    mission_file = store.resolve(mission_path)
    if not mission_file.is_file():
        raise FileNotFoundError(f"No mission file '{mission_path}'")
    explanation = explain_mission_file(
        mission_file, solution_id, preferences=preferences, config_file=config_file, client=client
    )
    if explanation.file is None:
        return explanation
    return explanation.model_copy(update={"file": store.relative(FilePath(explanation.file))})


def list_saved_explanations(store: MissionStore, mission_path: str) -> list[SavedExplanation]:
    """The explanations saved for a mission, newest (highest number) first.

    Raises:
        StoreError: if the mission path is refused.
    """
    files = saved_explanations(explanation_folder(store, mission_path))
    return [
        SavedExplanation(
            number=explanation_number(f) or 0, file=store.relative(f), markdown=f.read_text(encoding="utf-8")
        )
        for f in reversed(files)
    ]
