"""Tests of the right-shift after a failure and of the checks on the new plan."""

from __future__ import annotations

import copy
from typing import Any

import pytest
from adapt_data import ROOMY_PLAN, SMALL_MISSION, SMALL_PLAN

from arch_plan_adaptation.core.plan_check import (
    broken_constraints,
    broken_dependencies,
    missed_deadline,
    missing_items,
    shared_paths,
)
from arch_plan_adaptation.core.plan_shift import ShiftedPlan, shift_plan
from arch_plan_adaptation.core.plan_split import split_plan
from arch_plan_adaptation.core.plan_text import PlanAction, parse_plan
from arch_plan_adaptation.core.task_paths import TaskPaths


def shifted(plan: str, time: int, task: str, mission: dict[str, Any] | None = None) -> ShiftedPlan:
    """``plan`` right-shifted after ``task`` fails at ``time``."""
    actions = parse_plan(plan)
    return shift_plan(mission or copy.deepcopy(SMALL_MISSION), actions, split_plan(actions, time, task))


def times(shift: ShiftedPlan, agent_id: str) -> list[tuple[str | None, int, int]]:
    """(task run, start, end) of an agent's upcoming actions (None for a move)."""
    return [(a.task, a.start, a.end) for a in shift.upcoming if a.agent_id == agent_id]


def moved(plan: str, task: str, start: int) -> list[PlanAction]:
    """The task runs of ``plan``, with the run ``task`` starting at ``start``."""
    runs = [a for a in parse_plan(plan) if a.is_task]
    return sorted((a.delayed(start - a.start) if a.task == task else a for a in runs), key=lambda a: a.start)


class TestRightShift:
    def test_failed_task_starts_again_at_the_failure(self) -> None:
        shift = shifted(SMALL_PLAN, 2400, "harvest_r2")
        assert times(shift, "human1")[0] == ("harvest_r2", 2400, 3900)
        assert shift.delays["human1"] == 2400 - 1760

    def test_nobody_waits_with_enough_slack(self) -> None:
        """The final delivery is late enough: only human1 is delayed."""
        shift = shifted(ROOMY_PLAN, 2400, "harvest_r2")
        assert shift.agents_with_new_plan == ["human1"]
        old = [a for a in parse_plan(ROOMY_PLAN) if a.agent_id != "human1"]
        assert sorted((a for a in shift.actions if a.agent_id != "human1"), key=repr) == sorted(old, key=repr)

    def test_dependent_task_waits(self) -> None:
        """The final delivery waits for the delivery of row 2."""
        shift = shifted(SMALL_PLAN, 2400, "harvest_r2")
        assert times(shift, "human1")[-1] == ("deliver_cp_r2", 3900, 4040)
        assert times(shift, "tractor1") == [("final_delivery", 4040, 4340)]
        assert shift.agents_with_new_plan == ["human1", "tractor1"]
        assert shift.delays["tractor1"] == 4040 - 3400

    def test_task_waits_for_its_items(self) -> None:
        """The drone waits for the boxes of row 1 at hp, and its later runs and moves follow."""
        shift = shifted(SMALL_PLAN, 1000, "harvest_r1")
        assert times(shift, "human1")[:2] == [("harvest_r1", 1000, 2500), ("deliver_hp_r1", 2500, 2640)]
        assert times(shift, "drone1") == [
            ("drone_run#1", 2640, 2700),
            (None, 2700, 2740),
            ("drone_run#2", 2740, 2800),
            (None, 2800, 2840),
            ("drone_run#3", 2840, 2900),
        ]

    def test_moves_of_the_agent_are_delayed_too(self) -> None:
        """drone_run#2 fails after 10 s: its way back to hp and drone_run#3 start 10 s later."""
        drone = times(shifted(SMALL_PLAN, 1810, "drone_run"), "drone1")
        assert drone == [("drone_run#2", 1810, 1870), (None, 1870, 1910), ("drone_run#3", 1910, 1970)]

    def test_started_actions_do_not_move(self) -> None:
        shift = shifted(SMALL_PLAN, 2400, "harvest_r2")
        assert all(a.start <= 2400 for a in shift.started)
        assert "harvest_r2" not in [a.task for a in shift.started]

    def test_shifted_plans_are_valid(self) -> None:
        """Dependencies and items always hold after a right-shift; here the deadline too."""
        for plan, time, task in ((SMALL_PLAN, 2400, "harvest_r2"), (SMALL_PLAN, 1000, "harvest_r1"), (SMALL_PLAN, 1810, "drone_run")):
            shift = shifted(plan, time, task)
            assert broken_constraints(SMALL_MISSION, parse_plan(plan), shift.actions) == []


class TestChecks:
    def test_valid_plans(self, small_mission: dict[str, Any]) -> None:
        for plan in (SMALL_PLAN, ROOMY_PLAN):
            assert broken_constraints(small_mission, parse_plan(plan), parse_plan(plan)) == []

    def test_dependency_through_virtual_tasks(self, small_mission: dict[str, Any]) -> None:
        """final_delivery depends on deliver_cp_r2 through r2_delivered and all_rows_delivered."""
        runs = moved(SMALL_PLAN, "deliver_cp_r2", 3500)
        assert broken_dependencies(small_mission, runs) == [
            "final_delivery starts at minute 56.7, before deliver_cp_r2 ends at minute 60.7"
        ]

    def test_task_not_done_does_not_count(self, small_mission: dict[str, Any]) -> None:
        """deliver_hp_r2, the other option of the XOR, is not in the plan."""
        assert broken_dependencies(small_mission, moved(SMALL_PLAN, "final_delivery", 3400)) == []

    def test_items_must_be_there_when_a_task_starts(self, small_mission: dict[str, Any]) -> None:
        early_drone = moved(SMALL_PLAN, "drone_run#1", 1650)
        assert missing_items(small_mission, early_drone) == [
            "drone_run#1 starts at minute 27.5 without enough 'box' at hp"
        ]

    def test_initial_stock_counts(self, small_mission: dict[str, Any]) -> None:
        next(loc for loc in small_mission["locations"] if loc["id"] == "hp")["initial_stock"] = {"box": 1}
        assert missing_items(small_mission, moved(SMALL_PLAN, "drone_run#1", 1650)) == []

    def test_shared_path(self, small_mission: dict[str, Any]) -> None:
        second = {**copy.deepcopy(small_mission["agents"][0]), "id": "human2"}
        small_mission["agents"].append(second)
        runs = [
            PlanAction("dotask", "human1", "r1_start", "r1_end", 0, 100, "harvest_r1"),
            PlanAction("dotask", "human2", "r1_end", "cp", 90, 200, "deliver_cp_r1"),
        ]
        assert shared_paths(small_mission, runs) == [
            "harvest_r1 and deliver_cp_r1 use path r1 at the same time, from minute 1.5"
        ]
        assert shared_paths(small_mission, [runs[0], runs[1].delayed(10)]) == []
        small_mission["constraints"]["no_shared_paths"] = False
        assert shared_paths(small_mission, runs) == []

    @pytest.mark.parametrize(
        ("formulation", "before_end", "is_valid"),
        [("hard", 3700, False), ("soft", 3700, False), ("soft", 6100, True), ("hard", 6100, False)],
    )
    def test_deadline(self, small_mission: dict[str, Any], formulation: str, before_end: int, is_valid: bool) -> None:
        """max_duration is 100 min (6000 s): only a soft deadline that was already missed may be missed by more."""
        small_mission["constraints"].update(max_duration=100, deadline_formulation=formulation)
        before = moved(SMALL_PLAN, "final_delivery", before_end - 300)
        after = moved(SMALL_PLAN, "final_delivery", 6000)
        assert (missed_deadline(small_mission, before, after) == []) is is_valid


class TestTaskPaths:
    def test_fastest_route(self, small_mission: dict[str, Any]) -> None:
        paths = TaskPaths(small_mission)
        run = PlanAction("dotask", "human1", "r2_start", "cp", 0, 1, "deliver_cp_r2")
        assert paths.used_by(run) == {"s12", "cp_r1"}

    def test_paths_of_every_fastest_route_count(self, small_mission: dict[str, Any]) -> None:
        """Both ways around the rectangle of the two rows take the same time."""
        run = PlanAction("dotask", "human1", "r1_start", "r2_end", 0, 1, "any")
        assert TaskPaths(small_mission).used_by(run) == {"r1", "e12", "s12", "r2"}

    def test_no_route(self, small_mission: dict[str, Any]) -> None:
        run = PlanAction("dotask", "tractor1", "r2_start", "cp", 0, 1, "final_delivery")
        with pytest.raises(ValueError, match="cannot go"):
            TaskPaths(small_mission).used_by(run)


class TestSameRulesAsThePlanner:
    """The rules are written twice, in the planner and here: they must agree (skipped without ``arch_plan``)."""

    def test_plan_of_the_planner_is_valid(self, small_mission: dict[str, Any]) -> None:
        pytest.importorskip("arch_plan")
        from arch_plan.services.runs import PlanOptions, plan_mission

        solution = plan_mission(small_mission, PlanOptions(time_limit=30))
        assert solution is not None
        plan = parse_plan(solution.to_plan_text())
        assert broken_constraints(small_mission, plan, plan) == []

    def test_same_paths(self, small_mission: dict[str, Any]) -> None:
        """With equally fast routes there may be more paths here, never fewer."""
        pytest.importorskip("arch_plan")
        from arch_plan.core.deterministic.problem import PlanningProblem
        from arch_plan.core.mission_loader import parse_mission

        problem, paths = PlanningProblem(parse_mission(small_mission)), TaskPaths(small_mission)
        visits = [v for agent_visits in problem.visits.values() for v in agent_visits if v.run_id is not None]
        assert visits
        for visit in visits:
            run = PlanAction("dotask", visit.agent_id, visit.entry, visit.exit, 0, 1, visit.run_id)
            assert paths.used_by(run) >= problem.path_ids(visit)
