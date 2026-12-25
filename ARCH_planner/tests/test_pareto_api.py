"""Tests of the Pareto front routes: config.json settings, background runs and saved fronts.

EvoChecker itself is replaced by a stub, so these tests do not need Java.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from arch_plan.api.app import create_app
from arch_plan.api.deps import ApiSettings
from arch_plan.core.deterministic.solver import solve_deterministic
from arch_plan.core.mission_loader import parse_mission
from arch_plan.core.postprocessing_retries import RETRIES_OK_FILE, load_alternatives_retries
from arch_plan.core.uncertainty.config import (
    EvolutionParams,
    UncertaintyConfig,
    load_config,
    save_evolution_params,
)
from arch_plan.core.uncertainty.solution import (
    ALTERNATIVES_FILE,
    ParetoSolution,
    PlanAlternatives,
    PlanStepOut,
    QoS,
    TaskRetry,
    load_alternatives,
)
from arch_plan.services import pareto as pareto_service
from arch_plan.services.pareto import ParetoRun

EVOCHECKER_SECTION: dict[str, Any] = {
    "DIRECTORY": "apps/EvoChecker",
    "ALGORITHM": "NSGAII",
    "PROCESSORS": 1,
    "JAVA": "java",
    "JAVA_MAX_HEAP": "3g",
}
"""A complete EVOCHECKER section of config.json."""

MISSION_PATH = "farm/planning_problem.json"
OUTPUT_DIR = "farm/output_planning_problem"
PLAN_TEXT = "SequentialPlan:\n    dotask(tractor1, final_delivery, collection_point, final_destination) [0, 40]\n"


def alternatives(count: int = 2) -> PlanAlternatives:
    """A small Pareto front with ``count`` solutions."""
    return PlanAlternatives(
        plan=[],
        pareto=[
            ParetoSolution(
                paretoSolutionId=i,
                QoS=QoS(probabilitySucc=0.99 - 0.01 * i, cost=10.0 - i, meetsMinProbability=True),
                tasksRetries=[TaskRetry(maxRetry=i, agent="human1", task="harvest_row01", variable="v")],
            )
            for i in range(1, count + 1)
        ],
        minProbability=0.9,
    )


@pytest.fixture
def data_dir(tmp_path: Path, small_mission_data: dict[str, Any]) -> Path:
    """A data folder with one mission and its saved plan."""
    (tmp_path / "data" / OUTPUT_DIR).mkdir(parents=True)
    (tmp_path / "data" / MISSION_PATH).write_text(json.dumps(small_mission_data), encoding="utf-8")
    (tmp_path / "data" / OUTPUT_DIR / "plan.txt").write_text(PLAN_TEXT, encoding="utf-8")
    return tmp_path / "data"


@pytest.fixture
def config_file(tmp_path: Path) -> Path:
    """A config.json with EVOLUTION_PARAMS, EVOCHECKER and another section."""
    target = tmp_path / "config.json"
    target.write_text(
        json.dumps({"EVOLUTION_PARAMS": {"POPULATION_SIZE": 20}, "EVOCHECKER": EVOCHECKER_SECTION, "OTHER": {"keep": 1}})
    )
    return target


@pytest.fixture
def client(data_dir: Path, config_file: Path) -> TestClient:
    """HTTP client of an app on ``data_dir`` and ``config_file``."""
    return TestClient(create_app(ApiSettings(data_dir=data_dir, config_file=config_file)))


def wait_for_run(client: TestClient, timeout: float = 5.0) -> dict[str, Any]:
    """Poll the current run until it is no longer running and return it."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        out = client.get("/api/pareto/runs/current").json()
        if out["state"] != "running":
            return out
        time.sleep(0.02)
    raise AssertionError("The Pareto run did not finish")


class TestConfig:
    """Reading and saving EVOLUTION_PARAMS of config.json."""

    def test_save_writes_only_evolution_params(self, config_file: Path) -> None:
        save_evolution_params(EvolutionParams(POPULATION_SIZE=8), config_file)
        data = json.loads(config_file.read_text())
        assert set(data) == {"EVOLUTION_PARAMS", "EVOCHECKER", "OTHER"}
        assert data["OTHER"] == {"keep": 1} and data["EVOCHECKER"] == EVOCHECKER_SECTION
        assert load_config(config_file)[0].EVOLUTION_PARAMS.POPULATION_SIZE == 8

    def test_get_and_put(self, client: TestClient, config_file: Path) -> None:
        out = client.get("/api/pareto/config").json()
        assert out["config_file"] == str(config_file.resolve())
        assert out["evolution_params"]["POPULATION_SIZE"] == 20
        out["evolution_params"]["MAX_EVALUATIONS"] = 30
        assert client.put("/api/pareto/config", json=out["evolution_params"]).status_code == 200
        assert load_config(config_file)[0].EVOLUTION_PARAMS.MAX_EVALUATIONS == 30
        assert json.loads(config_file.read_text())["EVOCHECKER"] == EVOCHECKER_SECTION

    def test_invalid_values_are_refused(self, client: TestClient, config_file: Path) -> None:
        before = config_file.read_text()
        response = client.put("/api/pareto/config", json={"POPULATION_SIZE": 1})
        assert response.status_code == 422
        assert config_file.read_text() == before

    def test_missing_file(self, data_dir: Path, tmp_path: Path) -> None:
        missing = tmp_path / "missing.json"
        client = TestClient(create_app(ApiSettings(data_dir=data_dir, config_file=missing)))
        assert client.get("/api/pareto/config").status_code == 404
        assert client.put("/api/pareto/config", json={"POPULATION_SIZE": 4}).status_code == 404
        assert not missing.exists()


class TestSaved:
    """The Pareto front saved next to a mission."""

    def test_missing_front(self, client: TestClient) -> None:
        assert client.get("/api/pareto/saved", params={"mission_path": MISSION_PATH}).status_code == 404

    def test_refused_path(self, client: TestClient) -> None:
        response = client.get("/api/pareto/saved", params={"mission_path": "../x.json"})
        assert response.status_code == 400

    def test_saved_front_and_staleness(self, client: TestClient, data_dir: Path) -> None:
        front = alternatives().write(data_dir / OUTPUT_DIR / ALTERNATIVES_FILE)
        out = client.get("/api/pareto/saved", params={"mission_path": MISSION_PATH}).json()
        assert out["alternatives_file"] == f"{OUTPUT_DIR}/{ALTERNATIVES_FILE}"
        assert len(out["alternatives"]["pareto"]) == 2
        plan = data_dir / OUTPUT_DIR / "plan.txt"
        os.utime(plan, (front.stat().st_mtime + 10, front.stat().st_mtime + 10))
        out = client.get("/api/pareto/saved", params={"mission_path": MISSION_PATH}).json()
        assert out["plan_is_newer"] is True


class TestRuns:
    """Background runs of EvoChecker (stubbed)."""

    @pytest.fixture
    def calls(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        """Replace EvoChecker by a stub that writes a front; returns the recorded calls."""
        recorded: list[dict[str, Any]] = []

        def fake(mission_file: Path, config_file: Path, config: UncertaintyConfig) -> Any:
            recorded.append({"mission_file": mission_file, "config_file": config_file, "config": config})
            target = alternatives(3).write(mission_file.parent / "output_planning_problem" / ALTERNATIVES_FILE)
            evochecker = type("Result", (), {"elapsed": 1.5})()
            fields = {"alternatives": load_alternatives(target), "alternatives_file": target, "evochecker": evochecker}
            return type("Run", (), fields)()

        monkeypatch.setattr(pareto_service, "generate_alternative_plans", fake)
        return recorded

    def test_idle_before_any_run(self, client: TestClient) -> None:
        assert client.get("/api/pareto/runs/current").json()["state"] == "idle"

    def test_run_uses_given_config_and_saves_front(
        self, client: TestClient, calls: list[dict[str, Any]], config_file: Path
    ) -> None:
        body = {"mission_path": MISSION_PATH, "evolution_params": {"POPULATION_SIZE": 6}}
        response = client.post("/api/pareto/runs", json=body)
        assert response.status_code == 202
        out = wait_for_run(client)
        assert out["state"] == "done" and "3 solutions" in out["message"]
        assert calls[0]["config"].EVOLUTION_PARAMS.POPULATION_SIZE == 6
        assert calls[0]["config"].EVOCHECKER.model_dump() == EVOCHECKER_SECTION
        assert calls[0]["config_file"] == config_file.resolve()
        saved = client.get("/api/pareto/saved", params={"mission_path": MISSION_PATH}).json()
        assert len(saved["alternatives"]["pareto"]) == 3

    def test_failure_is_reported(self, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
        def failing(*args: Any, **kwargs: Any) -> None:
            raise RuntimeError("EvoChecker exited with code 1")

        monkeypatch.setattr(pareto_service, "generate_alternative_plans", failing)
        client.post("/api/pareto/runs", json={"mission_path": MISSION_PATH})
        out = wait_for_run(client)
        assert out["state"] == "error" and "code 1" in out["message"]

    def test_one_run_at_a_time(self, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
        release = threading.Event()

        def blocking(*args: Any, **kwargs: Any) -> None:
            release.wait(5)
            raise RuntimeError("stopped")

        monkeypatch.setattr(pareto_service, "generate_alternative_plans", blocking)
        assert client.post("/api/pareto/runs", json={"mission_path": MISSION_PATH}).status_code == 202
        assert client.post("/api/pareto/runs", json={"mission_path": MISSION_PATH}).status_code == 409
        release.set()
        wait_for_run(client)

    def test_needs_mission_and_saved_plan(self, client: TestClient, data_dir: Path) -> None:
        assert client.post("/api/pareto/runs", json={"mission_path": "nope/planning_problem.json"}).status_code == 404
        assert client.post("/api/pareto/runs", json={"mission_path": "../x.json"}).status_code == 400
        (data_dir / OUTPUT_DIR / "plan.txt").unlink()
        response = client.post("/api/pareto/runs", json={"mission_path": MISSION_PATH})
        assert response.status_code == 404 and "deterministic plan" in response.json()["detail"]


def test_log_of_a_previous_run_is_not_shown(tmp_path: Path) -> None:
    """Only a log written after the run started is shown."""
    log = tmp_path / "evochecker_log.txt"
    log.write_text("old run\n")
    run = ParetoRun(mission_path=MISSION_PATH, log_file=log, started=time.time() + 10)
    assert run.log_tail() == []
    run = ParetoRun(mission_path=MISSION_PATH, log_file=log, started=time.time() - 10)
    assert run.log_tail() == ["old run"]


class TestRetryCheck:
    """CP check of the saved Pareto front, with every retry in the plan."""

    @pytest.fixture
    def front(self, data_dir: Path, small_mission_data: dict[str, Any]) -> PlanAlternatives:
        """A solved plan of a mission whose hard deadline is just after the plan's end, and a
        Pareto front with two solutions: no retries (passes) and 3 harvest retries (too late)."""
        solution = solve_deterministic(parse_mission(small_mission_data), time_limit=30)
        assert solution is not None
        small_mission_data["constraints"]["max_duration"] = solution.timespan + 0.5
        (data_dir / MISSION_PATH).write_text(json.dumps(small_mission_data), encoding="utf-8")
        tasks = [a for a in solution.actions if a.kind == "dotask"]
        harvest = next(a.task for a in tasks if a.task and a.task.startswith("harvest"))

        def pareto(solution_id: int, retries: int) -> ParetoSolution:
            entries = [
                TaskRetry(maxRetry=retries if a.task == harvest else 0, agent=a.agent_id, task=a.task or "", variable="v")
                for a in tasks
            ]
            qos = QoS(probabilitySucc=0.9 + 0.01 * retries, cost=10.0 + retries, meetsMinProbability=True)
            return ParetoSolution(paretoSolutionId=solution_id, QoS=qos, tasksRetries=entries)

        plan = [PlanStepOut.from_action(a) for a in solution.actions]
        front = PlanAlternatives(plan=plan, pareto=[pareto(1, 0), pareto(2, 3)], minProbability=0.9)
        front.write(data_dir / OUTPUT_DIR / ALTERNATIVES_FILE)
        return front

    def test_check_saves_and_returns_only_passed(
        self, client: TestClient, data_dir: Path, front: PlanAlternatives
    ) -> None:
        response = client.post("/api/pareto/retries/check", json={"mission_path": MISSION_PATH})
        assert response.status_code == 200
        out = response.json()
        assert out["alternatives_file"] == f"{OUTPUT_DIR}/{RETRIES_OK_FILE}"
        assert (out["checked"], out["passed"]) == (2, 1)
        assert [s["paretoSolutionId"] for s in out["alternatives"]["pareto"]] == [1]
        saved = load_alternatives_retries(data_dir / OUTPUT_DIR / RETRIES_OK_FILE)
        assert [s.meetsAllConstraints for s in saved.pareto] == [True, False]
        assert {v.kind for v in saved.pareto[1].retryCheck.violations} == {"deadline"}
        assert (data_dir / OUTPUT_DIR / "retries" / "plan_retries_2.txt").is_file()

    def test_saved_check_and_staleness(self, client: TestClient, data_dir: Path, front: PlanAlternatives) -> None:
        params = {"mission_path": MISSION_PATH}
        assert client.get("/api/pareto/retries/saved", params=params).status_code == 404
        client.post("/api/pareto/retries/check", json=params)
        out = client.get("/api/pareto/retries/saved", params=params).json()
        assert out["passed"] == 1 and out["front_is_newer"] is False
        checked = data_dir / OUTPUT_DIR / RETRIES_OK_FILE
        later = checked.stat().st_mtime + 10
        os.utime(data_dir / OUTPUT_DIR / ALTERNATIVES_FILE, (later, later))
        assert client.get("/api/pareto/retries/saved", params=params).json()["front_is_newer"] is True

    def test_needs_mission_and_front(self, client: TestClient) -> None:
        assert client.post("/api/pareto/retries/check", json={"mission_path": "../x.json"}).status_code == 400
        missing = client.post("/api/pareto/retries/check", json={"mission_path": "nope/planning_problem.json"})
        assert missing.status_code == 404
        no_front = client.post("/api/pareto/retries/check", json={"mission_path": MISSION_PATH})
        assert no_front.status_code == 404 and "Pareto front" in no_front.json()["detail"]

    def test_plan_that_does_not_match_the_mission(self, client: TestClient, data_dir: Path) -> None:
        step = PlanStepOut(
            name="dotask", agent="tractor1", initialLocation="winery", endLocation="cp", taskId="final_delivery", start=0, end=40
        )
        PlanAlternatives(plan=[step], pareto=[], minProbability=0.9).write(data_dir / OUTPUT_DIR / ALTERNATIVES_FILE)
        response = client.post("/api/pareto/retries/check", json={"mission_path": MISSION_PATH})
        assert response.status_code == 422 and "does not match the mission" in response.json()["detail"]
