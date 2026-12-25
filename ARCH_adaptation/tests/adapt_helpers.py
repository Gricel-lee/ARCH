"""Fake planner and helpers shared by the tests of ``POST /api/adapt`` (C1 to C4).

The fixtures that use them (``data_dir``, ``planner``, ``client``, ``problem_id``) are in ``conftest.py``.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from adapt_data import ROOMY_PLAN, SMALL_MISSION
from fastapi.testclient import TestClient

from arch_plan_adaptation.core.plan_text import parse_plan

REMAINING_PLAN: str = """SequentialPlan:
    dotask(human1, harvest_r2, r2_end, r2_start) [2400, 3900]
    dotask(human1, deliver_cp_r2, r2_start, cp) [3900, 4040]
    dotask(tractor1, final_delivery, cp, winery) [4040, 4340]
"""
"""What the fake planner plans for a mission without harvest_r1 (after harvest_r2 fails at minute 40)."""


def solution(solution_id: int, harvest_r2_retries: int) -> dict[str, Any]:
    """A Pareto solution that allows ``harvest_r2_retries`` retries of harvest_r2."""
    retries = [{"maxRetry": harvest_r2_retries, "agent": "human1", "task": "harvest_r2", "variable": "v"}]
    return {"paretoSolutionId": solution_id, "QoS": {"probabilitySucc": 0.95, "cost": 70.0}, "tasksRetries": retries}


class FakePlanner:
    """``PlannerApi`` on the small mission: fixed plans and a given Pareto front."""

    def __init__(self, data_dir: Path, front: list[dict[str, Any]]) -> None:
        """Serve ``data_dir``; ``front`` is the Pareto front written for every mission."""
        self._data_dir = data_dir.resolve()
        self.front = front
        self.initial_plan = ROOMY_PLAN
        self.pareto_state = "done"
        self.calls: list[tuple[str, str]] = []

    def data_dir(self) -> str:
        """The data folder."""
        return str(self._data_dir)

    def output_dir(self, mission_path: str) -> Path:
        """Where the planner saves the outputs of a mission."""
        mission_file = self._data_dir / mission_path
        folder = mission_file.parent / f"output_{mission_file.stem}"
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def plan(self, mission: dict[str, Any], mission_path: str, options: dict[str, Any]) -> dict[str, Any]:
        """Save the small plan, or the plan of the remaining tasks."""
        self.calls.append(("plan", mission_path))
        tasks = {task["id"] for task in mission["tasks"]}
        text = self.initial_plan if "harvest_r1" in tasks else REMAINING_PLAN
        (self.output_dir(mission_path) / "plan.txt").write_text(text, encoding="utf-8")
        return {"found": True, "status": "OPTIMAL", "objective": 1.0, "timespan": 70.0}

    def pareto(self, mission_path: str, evolution_params: dict[str, Any] | None) -> dict[str, Any]:
        """Save the Pareto front of the saved plan."""
        self.calls.append(("pareto", mission_path))
        if self.pareto_state != "done":
            return {"state": self.pareto_state, "message": "EvoChecker failed"}
        output = self.output_dir(mission_path)
        plan = (output / "plan.txt").read_text(encoding="utf-8")
        front = {"plan": [{"name": a.kind, "taskId": a.task} for a in parse_plan(plan)], "pareto": self.front, "minProbability": 0.9}
        (output / "plan_alternatives.json").write_text(json.dumps(front), encoding="utf-8")
        return {"state": "done", "message": f"{len(self.front)} solutions"}

    def check_retries(self, mission_path: str) -> dict[str, Any]:
        """Count the Pareto solutions saved next to the mission."""
        self.calls.append(("retries", mission_path))
        front = json.loads((self.output_dir(mission_path) / "plan_alternatives.json").read_text(encoding="utf-8"))
        return {"checked": len(front["pareto"]), "passed": len(front["pareto"])}


def start_without_front(client: TestClient, tmp_path: Path) -> str:
    """A problem started from the small mission, solved without a Pareto front."""
    source = tmp_path / "planning_problem.json"
    source.write_text(json.dumps(SMALL_MISSION), encoding="utf-8")
    body = client.post("/api/problems", json={"source_json_path": str(source), "solve": {"run_pareto": False}}).json()
    wait_run(client, body["problem_id"], body["run_id"])
    return body["problem_id"]


def wait_run(client: TestClient, problem_id: str, run_id: str, timeout: float = 5.0) -> dict[str, Any]:
    """Poll a run until it leaves ``queued``/``running``."""
    deadline = time.monotonic() + timeout
    while True:
        run = client.get(f"/api/problems/{problem_id}/runs/{run_id}").json()
        if run["status"] not in ("queued", "running") or time.monotonic() > deadline:
            return run
        time.sleep(0.02)


def fail(client: TestClient, problem_id: str, minute: float, task: str = "harvest_r2") -> dict[str, Any]:
    """Report that ``task`` failed at ``minute``, and wait for the new run."""
    body = {
        "problem_id": problem_id,
        "change_type": "task_failure",
        "time_of_change": minute,
        "change_description": f"{task} failed",
        "failed_task": task,
    }
    response = client.post("/api/adapt", json=body)
    assert response.status_code == 201, response.text
    adapted = response.json()
    run = wait_run(client, problem_id, adapted["run_id"])
    assert run["status"] == "done", run["message"]
    return {**adapted, "run": run}


def read(data_dir: Path, *parts: str) -> str:
    """Text of a file in the data folder."""
    return data_dir.joinpath(*parts).read_text(encoding="utf-8")
