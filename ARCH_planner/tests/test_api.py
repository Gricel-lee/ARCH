"""Tests of the planner UI backend: mission store, mission checks, HTTP routes and saved plans."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from arch_plan.api.app import create_app
from arch_plan.api.deps import ApiSettings
from arch_plan.core.deterministic.solution import PlanAction, parse_plan_line, parse_plan_text
from arch_plan.services.missions import check_mission_data, check_mission_text, mission_template
from arch_plan.storage.store import MissionStore, StoreError

MISSION_PATH = "farm/planning_problem.json"


@pytest.fixture
def data_dir(tmp_path: Path, small_mission_data: dict[str, Any]) -> Path:
    """A data folder with one valid mission, one broken file and one geo reference file."""
    (tmp_path / "farm").mkdir()
    (tmp_path / MISSION_PATH).write_text(json.dumps(small_mission_data), encoding="utf-8")
    (tmp_path / "farm" / "locations_geo.json").write_text(
        '{"metadata": {}, "locations": []}', encoding="utf-8"
    )
    (tmp_path / "broken.json").write_text('{"metadata": {"name": "x"}, "tasks": [', encoding="utf-8")
    return tmp_path


@pytest.fixture
def client(data_dir: Path) -> TestClient:
    """HTTP client of an app on ``data_dir``."""
    return TestClient(create_app(ApiSettings(data_dir=data_dir)))


class TestStore:
    """File storage of missions."""

    def test_lists_missions_and_broken_files_only(self, data_dir: Path) -> None:
        listed = {m.path: m for m in MissionStore(data_dir).list_missions()}
        assert set(listed) == {MISSION_PATH, "broken.json"}
        assert listed[MISSION_PATH].name == "small" and listed[MISSION_PATH].readable_json
        assert not listed["broken.json"].readable_json

    @pytest.mark.parametrize("path", ["../outside.json", "farm/../../outside.json", "notes.txt", ""])
    def test_refuses_paths(self, data_dir: Path, path: str) -> None:
        with pytest.raises(StoreError):
            MissionStore(data_dir).resolve(path)

    def test_plan_file_next_to_mission(self, data_dir: Path) -> None:
        store = MissionStore(data_dir)
        assert store.plan_file(MISSION_PATH) == data_dir / "farm" / "output_planning_problem" / "plan.txt"


class TestMissionCheck:
    """Mission checks report issues with their JSON location instead of raising."""

    def test_valid_mission(self, small_mission_data: dict[str, Any]) -> None:
        check = check_mission_data(small_mission_data)
        assert check.valid and check.stage == "ok" and not check.errors
        assert check.counts["tasks"] == len(small_mission_data["tasks"])

    def test_not_json(self) -> None:
        data, check = check_mission_text('{"metadata": ')
        assert data is None and check.stage == "json" and not check.valid
        assert "line 1" in check.issues[0].message

    def test_not_an_object(self) -> None:
        data, check = check_mission_text("[1, 2]")
        assert data is None and check.stage == "json"

    def test_template_lists_what_is_missing(self) -> None:
        check = check_mission_data(mission_template("demo"))
        assert not check.valid and check.stage == "fields"
        assert {tuple(i.location) for i in check.errors} == {
            ("locations",),
            ("agent_types",),
            ("task_types",),
            ("tasks",),
            ("agents",),
        }
        assert all(i.message.startswith("Add at least 1") for i in check.errors)

    def test_field_errors_name_the_entry(self, small_mission_data: dict[str, Any]) -> None:
        small_mission_data["agents"][1]["travel_speed_m_per_s"] = -1
        del small_mission_data["tasks"][0]["end_location"]
        check = check_mission_data(small_mission_data)
        paths = {i.path: i.message for i in check.errors}
        assert "agents[1] (drone1).travel_speed_m_per_s" in paths
        assert paths["tasks[0] (harvest_r1).end_location"] == "Missing required field"

    def test_unknown_field(self, small_mission_data: dict[str, Any]) -> None:
        small_mission_data["tasks"][0]["colour"] = "red"
        (issue,) = check_mission_data(small_mission_data).errors
        assert issue.location == ["tasks", 0, "colour"] and "Unknown field" in issue.message

    def test_reference_error(self, small_mission_data: dict[str, Any]) -> None:
        small_mission_data["paths"][0]["end_location"] = "nowhere"
        (issue,) = check_mission_data(small_mission_data).errors
        assert "unknown location 'nowhere'" in issue.message and issue.location == []

    def test_mission_level_error(self, small_mission_data: dict[str, Any]) -> None:
        small_mission_data["paths"] = [p for p in small_mission_data["paths"] if p["id"] != "air"]
        check = check_mission_data(small_mission_data)
        assert check.stage == "mission" and "drone_run" in check.errors[0].message

    def test_warnings_keep_the_mission_valid(self, small_mission_data: dict[str, Any]) -> None:
        small_mission_data["locations"].append({"id": "lonely", "coordinates": {"x": 0, "y": 0}})
        check = check_mission_data(small_mission_data)
        assert check.valid
        assert [(i.severity, i.location) for i in check.issues] == [("warning", ["locations", 7])]


class TestMissionRoutes:
    """/api/missions"""

    def test_list(self, client: TestClient) -> None:
        paths = [m["path"] for m in client.get("/api/missions").json()]
        assert paths == ["broken.json", MISSION_PATH]

    def test_open_valid(self, client: TestClient) -> None:
        out = client.get("/api/missions/file", params={"path": MISSION_PATH}).json()
        assert (
            out["path"] == MISSION_PATH
            and out["check"]["valid"]
            and out["data"]["metadata"]["name"] == "small"
        )

    def test_open_broken_returns_text(self, client: TestClient) -> None:
        out = client.get("/api/missions/file", params={"path": "broken.json"}).json()
        assert (
            out["data"] is None and out["text"].startswith('{"metadata"') and out["check"]["stage"] == "json"
        )

    def test_open_missing_and_refused(self, client: TestClient) -> None:
        assert client.get("/api/missions/file", params={"path": "nope.json"}).status_code == 404
        assert client.get("/api/missions/file", params={"path": "../x.json"}).status_code == 400

    def test_template(self, client: TestClient) -> None:
        out = client.get("/api/missions/template", params={"name": "demo"}).json()
        assert out["data"]["metadata"]["name"] == "demo" and out["path"] is None and not out["check"]["valid"]

    def test_vocabulary(self, client: TestClient) -> None:
        out = client.get("/api/missions/vocabulary").json()
        assert "lateness" in out["objective_variables"] and out["dependency_types"] == ["AND", "XOR"]

    def test_check_data_and_text(self, client: TestClient, small_mission_data: dict[str, Any]) -> None:
        assert client.post("/api/missions/check", json={"data": small_mission_data}).json()["check"]["valid"]
        assert client.post("/api/missions/check", json={"text": "{"}).json()["check"]["stage"] == "json"
        assert client.post("/api/missions/check", json={}).status_code == 422

    def test_save_draft_then_overwrite(self, client: TestClient, data_dir: Path) -> None:
        draft = mission_template("draft")
        out = client.put("/api/missions/file", json={"path": "new/draft.json", "data": draft})
        assert out.status_code == 200 and not out.json()["check"]["valid"]
        assert json.loads((data_dir / "new" / "draft.json").read_text())["metadata"]["name"] == "draft"
        again = {"path": "new/draft.json", "data": draft, "overwrite": False}
        assert client.put("/api/missions/file", json=again).status_code == 409
        assert "new/draft.json" in [m["path"] for m in client.get("/api/missions").json()]

    def test_save_keeps_comments(
        self, client: TestClient, data_dir: Path, small_mission_data: dict[str, Any]
    ) -> None:
        small_mission_data["_comment_tasks"] = "kept"
        client.put("/api/missions/file", json={"path": MISSION_PATH, "data": small_mission_data})
        assert json.loads((data_dir / MISSION_PATH).read_text())["_comment_tasks"] == "kept"

    def test_ui_page(self, client: TestClient) -> None:
        page = client.get("/")
        assert page.status_code == 200 and "Planning Problem Editor" in page.text


class TestPlanRoutes:
    """/api/plans"""

    def test_invalid_mission(self, client: TestClient) -> None:
        out = client.post("/api/plans", json={"mission": mission_template()})
        assert out.status_code == 422
        assert out.json()["detail"]["check"]["stage"] == "fields"

    def test_plan_save_and_read_back(
        self, client: TestClient, data_dir: Path, small_mission_data: dict[str, Any]
    ) -> None:
        request = {
            "mission": small_mission_data,
            "options": {"time_limit": 30},
            "mission_path": MISSION_PATH,
            "save_plan": True,
        }
        plan = client.post("/api/plans", json=request).json()
        assert plan["found"] and plan["status"] in {"OPTIMAL", "FEASIBLE"}
        assert plan["plan_file"] == "farm/output_planning_problem/plan.txt"
        assert any(a["task"] == "final_delivery" for a in plan["actions"])
        assert set(plan["agents"]) == {"human1", "drone1", "tractor1"}

        saved = client.get("/api/plans/saved", params={"mission_path": MISSION_PATH}).json()
        assert saved["plan_text"] == plan["plan_text"]
        key = lambda a: (a["start"], a["agent_id"], a["end"], a["kind"])  # noqa: E731
        assert sorted(saved["actions"], key=key) == sorted(plan["actions"], key=key)
        assert "farm/planning_problem.json" in [
            m["path"] for m in client.get("/api/missions").json() if m["has_plan"]
        ]

    def test_no_saved_plan(self, client: TestClient) -> None:
        assert client.get("/api/plans/saved", params={"mission_path": "broken.json"}).status_code == 404


class TestPlanText:
    """Reading SequentialPlan text back into actions."""

    def test_round_trip(self) -> None:
        actions = [
            PlanAction("move", "human1", "cp", "r1_start", 0, 14),
            PlanAction("dotask", "human1", "r1_start", "r1_end", 14, 705, "harvest_r1"),
            PlanAction("dotask", "drone1", "hp", "cp", 714, 728, "drone_run#2"),
        ]
        text = "SequentialPlan:\n" + "\n".join(f"    {a.to_line()}" for a in actions) + "\n"
        assert parse_plan_text(text) == actions

    @pytest.mark.parametrize("line", ["wait(human1) [0, 3]", "move(human1, a) [0, 3]", "dotask(h, t, a, b)"])
    def test_bad_lines(self, line: str) -> None:
        with pytest.raises(ValueError):
            parse_plan_line(line)


class TestBackground:
    """Optional background image of a mission, served for the editor only."""

    @pytest.fixture
    def with_image(self, data_dir: Path) -> Path:
        """An image next to the missions, and a file that is not an image."""
        (data_dir / "images").mkdir()
        (data_dir / "images" / "farm.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        (data_dir / "images" / "notes.txt").write_text("not an image")
        return data_dir

    def test_optional(self, small_mission_data: dict[str, Any]) -> None:
        assert check_mission_data(small_mission_data).valid
        small_mission_data["background"] = {"path": "../images/farm.png", "description": "farm"}
        assert check_mission_data(small_mission_data).valid

    @pytest.mark.parametrize("path", ["/abs/farm.png", "farm.txt", "farm", ""])
    def test_bad_paths(self, small_mission_data: dict[str, Any], path: str) -> None:
        small_mission_data["background"] = {"path": path}
        (issue,) = check_mission_data(small_mission_data).errors
        assert issue.location[0] == "background"

    def test_served_relative_to_mission(self, client: TestClient, with_image: Path) -> None:
        out = client.get(
            "/api/missions/background", params={"image": "../images/farm.png", "mission_path": MISSION_PATH}
        )
        assert out.status_code == 200 and out.content.startswith(b"\x89PNG")
        unsaved = client.get("/api/missions/background", params={"image": "images/farm.png"})
        assert unsaved.status_code == 200

    @pytest.mark.parametrize(
        ("image", "status"),
        [("../images/notes.txt", 400), ("../../outside.png", 400), ("../images/missing.png", 404)],
    )
    def test_refused(self, client: TestClient, with_image: Path, image: str, status: int) -> None:
        out = client.get("/api/missions/background", params={"image": image, "mission_path": MISSION_PATH})
        assert out.status_code == status

    def test_section_files_have_background(self, section_files: list[Path]) -> None:
        store = MissionStore(section_files[0].parents[2])
        for file in section_files:
            background = json.loads(file.read_text())["background"]
            assert store.resolve_image(background["path"], store.relative(file)).is_file()
