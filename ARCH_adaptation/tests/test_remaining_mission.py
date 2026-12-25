"""Tests of the mission of the tasks left to do after a task failure."""

from __future__ import annotations

from typing import Any

import pytest
from adapt_data import FAILURE_MINUTE, SMALL_PLAN

from arch_plan_adaptation.core.plan_split import PlanSplit, split_plan
from arch_plan_adaptation.core.plan_text import minutes_to_units, parse_plan
from arch_plan_adaptation.core.remaining_mission import remaining_mission, with_retries_left


def by_id(items: list[dict[str, Any]], item_id: str) -> dict[str, Any]:
    """The entry with id ``item_id``."""
    return next(item for item in items if item["id"] == item_id)


def task_ids(mission: dict[str, Any]) -> list[str]:
    """Ids of the tasks of a mission."""
    return [task["id"] for task in mission["tasks"]]


@pytest.fixture
def split() -> PlanSplit:
    """The small plan split when harvest_r2 fails at minute 40."""
    return split_plan(parse_plan(SMALL_PLAN), minutes_to_units(FAILURE_MINUTE), "harvest_r2")


@pytest.fixture
def remaining(small_mission: dict[str, Any], split: PlanSplit) -> dict[str, Any]:
    """The mission left after harvest_r2 fails."""
    return remaining_mission(small_mission, split)


class TestTasks:
    def test_executed_tasks_are_removed_and_the_failed_task_stays(self, remaining: dict[str, Any]) -> None:
        assert task_ids(remaining) == ["harvest_r2", "deliver_cp_r2", "deliver_hp_r2", "drone_run", "final_delivery"]

    def test_other_task_of_an_executed_xor_is_removed(self, remaining: dict[str, Any]) -> None:
        """deliver_hp_r1 was done, so deliver_cp_r1 (the other way to deliver row 1) must not be."""
        assert "deliver_cp_r1" not in task_ids(remaining)

    def test_repeatable_task_keeps_its_runs_left(self, remaining: dict[str, Any]) -> None:
        assert by_id(remaining["tasks"], "drone_run")["max_repetitions"] == 6 - 3

    def test_input_is_not_changed(self, small_mission: dict[str, Any], split: PlanSplit) -> None:
        before = repr(small_mission)
        remaining_mission(small_mission, split)
        assert repr(small_mission) == before


class TestTaskGraph:
    def test_met_dependencies_are_dropped(self, remaining: dict[str, Any]) -> None:
        assert remaining["task_graph"] == {
            "deliver_cp_r2": {"depends_on": ["harvest_r2"]},
            "deliver_hp_r2": {"depends_on": ["harvest_r2"]},
            "r2_delivered": {"depends_on": ["deliver_cp_r2", "deliver_hp_r2"], "dependency_type": "XOR"},
            "all_rows_delivered": {"depends_on": ["r2_delivered"], "dependency_type": "AND"},
            "final_delivery": {"depends_on": ["all_rows_delivered"]},
        }

    def test_task_after_an_executed_predecessor_starts_where_it_ended(self, small_mission: dict[str, Any]) -> None:
        """harvest_r1 is done when deliver_hp_r1 fails: the delivery starts at the end of row 1."""
        split = split_plan(parse_plan(SMALL_PLAN), 1600, "deliver_hp_r1")
        delivery = by_id(remaining_mission(small_mission, split)["tasks"], "deliver_hp_r1")
        assert delivery["start_location"] == "r1_end"
        assert delivery["starts_at_predecessor_end"] is False


class TestAgentsAndItems:
    def test_agents_start_where_and_when_they_are_free(self, remaining: dict[str, Any]) -> None:
        agents = {a["id"]: (a["initial_location"], a["available_at"]) for a in remaining["agents"]}
        assert agents == {"human1": ("r2_end", 40.0), "drone1": ("cp", 40.0), "tractor1": ("cp", 40.0)}

    def test_items_of_executed_tasks_are_in_stock(self, remaining: dict[str, Any]) -> None:
        """Row 1's 3 boxes went to hp, and the drone took all 3 to cp."""
        stock = {loc["id"]: loc["initial_stock"] for loc in remaining["locations"] if "initial_stock" in loc}
        assert stock == {"cp": {"box": 3}}


class TestRetriesLeft:
    def test_shared_task_type_gets_its_own_copy(self, small_mission: dict[str, Any]) -> None:
        """Both rows are harvests: only harvest_r2 gets fewer retries."""
        mission = with_retries_left(small_mission, {"harvest_r2": 2})
        assert by_id(mission["tasks"], "harvest_r2")["task_type"] == "harvest_harvest_r2"
        assert by_id(mission["tasks"], "harvest_r1")["task_type"] == "harvest"
        human = by_id(mission["agents"], "human1")
        assert by_id(human["tasks"], "harvest")["number_of_retries"] == 3
        assert by_id(human["tasks"], "harvest_harvest_r2")["number_of_retries"] == 1

    def test_task_type_of_one_task_is_lowered_in_place(self, remaining: dict[str, Any]) -> None:
        """harvest_r2 is the only harvest left: its type is lowered, no copy is made."""
        mission = with_retries_left(with_retries_left(remaining, {"harvest_r2": 1}), {"harvest_r2": 1})
        assert by_id(mission["tasks"], "harvest_r2")["task_type"] == "harvest"
        assert by_id(by_id(mission["agents"], "human1")["tasks"], "harvest")["number_of_retries"] == 1
        assert len(mission["task_types"]) == len(remaining["task_types"])

    def test_never_below_zero(self, remaining: dict[str, Any]) -> None:
        mission = with_retries_left(remaining, {"harvest_r2": 9})
        assert by_id(by_id(mission["agents"], "human1")["tasks"], "harvest")["number_of_retries"] == 0


class TestWithThePlanner:
    """The remaining mission is an ordinary mission for the planner (skipped without ``arch_plan``)."""

    def test_remaining_mission_with_fewer_retries_can_be_solved(self, remaining: dict[str, Any]) -> None:
        pytest.importorskip("arch_plan")
        from arch_plan.services.runs import PlanOptions, plan_mission

        solution = plan_mission(with_retries_left(remaining, {"harvest_r2": 1}), PlanOptions(time_limit=30))
        assert solution is not None
        assert "final_delivery" in solution.task_agent
        assert min(a.start for a in solution.actions) >= minutes_to_units(FAILURE_MINUTE)
