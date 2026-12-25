"""Tests of the mission state at the start (``available_at``, ``initial_stock``)."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from arch_plan.core.deterministic.problem import PlanningProblem
from arch_plan.core.deterministic.solution import PlanSolution
from arch_plan.core.deterministic.solver import solve_deterministic
from arch_plan.core.mission_loader import parse_mission

UNITS_PER_MINUTE: int = 60
"""Default plan time units per minute."""


def agent_named(data: dict[str, Any], agent_id: str) -> dict[str, Any]:
    """The agent ``agent_id`` of a mission JSON."""
    return next(a for a in data["agents"] if a["id"] == agent_id)


def location_named(data: dict[str, Any], location_id: str) -> dict[str, Any]:
    """The location ``location_id`` of a mission JSON."""
    return next(loc for loc in data["locations"] if loc["id"] == location_id)


def solved(data: dict[str, Any]) -> PlanSolution:
    """Optimal plan of a mission JSON."""
    solution = solve_deterministic(parse_mission(data), time_limit=30)
    assert solution is not None
    return solution


def only_final_delivery(data: dict[str, Any], boxes_at_cp: int) -> dict[str, Any]:
    """The small mission reduced to its final delivery, with ``boxes_at_cp`` boxes at the collection point."""
    reduced = copy.deepcopy(data)
    reduced["tasks"] = [t for t in reduced["tasks"] if t["id"] == "final_delivery"]
    reduced["task_graph"] = {}
    if boxes_at_cp:
        location_named(reduced, "cp")["initial_stock"] = {"box": boxes_at_cp}
    return reduced


# ----------------------------------------------------------------------
# available_at
# ----------------------------------------------------------------------


class TestAvailableAt:
    def test_defaults_to_zero(self, small_mission_data: dict[str, Any]) -> None:
        mission = parse_mission(small_mission_data)
        assert all(agent.available_at == 0 for agent in mission.agents.values())

    def test_negative_is_refused(self, small_mission_data: dict[str, Any]) -> None:
        agent_named(small_mission_data, "human1")["available_at"] = -1
        with pytest.raises(ValueError, match="available_at"):
            parse_mission(small_mission_data)

    def test_agent_starts_no_earlier(self, small_mission_data: dict[str, Any]) -> None:
        agent_named(small_mission_data, "human1")["available_at"] = 30
        solution = solved(small_mission_data)
        human_actions = [a for a in solution.actions if a.agent_id == "human1"]
        assert human_actions
        assert min(a.start for a in human_actions) >= 30 * UNITS_PER_MINUTE

    def test_soft_deadline_horizon_includes_it(self, small_mission_data: dict[str, Any]) -> None:
        small_mission_data["constraints"]["deadline_formulation"] = "soft"
        small_mission_data["functions"]["objective_deterministic_planning"] += " + 100*lateness"
        agent_named(small_mission_data, "human1")["available_at"] = 600
        problem = PlanningProblem(parse_mission(small_mission_data))
        assert problem.horizon >= 600 * UNITS_PER_MINUTE + problem.sequential_bound()


# ----------------------------------------------------------------------
# initial_stock
# ----------------------------------------------------------------------


class TestInitialStock:
    def test_defaults_to_empty(self, small_mission_data: dict[str, Any]) -> None:
        mission = parse_mission(small_mission_data)
        assert all(not loc.initial_stock for loc in mission.spec.locations)

    def test_undeclared_item_is_refused(self, small_mission_data: dict[str, Any]) -> None:
        location_named(small_mission_data, "cp")["initial_stock"] = {"grape": 2}
        with pytest.raises(ValueError, match="undeclared item types"):
            parse_mission(small_mission_data)

    def test_counts_as_available_items(self, small_mission_data: dict[str, Any]) -> None:
        with pytest.raises(ValueError, match="only has 0"):
            parse_mission(only_final_delivery(small_mission_data, boxes_at_cp=0))
        assert parse_mission(only_final_delivery(small_mission_data, boxes_at_cp=6))

    def test_stock_lets_a_task_start_without_producers(self, small_mission_data: dict[str, Any]) -> None:
        solution = solved(only_final_delivery(small_mission_data, boxes_at_cp=6))
        final = next(a for a in solution.actions if a.task == "final_delivery")
        assert final.start == 0

    def test_stock_adds_to_production(self, small_mission_data: dict[str, Any]) -> None:
        """With 3 boxes already at the collection point, one row is enough for the final delivery."""
        data = copy.deepcopy(small_mission_data)
        location_named(data, "cp")["initial_stock"] = {"box": 3}
        data["tasks"] = [t for t in data["tasks"] if not t["id"].endswith("r2")]
        data["task_graph"] = {
            "deliver_cp_r1": {"depends_on": ["harvest_r1"]},
            "deliver_hp_r1": {"depends_on": ["harvest_r1"]},
            "r1_delivered": {"depends_on": ["deliver_cp_r1", "deliver_hp_r1"], "dependency_type": "XOR"},
            "final_delivery": {"depends_on": ["r1_delivered"]},
        }
        solution = solved(data)
        assert "final_delivery" in solution.task_agent
