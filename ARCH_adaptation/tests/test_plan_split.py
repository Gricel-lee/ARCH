"""Tests of plans: reading and writing them, splitting them at a failure and joining them again."""

from __future__ import annotations

import pytest
from adapt_data import FAILURE_MINUTE, SMALL_PLAN

from arch_plan_adaptation.core.plan_split import (
    AgentState,
    PlanSplit,
    TaskNotRunningError,
    join_plans,
    split_plan,
)
from arch_plan_adaptation.core.plan_text import (
    PlanAction,
    minutes_to_units,
    parse_plan,
    plan_text,
    retry_name,
    task_of,
)

FAILURE_TIME: int = minutes_to_units(FAILURE_MINUTE)


@pytest.fixture
def split() -> PlanSplit:
    """The small plan split when harvest_r2 fails at minute 40."""
    return split_plan(parse_plan(SMALL_PLAN), FAILURE_TIME, "harvest_r2")


class TestPlanText:
    def test_round_trip(self) -> None:
        assert plan_text(parse_plan(SMALL_PLAN)) == SMALL_PLAN

    def test_task_run_names(self) -> None:
        assert task_of("drone_run#3#retry1") == "drone_run"
        assert task_of("harvest_r1") == "harvest_r1"
        assert retry_name("harvest_r1", 2) == "harvest_r1#retry2"

    def test_wrong_line_is_refused(self) -> None:
        with pytest.raises(ValueError, match="Not a plan action"):
            parse_plan("fly(drone1) [0, 1]")


class TestSplit:
    def test_failed_attempt(self, split: PlanSplit) -> None:
        assert split.failed.task == "harvest_r2"
        assert split.failed_task == "harvest_r2"

    def test_executed_part_ends_with_the_cut_attempt(self, split: PlanSplit) -> None:
        cut = [a for a in split.executed if a.task == "harvest_r2"]
        assert [(a.start, a.end) for a in cut] == [(1760, FAILURE_TIME)]
        assert all(a.start <= FAILURE_TIME for a in split.executed)

    def test_executed_tasks_leave_out_the_failed_attempt(self, split: PlanSplit) -> None:
        names = [a.task for a in split.executed_tasks()]
        assert names == ["harvest_r1", "deliver_hp_r1", "drone_run#1", "drone_run#2", "drone_run#3"]

    def test_remaining_starts_with_the_failed_task(self, split: PlanSplit) -> None:
        assert [a.task for a in split.remaining] == ["harvest_r2", "deliver_cp_r2", "final_delivery"]

    def test_agent_states(self, split: PlanSplit) -> None:
        assert split.agents == {
            "human1": AgentState("r2_end", FAILURE_TIME),
            "drone1": AgentState("cp", FAILURE_TIME),
            "tractor1": AgentState(None, FAILURE_TIME),
        }

    def test_busy_agent_is_free_when_its_action_ends(self) -> None:
        split = split_plan(parse_plan(SMALL_PLAN), 1580, "deliver_hp_r1")
        assert split.agents["drone1"] == AgentState(None, 1580)
        split = split_plan(parse_plan(SMALL_PLAN), 1810, "drone_run")
        assert split.agents["human1"] == AgentState("r2_start", 3260)
        assert split.failed.task == "drone_run#2"

    def test_task_not_running_is_refused(self) -> None:
        with pytest.raises(TaskNotRunningError, match="harvest_r2"):
            split_plan(parse_plan(SMALL_PLAN), 600, "harvest_r2")


class TestJoin:
    def test_executed_part_then_new_plan_with_the_retry(self, split: PlanSplit) -> None:
        new_plan = [
            PlanAction("dotask", "human1", "r2_end", "r2_start", 2400, 3900, "harvest_r2"),
            PlanAction("dotask", "human1", "r2_start", "cp", 3900, 4040, "deliver_cp_r2"),
        ]
        whole = join_plans(parse_plan(SMALL_PLAN), split, new_plan, retry=1)
        assert whole[: len(split.executed)] == split.executed
        assert [a.task for a in whole[len(split.executed) :]] == ["harvest_r2#retry1", "deliver_cp_r2"]

    def test_history_of_earlier_failures_is_kept(self, split: PlanSplit) -> None:
        earlier = PlanAction("dotask", "human1", "cp", "cp", 0, 10, "old_task#retry1")
        whole = join_plans([earlier, *parse_plan(SMALL_PLAN)], split, [], retry=2)
        assert whole[0] == earlier
