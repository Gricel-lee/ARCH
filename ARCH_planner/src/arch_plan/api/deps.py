"""Settings of the API and dependency injection of the mission store and the explanation model."""

from __future__ import annotations

import os
from pathlib import Path as FilePath

from fastapi import Request
from pydantic import BaseModel, Field

from arch_plan.core.explain.config import load_explain_params
from arch_plan.core.explain.ollama_client import ChatClient, OllamaClient
from arch_plan.core.uncertainty.config import DEFAULT_CONFIG_FILE
from arch_plan.services.pareto import ParetoRunner
from arch_plan.storage.store import MissionStore

DATA_DIR_ENV: str = "ARCH_PLANNER_DATA_DIR"
"""Environment variable with the data folder (default: ``./data``)."""


def default_data_dir() -> FilePath:
    """Data folder from ``ARCH_PLANNER_DATA_DIR``, or ``data`` in the working directory."""
    return FilePath(os.environ.get(DATA_DIR_ENV, "data"))


class ApiSettings(BaseModel):
    """Settings of one API instance."""

    data_dir: FilePath = Field(default_factory=default_data_dir)
    """Folder holding the mission JSON files (and their saved plans)."""
    config_file: FilePath = Field(default=DEFAULT_CONFIG_FILE)
    """``config.json`` with the EvoChecker settings (Pareto fronts) and the explanation model."""


def get_store(request: Request) -> MissionStore:
    """The mission store of the running app (set by ``create_app``)."""
    return request.app.state.store


def get_pareto_runner(request: Request) -> ParetoRunner:
    """The Pareto front runner of the running app (set by ``create_app``)."""
    return request.app.state.pareto


def get_chat_client(request: Request) -> ChatClient:
    """Ollama client with the ``EXPLANATION`` settings of the app's ``config.json`` (read at each request)."""
    return OllamaClient(load_explain_params(request.app.state.config_file))
