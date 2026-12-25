"""Fixtures of the adaptation app. The test data they use is in ``adapt_data.py``."""

from __future__ import annotations

import copy
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from adapt_data import SMALL_MISSION
from fastapi.testclient import TestClient

from arch_plan_adaptation.app import create_app
from arch_plan_adaptation.deps import AdaptationSettings


@pytest.fixture
def small_mission() -> dict[str, Any]:
    """A copy of ``SMALL_MISSION``."""
    return copy.deepcopy(SMALL_MISSION)


# ----------------------------------------------------------------------
# The adaptation app with a fake planner (see adapt_helpers)
# ----------------------------------------------------------------------


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    """The shared data folder."""
    folder = tmp_path / "data"
    folder.mkdir()
    return folder


@pytest.fixture
def planner(data_dir: Path) -> Any:
    """A fake planner whose Pareto front allows up to 2 retries of harvest_r2 (solution 1), or none (solution 2)."""
    from adapt_helpers import FakePlanner, solution

    return FakePlanner(data_dir, [solution(1, 2), solution(2, 0)])


@pytest.fixture
def client(data_dir: Path, planner: Any) -> Iterator[TestClient]:
    """Test client of the app with the fake planner."""
    app = create_app(AdaptationSettings(data_dir=data_dir, planner_url="http://planner"), planner=planner)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def problem_id(client: TestClient, tmp_path: Path) -> str:
    """A problem started from the small mission, solved with its Pareto front."""
    source = tmp_path / "planning_problem.json"
    source.write_text(json.dumps(SMALL_MISSION), encoding="utf-8")
    body = client.post("/api/problems", json={"source_json_path": str(source)}).json()
    from adapt_helpers import wait_run

    assert wait_run(client, body["problem_id"], body["run_id"])["status"] == "done"
    return body["problem_id"]
