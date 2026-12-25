"""Tests of ``POST /api/adapt`` with a task failure (C1), with a fake planner on the small mission."""

from __future__ import annotations

import copy
import json
from pathlib import Path

from adapt_data import ROOMY_PLAN, SMALL_MISSION, SMALL_PLAN
from adapt_helpers import FakePlanner, fail, read, start_without_front, wait_run
from fastapi.testclient import TestClient

from arch_plan_adaptation.core.plan_text import parse_plan


class TestA1RightShift:
    def test_run_is_done_without_the_planner(self, client: TestClient, problem_id: str, planner: FakePlanner) -> None:
        calls = list(planner.calls)
        adapted = fail(client, problem_id, 40)
        assert (adapted["adaptation"], adapted["status"]) == ("A1", "done")
        assert adapted["agents_with_new_plan"] == ["human1"]
        assert adapted["adaptation_reason"] == "right-shift is valid: human1 +10.7 min"
        assert planner.calls == calls
        run = adapted["run"]
        assert (run["failed_task"], run["adaptation"], run["step"]) == ("harvest_r2", "A1", "shift")
        assert (run["plan"]["timespan"], run["plan"]["lateness"]) == (155.0, 0.0)

    def test_only_the_failed_agent_changes(self, client: TestClient, problem_id: str, data_dir: Path) -> None:
        adapted = fail(client, problem_id, 40)
        new_plan = parse_plan(read(data_dir, adapted["output_dir"], "plan_remaining.txt"))
        old_plan = parse_plan(ROOMY_PLAN)
        assert [a for a in new_plan if a.agent_id != "human1"] == [a for a in old_plan if a.agent_id != "human1"]
        times = {a.task: (a.start, a.end) for a in new_plan if a.agent_id == "human1" and a.is_task}
        assert times["harvest_r1"] == (60, 1560)
        assert times["harvest_r2"] == (2400, 3900)
        assert times["deliver_cp_r2"] == (3900, 4040)

    def test_mission_stays_the_same(self, client: TestClient, problem_id: str, data_dir: Path) -> None:
        mission = json.loads(read(data_dir, fail(client, problem_id, 40)["json_path"]))
        assert mission.pop("_meta")["failed_task"] == "harvest_r2"
        assert mission == SMALL_MISSION

    def test_plan_shows_the_failed_attempt_and_the_retry(self, client: TestClient, problem_id: str, data_dir: Path) -> None:
        whole = read(data_dir, fail(client, problem_id, 40)["output_dir"], "plan.txt")
        assert "dotask(human1, harvest_r2, r2_end, r2_start) [1760, 2400]" in whole
        assert "dotask(human1, harvest_r2#retry1, r2_end, r2_start) [2400, 3900]" in whole
        assert len(parse_plan(whole)) == len(parse_plan(ROOMY_PLAN)) + 1

    def test_front_keeps_the_solutions_that_allow_the_failure(self, client: TestClient, problem_id: str, data_dir: Path) -> None:
        adapted = fail(client, problem_id, 40)
        assert adapted["run"]["pareto_message"] == "1 of 2 Pareto solutions comply"
        front = json.loads(read(data_dir, adapted["output_dir"], "plan_alternatives.json"))
        assert [s["paretoSolutionId"] for s in front["pareto"]] == [1]
        assert front["pareto"][0]["tasksRetries"][0]["maxRetry"] == 1

    def test_second_failure_counts_both(self, client: TestClient, problem_id: str, data_dir: Path) -> None:
        fail(client, problem_id, 40)
        adapted = fail(client, problem_id, 50)
        assert adapted["adaptation"] == "A1"
        whole = read(data_dir, adapted["output_dir"], "plan.txt")
        assert "harvest_r2#retry1, r2_end, r2_start) [2400, 3000]" in whole
        assert "harvest_r2#retry2, r2_end, r2_start) [3000, 4500]" in whole
        front = json.loads(read(data_dir, adapted["output_dir"], "plan_alternatives.json"))
        assert front["pareto"][0]["tasksRetries"][0]["maxRetry"] == 0


def start_tight(client: TestClient, planner: FakePlanner, tmp_path: Path, max_duration: float) -> str:
    """A problem from the tight plan (the final delivery right after row 2), with a given deadline."""
    planner.initial_plan = SMALL_PLAN
    mission = copy.deepcopy(SMALL_MISSION)
    mission["constraints"]["max_duration"] = max_duration
    source = tmp_path / "planning_problem.json"
    source.write_text(json.dumps(mission), encoding="utf-8")
    body = client.post("/api/problems", json={"source_json_path": str(source)}).json()
    wait_run(client, body["problem_id"], body["run_id"])
    return body["problem_id"]


class TestA1RightShiftOfSeveralAgents:
    def test_waiting_agent_gets_a_new_plan(self, client: TestClient, planner: FakePlanner, tmp_path: Path, data_dir: Path) -> None:
        adapted = fail(client, start_tight(client, planner, tmp_path, 480), 40)
        assert adapted["adaptation"] == "A1"
        assert adapted["agents_with_new_plan"] == ["human1", "tractor1"]
        assert adapted["adaptation_reason"] == "right-shift is valid: human1 +10.7 min, tractor1 +10.7 min"
        assert "dotask(tractor1, final_delivery, cp, winery) [4040, 4340]" in read(data_dir, adapted["output_dir"], "plan.txt")


class TestA3:
    def test_right_shift_that_misses_the_deadline(
        self, client: TestClient, planner: FakePlanner, tmp_path: Path, data_dir: Path
    ) -> None:
        """The plan ends at minute 61.7; pushed later it would end at minute 72.3, after 65."""
        adapted = fail(client, start_tight(client, planner, tmp_path, 65), 40)
        assert adapted["adaptation"] == "A3"
        assert "the mission ends at minute 72.3, after max_duration (65 min)" in adapted["adaptation_reason"]
        assert adapted["run"]["agents_with_new_plan"] == ["human1", "tractor1"]
        mission = json.loads(read(data_dir, adapted["json_path"]))
        assert "harvest_r1" not in [t["id"] for t in mission["tasks"]]
        human = next(a for a in mission["agents"] if a["id"] == "human1")
        assert (human["initial_location"], human["available_at"]) == ("r2_end", 40.0)

    def test_third_failure_needs_a_new_plan(self, client: TestClient, problem_id: str, data_dir: Path, planner: FakePlanner) -> None:
        fail(client, problem_id, 40)
        fail(client, problem_id, 50)
        adapted = fail(client, problem_id, 60)
        assert adapted["adaptation"] == "A3"
        assert adapted["adaptation_reason"] == "no Pareto solution allows the failures so far (harvest_r2: 3)"
        assert [c[0] for c in planner.calls[-3:]] == ["plan", "pareto", "retries"]

        mission = json.loads(read(data_dir, adapted["json_path"]))
        human = next(a for a in mission["agents"] if a["id"] == "human1")
        assert next(c for c in human["tasks"] if c["id"] == "harvest")["number_of_retries"] == 0
        output = data_dir / adapted["output_dir"]
        assert "harvest_r2#retry3" in (output / "plan.txt").read_text(encoding="utf-8")
        assert (output / "plan.txt").stat().st_mtime <= (output / "plan_alternatives.json").stat().st_mtime

    def test_plans_are_joined_even_if_the_pareto_front_fails(
        self, client: TestClient, tmp_path: Path, data_dir: Path, planner: FakePlanner
    ) -> None:
        problem = start_without_front(client, tmp_path)
        planner.pareto_state = "error"
        body = {"problem_id": problem, "change_type": "task_failure", "time_of_change": 40, "change_description": "x", "failed_task": "harvest_r2"}
        adapted = client.post("/api/adapt", json=body).json()
        run = wait_run(client, problem, adapted["run_id"])
        assert (adapted["adaptation"], run["status"], run["step"]) == ("A3", "failed", "pareto")
        assert "harvest_r2#retry1" in read(data_dir, adapted["output_dir"], "plan.txt")

    def test_no_pareto_front_means_a3(self, client: TestClient, tmp_path: Path) -> None:
        assert fail(client, start_without_front(client, tmp_path), 40)["adaptation"] == "A3"


class TestErrors:
    def test_task_not_running_at_that_time(self, client: TestClient, problem_id: str) -> None:
        body = {"problem_id": problem_id, "change_type": "task_failure", "time_of_change": 1, "change_description": "x", "failed_task": "harvest_r2"}
        response = client.post("/api/adapt", json=body)
        assert response.status_code == 422 and "harvest_r2" in response.json()["detail"]

    def test_failed_task_is_required(self, client: TestClient, problem_id: str) -> None:
        body = {"problem_id": problem_id, "change_type": "task_failure", "time_of_change": 40, "change_description": "x"}
        assert client.post("/api/adapt", json=body).status_code == 422

    def test_parent_without_plan(self, client: TestClient, tmp_path: Path) -> None:
        source = tmp_path / "planning_problem.json"
        source.write_text(json.dumps(SMALL_MISSION), encoding="utf-8")
        problem = client.post("/api/problems", json={"source_json_path": str(source), "solve": None}).json()["problem_id"]
        body = {"problem_id": problem, "change_type": "task_failure", "time_of_change": 40, "change_description": "x", "failed_task": "harvest_r2"}
        response = client.post("/api/adapt", json=body)
        assert response.status_code == 422 and "has no plan" in response.json()["detail"]
