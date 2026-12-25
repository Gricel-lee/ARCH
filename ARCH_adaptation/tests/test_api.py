"""Tests of the adaptation API, with a fake planner in place of the arch_plan REST API."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from arch_plan_adaptation.app import create_app
from arch_plan_adaptation.core.plan_text import parse_plan
from arch_plan_adaptation.deps import AdaptationSettings
from arch_plan_adaptation.services import ids

PLAN_TEXT: str = "dotask(h1,r1_start,r1_end,harvest_r1) [0,600]\n"


class FakePlanner:
    """``PlannerApi`` that saves a fixed plan where the planner would, and records the calls."""

    def __init__(self, data_dir: Path, found: bool = True, pareto_state: str = "done") -> None:
        """Serve ``data_dir``; ``found`` and ``pareto_state`` set the outcomes."""
        self._data_dir = data_dir.resolve()
        self.found = found
        self.pareto_state = pareto_state
        self.calls: list[tuple[str, str]] = []

    def data_dir(self) -> str:
        """The data folder."""
        return str(self._data_dir)

    def plan(self, mission: dict[str, Any], mission_path: str, options: dict[str, Any]) -> dict[str, Any]:
        """Save ``PLAN_TEXT`` in ``output_<json name>/plan.txt``."""
        self.calls.append(("plan", mission_path))
        if not self.found:
            return {"found": False, "message": "No plan found"}
        mission_file = self._data_dir / mission_path
        plan_file = mission_file.parent / f"output_{mission_file.stem}" / "plan.txt"
        plan_file.parent.mkdir(parents=True, exist_ok=True)
        plan_file.write_text(PLAN_TEXT, encoding="utf-8")
        return {"found": True, "status": "OPTIMAL", "objective": 10.0, "timespan": 120.0, "plan_text": PLAN_TEXT}

    def pareto(self, mission_path: str, evolution_params: dict[str, Any] | None) -> dict[str, Any]:
        """Return a finished run."""
        self.calls.append(("pareto", mission_path))
        return {"state": self.pareto_state, "message": "3 solutions"}

    def check_retries(self, mission_path: str) -> dict[str, Any]:
        """Return a finished check."""
        self.calls.append(("retries", mission_path))
        return {"checked": 3, "passed": 2}


@pytest.fixture
def source_json(tmp_path: Path) -> Path:
    """A mission JSON with a background image next to it, outside the data folder."""
    folder = tmp_path / "source" / "section"
    folder.mkdir(parents=True)
    (tmp_path / "source" / "background").mkdir()
    (tmp_path / "source" / "background" / "area.jpg").write_bytes(b"jpg")
    mission = {
        "metadata": {"name": "small"},
        "tasks": [],
        "constraints": {"mission_probability_of_success": 0.9},
        "background": {"path": "../background/area.jpg"},
    }
    path = folder / "planning_problem.json"
    path.write_text(json.dumps(mission), encoding="utf-8")
    return path


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    """The shared data folder."""
    return tmp_path / "data"


@pytest.fixture
def planner(data_dir: Path) -> FakePlanner:
    """A fake planner on the data folder."""
    data_dir.mkdir(parents=True, exist_ok=True)
    return FakePlanner(data_dir)


@pytest.fixture
def client(data_dir: Path, planner: FakePlanner) -> TestClient:
    """Test client of the app with the fake planner."""
    app = create_app(AdaptationSettings(data_dir=data_dir, planner_url="http://planner"), planner=planner)
    with TestClient(app) as test_client:
        yield test_client


def wait_run(client: TestClient, problem_id: str, run_id: str, timeout: float = 5.0) -> dict[str, Any]:
    """Poll a run until it leaves ``queued``/``running``."""
    deadline = time.monotonic() + timeout
    while True:
        run = client.get(f"/api/problems/{problem_id}/runs/{run_id}").json()
        if run["status"] not in ("queued", "running") or time.monotonic() > deadline:
            return run
        time.sleep(0.02)


def start(client: TestClient, source_json: Path, **solve: Any) -> dict[str, Any]:
    """Start a problem from ``source_json`` and wait for its first run."""
    response = client.post("/api/problems", json={"source_json_path": str(source_json), "solve": solve})
    assert response.status_code == 202, response.text
    body = response.json()
    wait_run(client, body["problem_id"], body["run_id"])
    return body


def test_ids() -> None:
    """Problem IDs have 12 digits; run IDs and file names follow the problem ID."""
    problem_id = ids.new_problem_id()
    assert len(problem_id) == 12 and problem_id.isdigit()
    assert ids.run_id(problem_id, 0) == problem_id
    assert ids.run_id(problem_id, 2) == f"{problem_id}_2"
    assert ids.problem_of(f"{problem_id}_2") == problem_id
    assert ids.mission_file_name("1_3", "pp", 120.0) == "1_3_pp_t120.json"
    assert ids.mission_file_name("1_3", "pp", 7.5) == "1_3_pp_t7.5.json"


def test_start_copies_json_and_solves(client: TestClient, source_json: Path, data_dir: Path, planner: FakePlanner) -> None:
    """Starting a problem makes its folder, initial JSON, manifest and plan."""
    body = start(client, source_json, run_pareto=True, check_retries=True)
    problem_id = body["problem_id"]
    assert body["run_id"] == problem_id
    assert body["json_path"] == f"{problem_id}/{problem_id}_planning_problem.json"
    mission = json.loads((data_dir / body["json_path"]).read_text())
    assert mission["_meta"] == {"problem_id": problem_id, "run_id": problem_id, "parent_run_id": None}
    assert mission["background"]["path"] == "area.jpg"
    assert (data_dir / problem_id / "area.jpg").is_file()
    manifest = json.loads((data_dir / problem_id / "manifest.json").read_text())
    assert not Path(manifest["source_json"]).is_absolute()
    assert (data_dir / manifest["source_json"]).resolve() == source_json.resolve()

    run = client.get(f"/api/problems/{problem_id}/runs/{problem_id}").json()
    assert run["status"] == "done"
    assert run["plan"]["found"] is True
    assert run["retries_message"] == "2 of 3 Pareto solutions pass with their retries"
    assert (data_dir / run["output_dir"] / "plan.txt").is_file()
    assert [c[0] for c in planner.calls] == ["plan", "pareto", "retries"]


def test_adapt_and_solve_chain(client: TestClient, source_json: Path, data_dir: Path) -> None:
    """Adapt twice: runs _1 and _2, each with its own JSON, output folder and parent link."""
    problem_id = start(client, source_json, run_pareto=False)["problem_id"]
    for index, minute in ((1, 120), (2, 300.5)):
        response = client.post(
            "/api/adapt",
            json={"problem_id": problem_id, "time_of_change": minute, "change_type": "min_success_probability", "new_mission_probability_of_success": 0.8, "change_description": f"change {index}"},
        )
        assert response.status_code == 201, response.text
        adapted = response.json()
        run_id = f"{problem_id}_{index}"
        assert adapted["run_id"] == run_id
        assert adapted["parent_run_id"] == (problem_id if index == 1 else f"{problem_id}_1")
        assert adapted["json_path"] == f"{problem_id}/{run_id}_planning_problem_t{minute:g}.json"
        assert adapted["output_dir"] == f"{problem_id}/output_{run_id}_planning_problem_t{minute:g}"

        mission = json.loads((data_dir / adapted["json_path"]).read_text())
        assert mission["_meta"]["parent_run_id"] == adapted["parent_run_id"]
        assert mission["metadata"] == {"name": "small"}
        saved = (data_dir / problem_id / "changes" / f"{run_id}_plan.txt").read_text()
        assert parse_plan(saved) == parse_plan(PLAN_TEXT)
        assert (adapted["change"], adapted["adaptation"], adapted["status"]) == ("C2", "none", "done")
        assert mission["constraints"]["mission_probability_of_success"] == 0.8

        solve = client.post(f"/api/problems/{problem_id}/runs/{run_id}/solve", json={"run_pareto": False})
        assert solve.status_code == 202
        assert wait_run(client, problem_id, run_id)["status"] == "done"
        assert (data_dir / adapted["output_dir"] / "plan.txt").is_file()

    manifest = client.get(f"/api/problems/{problem_id}").json()
    assert [r["run_id"] for r in manifest["runs"]] == [problem_id, f"{problem_id}_1", f"{problem_id}_2"]
    assert (data_dir / problem_id / "manifest.json").is_file()
    assert client.get("/api/problems").json()[0]["runs"] == 3


def test_adapt_from_given_parent_with_plan(client: TestClient, source_json: Path) -> None:
    """A change can branch from an older run, with the plan given in the request."""
    problem_id = start(client, source_json, run_pareto=False)["problem_id"]
    client.post("/api/adapt", json={"problem_id": problem_id, "time_of_change": 10, "change_type": "min_success_probability", "new_mission_probability_of_success": 0.8, "change_description": "a"})
    response = client.post(
        "/api/adapt",
        json={
            "problem_id": problem_id,
            "time_of_change": 20,
            "change_type": "min_success_probability", "new_mission_probability_of_success": 0.8, "change_description": "b",
            "plan": PLAN_TEXT,
            "parent_run_id": problem_id,
        },
    )
    assert response.json()["parent_run_id"] == problem_id
    assert response.json()["run_id"] == f"{problem_id}_2"


def test_no_plan_and_failed_pareto(client: TestClient, source_json: Path, planner: FakePlanner) -> None:
    """No plan and a failed Pareto front are recorded in the run."""
    planner.found = False
    body = start(client, source_json)
    assert client.get(f"/api/problems/{body['problem_id']}/runs/{body['run_id']}").json()["status"] == "no_plan"
    planner.found, planner.pareto_state = True, "error"
    body = start(client, source_json)
    run = client.get(f"/api/problems/{body['problem_id']}/runs/{body['run_id']}").json()
    assert run["status"] == "failed" and run["step"] == "pareto"


def test_data_dir_mismatch_fails_run(client: TestClient, source_json: Path, planner: FakePlanner, tmp_path: Path) -> None:
    """A planner on another data folder makes the run fail with a clear message."""
    planner._data_dir = tmp_path / "elsewhere"
    body = start(client, source_json)
    run = client.get(f"/api/problems/{body['problem_id']}/runs/{body['run_id']}").json()
    assert run["status"] == "failed" and "--data-dir" in run["message"]


def test_errors(client: TestClient, tmp_path: Path) -> None:
    """Unknown problems, runs and source files are answered with 404; bad IDs with 422."""
    assert client.post("/api/problems", json={"source_json_path": str(tmp_path / "no.json")}).status_code == 404
    assert client.get("/api/problems/123456789012").status_code == 404
    assert client.get("/api/problems/12").status_code == 422
    assert client.get("/api/problems/123456789012/runs/999999999999_1").status_code == 404
    response = client.post("/api/adapt", json={"problem_id": "123456789012", "time_of_change": 1, "change_type": "min_success_probability", "new_mission_probability_of_success": 0.8, "change_description": "x"})
    assert response.status_code == 404


def test_adapt_rejects_unknown_change_type(client: TestClient, source_json: Path) -> None:
    """Only the change types C1 to C4 are accepted; anything else (or none) is answered with 422."""
    problem_id = start(client, source_json)["problem_id"]
    base = {"problem_id": problem_id, "time_of_change": 5, "change_description": "x"}
    assert client.post("/api/adapt", json={**base, "change_type": "weather"}).status_code == 422
    assert client.post("/api/adapt", json=base).status_code == 422
