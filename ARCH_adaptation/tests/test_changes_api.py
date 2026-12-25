"""Tests of ``POST /api/adapt`` with changes C2 to C4, of the change log, and of a chain of changes."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from adapt_data import ROOMY_PLAN
from adapt_helpers import FakePlanner, fail, read, solution, wait_run
from fastapi.testclient import TestClient

MINUTE: float = 20.0
"""harvest_r1 is in progress (plan time 1200); every later task is still to do."""


def with_probability(solution_id: int, harvest_r2_retries: int, probability: float) -> dict[str, Any]:
    """A Pareto solution with the given probability of mission success."""
    return {**solution(solution_id, harvest_r2_retries), "QoS": {"probabilitySucc": probability, "cost": 70.0}}


@pytest.fixture
def planner(data_dir: Path) -> FakePlanner:
    """A fake planner whose front has two solutions: probability 0.95 (2 retries) and 0.92 (none)."""
    return FakePlanner(data_dir, [with_probability(1, 2, 0.95), with_probability(2, 0, 0.92)])


def change(client: TestClient, problem_id: str, change_type: str, **values: Any) -> dict[str, Any]:
    """Send a change at ``MINUTE`` and wait for its run."""
    body = {"problem_id": problem_id, "change_type": change_type, "time_of_change": MINUTE, "change_description": "test", **values}
    response = client.post("/api/adapt", json=body)
    assert response.status_code == 201, response.text
    adapted = response.json()
    return {**adapted, "run": wait_run(client, problem_id, adapted["run_id"])}


def front_ids(data_dir: Path, adapted: dict[str, Any]) -> list[int]:
    """Ids of the Pareto solutions saved for a run."""
    front = json.loads(read(data_dir, adapted["output_dir"], "plan_alternatives.json"))
    return [s["paretoSolutionId"] for s in front["pareto"]]


class TestC2:
    def test_lower_target_needs_no_adaptation(self, client: TestClient, problem_id: str, data_dir: Path) -> None:
        adapted = change(client, problem_id, "min_success_probability", new_mission_probability_of_success=0.8)
        assert (adapted["change"], adapted["adaptation"], adapted["status"]) == ("C2", "none", "done")
        assert front_ids(data_dir, adapted) == [1, 2]
        assert read(data_dir, adapted["output_dir"], "plan.txt").strip() == ROOMY_PLAN.strip()
        mission = json.loads(read(data_dir, adapted["json_path"]))
        assert mission["constraints"]["mission_probability_of_success"] == 0.8

    def test_lower_target_can_add_solutions(self, client: TestClient, problem_id: str, data_dir: Path) -> None:
        """After 0.93 keeps only solution 1, going back to 0.9 adds solution 2 again: nothing is removed."""
        first = change(client, problem_id, "min_success_probability", new_mission_probability_of_success=0.93)
        assert first["adaptation"] == "A1"
        adapted = change(client, problem_id, "min_success_probability", new_mission_probability_of_success=0.9)
        assert (adapted["adaptation"], adapted["adaptation_reason"]) == ("none", "no Pareto solution is removed: 2 reach 0.9")
        assert front_ids(data_dir, adapted) == [1, 2]

    def test_higher_target_keeps_the_solutions_that_reach_it(
        self, client: TestClient, problem_id: str, data_dir: Path, planner: FakePlanner
    ) -> None:
        calls = list(planner.calls)
        adapted = change(client, problem_id, "min_success_probability", new_mission_probability_of_success=0.93)
        assert (adapted["adaptation"], adapted["adaptation_reason"]) == ("A1", "1 of 2 Pareto solutions reach 0.93")
        assert front_ids(data_dir, adapted) == [1]
        assert planner.calls == calls

    def test_target_no_solution_reaches_means_a3(self, client: TestClient, problem_id: str, planner: FakePlanner) -> None:
        adapted = change(client, problem_id, "min_success_probability", new_mission_probability_of_success=0.99)
        assert adapted["adaptation"] == "A3" and adapted["run"]["status"] == "done"
        assert [c[0] for c in planner.calls[-3:]] == ["plan", "pareto", "retries"]

    def test_failure_after_c2_uses_the_new_target(self, client: TestClient, problem_id: str, data_dir: Path) -> None:
        """After C2 keeps only solution 1, a failure of harvest_r2 is still allowed (2 retries)."""
        change(client, problem_id, "min_success_probability", new_mission_probability_of_success=0.93)
        adapted = fail(client, problem_id, 40)
        assert adapted["adaptation"] == "A1"
        assert front_ids(data_dir, adapted) == [1]


class TestC3:
    def test_lower_minimum_needs_no_adaptation(self, client: TestClient, problem_id: str) -> None:
        adapted = change(client, problem_id, "min_assignment_probability", new_min_assignment_probability=0.6)
        assert (adapted["change"], adapted["adaptation"], adapted["status"]) == ("C3", "none", "done")

    def test_agent_below_the_minimum_means_a3(self, client: TestClient, problem_id: str, data_dir: Path) -> None:
        """The drone succeeds with 0.95, below 0.97."""
        adapted = change(client, problem_id, "min_assignment_probability", new_min_assignment_probability=0.97)
        assert adapted["adaptation"] == "A3"
        assert "drone1 for drone_run#1 (0.95)" in adapted["adaptation_reason"]
        mission = json.loads(read(data_dir, adapted["json_path"]))
        assert mission["constraints"]["min_assignment_probability"] == 0.97
        assert "harvest_r1" not in [t["id"] for t in mission["tasks"]]


class TestC4:
    def test_higher_probability_is_only_logged(self, client: TestClient, problem_id: str) -> None:
        adapted = change(client, problem_id, "agent_task_probability", agent="human1", task="harvest_r2", new_probability_of_success=0.99)
        assert (adapted["change"], adapted["adaptation"]) == ("C4", "none")
        assert "lower bounds" in adapted["adaptation_reason"]

    def test_task_in_progress_needs_no_adaptation(self, client: TestClient, problem_id: str) -> None:
        adapted = change(client, problem_id, "agent_task_probability", agent="human1", task="harvest_r1", new_probability_of_success=0.6)
        assert adapted["adaptation"] == "none"
        assert adapted["adaptation_reason"] == "human1 has no run of harvest_r1 left to do"

    def test_lower_probability_means_a2(self, client: TestClient, problem_id: str, data_dir: Path, planner: FakePlanner) -> None:
        adapted = change(client, problem_id, "agent_task_probability", agent="human1", task="harvest_r2", new_probability_of_success=0.8)
        run = adapted["run"]
        assert (adapted["adaptation"], run["adaptation"], run["status"]) == ("A2", "A2", "done")
        assert [c[0] for c in planner.calls[-2:]] == ["pareto", "retries"]
        mission = json.loads(read(data_dir, adapted["json_path"]))
        human = next(a for a in mission["agents"] if a["id"] == "human1")
        assert next(c for c in human["tasks"] if c["id"] == "harvest_harvest_r2")["probability_of_success"] == 0.8
        assert "harvest_r1" not in [t["id"] for t in mission["tasks"]]
        remaining = read(data_dir, adapted["output_dir"], "plan_remaining.txt")
        assert "harvest_r1" not in remaining and "dotask(human1, harvest_r2, r2_end, r2_start) [1760, 3260]" in remaining
        whole = read(data_dir, adapted["output_dir"], "plan.txt")
        assert "harvest_r1" in whole and "harvest_r2" in whole
        assert run["agents_with_new_plan"] == ["drone1", "human1", "tractor1"]

    def test_a2_without_a_solution_goes_on_as_a3(self, client: TestClient, problem_id: str, planner: FakePlanner) -> None:
        planner.front = [with_probability(3, 0, 0.5)]
        adapted = change(client, problem_id, "agent_task_probability", agent="human1", task="harvest_r2", new_probability_of_success=0.8)
        run = adapted["run"]
        assert (adapted["adaptation"], run["adaptation"]) == ("A2", "A3")
        assert "A2 found no Pareto solution reaching 0.9" in run["adaptation_reason"]
        assert [c[0] for c in planner.calls[-4:]] == ["pareto", "plan", "pareto", "retries"]

    def test_probability_below_the_minimum_means_a3(self, client: TestClient, problem_id: str) -> None:
        adapted = change(client, problem_id, "agent_task_probability", agent="human1", task="harvest_r2", new_probability_of_success=0.4)
        assert adapted["adaptation"] == "A3"
        assert "below the minimum assignment probability 0.5" in adapted["adaptation_reason"]

    def test_unknown_agent_or_task(self, client: TestClient, problem_id: str) -> None:
        base = {"problem_id": problem_id, "change_type": "agent_task_probability", "time_of_change": MINUTE, "change_description": "x"}
        response = client.post("/api/adapt", json={**base, "agent": "nobody", "task": "harvest_r2", "new_probability_of_success": 0.5})
        assert response.status_code == 422 and "no agent 'nobody'" in response.json()["detail"]
        response = client.post("/api/adapt", json={**base, "agent": "drone1", "task": "harvest_r2", "new_probability_of_success": 0.5})
        assert response.status_code == 422 and "cannot do task" in response.json()["detail"]
        response = client.post("/api/adapt", json={**base, "agent": "human1", "task": "harvest_r2", "new_probability_of_success": 2})
        assert response.status_code == 422


class TestChangeLog:
    def test_every_change_and_outcome_is_logged(self, client: TestClient, problem_id: str, tmp_path: Path) -> None:
        change(client, problem_id, "min_success_probability", new_mission_probability_of_success=0.93)
        change(client, problem_id, "agent_task_probability", agent="human1", task="harvest_r2", new_probability_of_success=0.8)
        lines = client.get(f"/api/problems/{problem_id}/log").json()
        summaries = [" ".join(line.split()[3:6]) for line in lines]
        assert summaries == [
            "run=" + f"{problem_id}_1 change=C2 adaptation=A1",
            "run=" + f"{problem_id}_1 outcome=done " + lines[1].split()[5],
            "run=" + f"{problem_id}_2 change=C4 adaptation=A2",
            "run=" + f"{problem_id}_2 outcome=done " + lines[3].split()[5],
        ]
        details = json.loads(lines[2].split(" ", 6)[6])
        assert (details["old_probability_of_success"], details["new_probability_of_success"]) == (0.98, 0.8)
        assert (tmp_path / "logs" / "adaptation.log").read_text(encoding="utf-8").count(f"problem={problem_id} ") == 4

    def test_log_of_an_unknown_problem(self, client: TestClient) -> None:
        assert client.get("/api/problems/123456789012/log").status_code == 404
