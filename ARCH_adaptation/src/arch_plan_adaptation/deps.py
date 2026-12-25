"""Settings of the API and dependency injection of the problem store and the run solver."""

from __future__ import annotations

import os
from pathlib import Path as FilePath

from fastapi import Request
from pydantic import BaseModel, Field

from arch_plan_adaptation.services.adaptation import Adapter
from arch_plan_adaptation.services.change_log import ChangeLog
from arch_plan_adaptation.services.solver import RunSolver
from arch_plan_adaptation.storage.problems import ProblemStore

DATA_DIR_ENV: str = "ARCH_DATA_DIR"
"""Environment variable with the data folder (default: ``./data``)."""

PLANNER_URL_ENV: str = "ARCH_PLANNER_URL"
"""Environment variable with the planner URL (default: ``http://127.0.0.1:8000``)."""


def default_data_dir() -> FilePath:
    """Data folder from ``ARCH_DATA_DIR``, or ``data`` in the working directory."""
    return FilePath(os.environ.get(DATA_DIR_ENV, "data"))


def default_planner_url() -> str:
    """Planner URL from ``ARCH_PLANNER_URL``, or ``http://127.0.0.1:8000``."""
    return os.environ.get(PLANNER_URL_ENV, "http://127.0.0.1:8000")


class AdaptationSettings(BaseModel):
    """Settings of one API instance."""

    data_dir: FilePath = Field(default_factory=default_data_dir)
    """Folder of the problems; the planner must be started with the same ``--data-dir``."""
    planner_url: str = Field(default_factory=default_planner_url)
    """Base URL of the planner REST API."""
    pareto_poll_seconds: float = Field(default=2.0, gt=0)
    """Seconds between two reads of the Pareto front progress."""
    log_file: FilePath | None = None
    """Change log; None: ``logs/adaptation.log`` next to the data folder (see ``services.change_log``)."""


def get_store(request: Request) -> ProblemStore:
    """The problem store of the running app (set by ``create_app``)."""
    return request.app.state.store


def get_solver(request: Request) -> RunSolver:
    """The run solver of the running app (set by ``create_app``)."""
    return request.app.state.solver


def get_adapter(request: Request) -> Adapter:
    """What adapts problems to changes in the running app (set by ``create_app``)."""
    return request.app.state.adapter


def get_change_log(request: Request) -> ChangeLog:
    """The change log of the running app (set by ``create_app``)."""
    return request.app.state.change_log
