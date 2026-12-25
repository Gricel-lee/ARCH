"""Tests of the deterministic planner: problem data, CP model, solver and plan output.

Solved plans are checked against the constraints independently of the model: item
stock, task order, start locations, XOR choices, agent overlap, probabilities, etc.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from arch_plan.core.deterministic.cp_model import DeterministicCPModel
from arch_plan.core.deterministic.problem import START, PlanningProblem
from arch_plan.core.deterministic.solution import PlanAction, PlanSolution, plan_output_path
from arch_plan.core.deterministic.solver import solve_deterministic, solve_mission_file, solver_time_limit
from arch_plan.core.mission_loader import Mission, parse_mission

SECTION3 = Path(__file__).resolve().parent / "data" / "section3_rows3_drones2_humans2"


def task_id_of(run_label: str) -> str:
    """Task id of a plan run label (``task#k`` for repeatable tasks)."""
    return run_label.split("#")[0]


def task_actions(solution: PlanSolution) -> list[PlanAction]:
    """The dotask actions of a plan."""
    return [a for a in solution.actions if a.kind == "dotask"]


def action_of(solution: PlanSolution, task_id: str) -> PlanAction | None:
    """The dotask action of a (non repeatable) task, or None if it is not done."""
    return next((a for a in task_actions(solution) if a.task == task_id), None)


@pytest.fixture
def small_mission(small_mission_data: dict[str, Any]) -> Mission:
    """The small two-row mission of conftest."""
    return parse_mission(small_mission_data)


@pytest.fixture
def small_solution(small_mission: Mission) -> PlanSolution:
    """Solved small mission."""
    solution = solve_deterministic(small_mission, time_limit=30)
    assert solution is not None
    return solution


# ---------------------------------------------------------------------------
# Problem data
# ---------------------------------------------------------------------------


class TestPlanningProblem:
    """Integer data extracted from the mission."""

    def test_task_runs(self, small_mission: Mission) -> None:
        """Repeatable tasks get max_repetitions runs; the others one run named as the task."""
        problem = PlanningProblem(small_mission)
        assert [r.id for r in problem.runs_of("drone_run")] == [f"drone_run#{k}" for k in range(1, 7)]
        assert [r.id for r in problem.runs_of("harvest_r1")] == ["harvest_r1"]

    def test_legs(self, small_mission: Mission) -> None:
        """Interchangeable tasks go both ways; deliveries start at any end of their harvest."""
        problem = PlanningProblem(small_mission)
        assert problem.legs(small_mission.tasks["harvest_r1"]) == [("r1_start", "r1_end"), ("r1_end", "r1_start")]
        assert problem.legs(small_mission.tasks["deliver_hp_r1"]) == [("r1_end", "hp"), ("r1_start", "hp")]
        assert problem.legs(small_mission.tasks["drone_run"]) == [("hp", "cp")]

    def test_visits_follow_capabilities(self, small_mission: Mission) -> None:
        """Agents only get visits for the tasks they can do."""
        problem = PlanningProblem(small_mission)
        assert {v.run_id for v in problem.visits["tractor1"] if v.kind != START} == {"final_delivery"}
        assert all(problem.task(v.run_id).task_type == "drone_pick_n_deliver"
                   for v in problem.visits["drone1"] if v.kind != START)

    def test_min_assignment_probability_filters(self, small_mission_data: dict[str, Any]) -> None:
        """Agents below min_assignment_probability get no visits for that task type."""
        small_mission_data["constraints"]["min_assignment_probability"] = 0.96
        problem = PlanningProblem(parse_mission(small_mission_data))
        assert [v.kind for v in problem.visits["drone1"]] == [START]

    def test_capacity_filters(self, small_mission_data: dict[str, Any]) -> None:
        """An agent cannot take a task consuming more than its capacity."""
        small_mission_data["tasks"][6]["consumes"] = {"box": 2}
        small_mission_data["agents"].append(dict(small_mission_data["agents"][1], id="drone2", capacity={"box": 3}))
        problem = PlanningProblem(parse_mission(small_mission_data))
        assert [v.kind for v in problem.visits["drone1"]] == [START]
        assert len(problem.visits["drone2"]) > 1

    def test_integer_data(self, small_mission: Mission) -> None:
        """Times are integer seconds; horizon is max_duration."""
        problem = PlanningProblem(small_mission)
        harvest = next(v for v in problem.visits["human1"] if v.run_id == "harvest_r1")
        assert problem.task_time(harvest) == 0.25 * 100 * 60
        assert problem.horizon == 480 * 60
        assert problem.travel_time("drone1", "hp", "hp") == 0


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------


class TestModel:
    """Structure of the CP model."""

    def test_constraint_families(self, small_mission: Mission) -> None:
        """Every family is built; no_shared_paths can be switched off."""
        model = DeterministicCPModel(PlanningProblem(small_mission))
        families = model.constraint_families()
        assert {"assignment", "repetitions", "route_flow", "visit_order", "task_durations", "travel_times",
                "predecessor_start", "dependencies", "item_stock", "mission_end", "deadline", "no_shared_paths"} == set(families)
        assert all(constraints for name, constraints in families.items() if name != "no_shared_paths")
        assert families["no_shared_paths"] == []  # one human: no two agents share a path
        off = DeterministicCPModel(PlanningProblem(small_mission), no_shared_paths=False)
        assert "no_shared_paths" not in off.constraint_families()

    def test_objective_scale(self, small_mission: Mission) -> None:
        """One human tracks fatigue and steps: the objective is scaled by time_resolution only."""
        model = DeterministicCPModel(PlanningProblem(small_mission))
        assert model.objective_multiplier() == 1
        assert model.objective_scale() == 60

    def test_no_shared_paths_between_humans(self, small_mission_data: dict[str, Any]) -> None:
        """With two humans, task visits on common paths cannot overlap; the plan respects it."""
        small_mission_data["agents"].append(dict(small_mission_data["agents"][0], id="human2"))
        mission = parse_mission(small_mission_data)
        model = DeterministicCPModel(PlanningProblem(mission))
        assert model.no_shared_path_use()
        solution = solve_deterministic(mission, time_limit=30)
        assert solution is not None
        problem = model.problem
        tasks = task_actions(solution)
        for i, x in enumerate(tasks):
            for y in tasks[i + 1 :]:
                if x.agent_id == y.agent_id:
                    continue
                x_paths = set(problem.route(x.agent_id, x.start_location, x.end_location).path_ids)
                y_paths = set(problem.route(y.agent_id, y.start_location, y.end_location).path_ids)
                if x_paths & y_paths:
                    assert x.end <= y.start or y.end <= x.start


# ---------------------------------------------------------------------------
# Solved plans checked against the constraints
# ---------------------------------------------------------------------------


class TestSolvedPlan:
    """A solved plan satisfies every constraint of the planning problem."""

    def test_hard_tasks_done(self, small_solution: PlanSolution, small_mission: Mission) -> None:
        """Every hard task is in the plan."""
        for task_id in small_mission.required_tasks:
            assert action_of(small_solution, task_id) is not None

    def test_xor_one_delivery_per_row(self, small_solution: PlanSolution) -> None:
        """Each row is delivered exactly once (to the collection point XOR the handover point)."""
        for row in ("r1", "r2"):
            done = [action_of(small_solution, f"deliver_{p}_{row}") is not None for p in ("cp", "hp")]
            assert sum(done) == 1

    def test_dependencies_and_start_location(self, small_solution: PlanSolution) -> None:
        """A delivery starts after its harvest, at the row end where the harvest finished."""
        for row in ("r1", "r2"):
            harvest = action_of(small_solution, f"harvest_{row}")
            assert harvest is not None
            deliveries = [action_of(small_solution, f"deliver_{p}_{row}") for p in ("cp", "hp")]
            delivery = next(d for d in deliveries if d is not None)
            assert delivery.start >= harvest.end
            assert delivery.start_location == harvest.end_location

    def test_item_stock_never_negative(self, small_solution: PlanSolution, small_mission: Mission) -> None:
        """Replaying consume (at start, entry) and produce (at end, exit) keeps every stock >= 0."""
        events = []
        for action in task_actions(small_solution):
            task = small_mission.tasks[task_id_of(action.task)]
            for item, amount in task.consumes.items():
                events.append((action.start, 1, action.start_location, item, -amount))
            for item, amount in task.produces.items():
                events.append((action.end, 0, action.end_location, item, amount))
        stock: dict[tuple[str, str], int] = {}
        for _, _, location, item, amount in sorted(events):
            stock[location, item] = stock.get((location, item), 0) + amount
            assert stock[location, item] >= 0, (location, item)

    def test_drone_runs_match_boxes(self, small_solution: PlanSolution) -> None:
        """One drone run per box sent to the handover point."""
        to_handover = sum(action_of(small_solution, f"deliver_hp_{row}") is not None for row in ("r1", "r2"))
        runs = [a for a in task_actions(small_solution) if a.task.startswith("drone_run#")]
        assert len(runs) == 3 * to_handover

    def test_agents_never_overlap(self, small_solution: PlanSolution) -> None:
        """Each agent's actions follow each other in time, from its initial location."""
        for agent_id in small_solution.agents:
            actions = [a for a in small_solution.actions if a.agent_id == agent_id]
            for previous, action in zip(actions, actions[1:], strict=False):
                assert action.start >= previous.end
                assert action.start_location == previous.end_location

    def test_min_assignment_probability(self, small_solution: PlanSolution, small_mission: Mission) -> None:
        """Every task run goes to an agent with enough probability of success."""
        minimum = small_mission.constraints.min_assignment_probability
        for run, agent_id in small_solution.task_agent.items():
            assert small_mission.capability(agent_id, task_id_of(run)).probability_of_success >= minimum

    def test_timespan_within_max_duration(self, small_solution: PlanSolution, small_mission: Mission) -> None:
        """The plan ends before max_duration, and timespan is the last task end."""
        last_end = max(a.end for a in task_actions(small_solution)) / 60
        assert small_solution.timespan == pytest.approx(last_end)
        assert small_solution.timespan <= small_mission.constraints.max_duration

    def test_metrics(self, small_solution: PlanSolution) -> None:
        """Fatigue and steps are reported for the human only."""
        human, drone = small_solution.agents["human1"], small_solution.agents["drone1"]
        assert human.fatigue is not None and human.fatigue > 0
        assert human.steps is not None and human.steps > 0
        assert drone.fatigue is None and drone.steps is None

    def test_low_probability_agent_not_used(self, small_mission_data: dict[str, Any]) -> None:
        """Without an eligible drone, every row is delivered to the collection point."""
        small_mission_data["constraints"]["min_assignment_probability"] = 0.96
        solution = solve_deterministic(parse_mission(small_mission_data), time_limit=30)
        assert solution is not None
        assert all(action_of(solution, f"deliver_cp_{row}") for row in ("r1", "r2"))

    def test_infeasible_returns_none(self, small_mission_data: dict[str, Any]) -> None:
        """No plan fits in a too short max_duration."""
        small_mission_data["constraints"]["max_duration"] = 5
        assert solve_deterministic(parse_mission(small_mission_data), time_limit=30) is None

    def test_soft_deadline_allows_lateness(self, small_mission_data: dict[str, Any]) -> None:
        """With a soft deadline a too short max_duration gives a late plan, not no plan."""
        small_mission_data["constraints"]["max_duration"] = 5
        small_mission_data["constraints"]["deadline_formulation"] = "soft"
        functions = small_mission_data["functions"]
        functions["objective_deterministic_planning"] += " + 100*lateness"
        solution = solve_deterministic(parse_mission(small_mission_data), time_limit=30)
        assert solution is not None
        assert solution.timespan > 5
        assert solution.lateness == pytest.approx(solution.timespan - 5)

    def test_hard_deadline_has_no_lateness(self, small_solution: PlanSolution) -> None:
        """A plan under a hard deadline is never late."""
        assert small_solution.lateness == 0


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------


class TestPlanOutput:
    """SequentialPlan text output."""

    LINE = re.compile(r"    (move\(\w+, \w+, \w+\)|dotask\(\w+, [\w#]+, \w+, \w+\)) \[\d{2,}, \d{2,}\]")

    def test_plan_text_format(self, small_solution: PlanSolution) -> None:
        """Header then one indented action per line, sorted by start time."""
        lines = small_solution.to_plan_text().splitlines()
        assert lines[0] == "SequentialPlan:"
        assert all(self.LINE.fullmatch(line) for line in lines[1:]), lines
        starts = [int(re.search(r"\[(\d+),", line).group(1)) for line in lines[1:]]
        assert starts == sorted(starts)

    def test_plan_output_path(self) -> None:
        """Plans go to <json folder>/output_<json name>/plan.txt."""
        path = plan_output_path("data/sections/s3/planning_problem.json")
        assert path == Path("data/sections/s3/output_planning_problem/plan.txt")

    def test_solve_mission_file_saves_next_to_json(
        self, small_mission_data: dict[str, Any], tmp_path: Path
    ) -> None:
        """solve_mission_file writes the plan in the output_<name> folder next to the JSON."""
        import json

        mission_file = tmp_path / "small.json"
        mission_file.write_text(json.dumps(small_mission_data), encoding="utf-8")
        solution, saved = solve_mission_file(mission_file, time_limit=30)
        assert solution is not None
        assert saved == tmp_path / "output_small" / "plan.txt"
        assert saved.read_text(encoding="utf-8") == solution.to_plan_text()

    def test_write_plan(self, small_solution: PlanSolution, tmp_path: Path) -> None:
        """write_plan creates the file (and its folder)."""
        target = small_solution.write_plan(tmp_path / "out" / "plan.txt")
        assert target.read_text(encoding="utf-8") == small_solution.to_plan_text()


# ---------------------------------------------------------------------------
# Data files
# ---------------------------------------------------------------------------


def test_section3_is_solved_optimally() -> None:
    """The small vineyard section is solved to optimality within the time limit."""
    from arch_plan.core.mission_loader import load_mission

    solution = solve_deterministic(load_mission(SECTION3 / "planning_problem.json"), time_limit=60)
    assert solution is not None
    assert solution.status == "OPTIMAL"
    assert action_of(solution, "final_delivery") is not None


class TestSolverTimeLimit:
    """``constraints.solver_time_limit_minutes`` and its override at solve time."""

    def test_default_is_one_minute(self, small_mission: Mission) -> None:
        """Without the field, the solver gets 60 seconds."""
        assert solver_time_limit(small_mission) == 60.0

    def test_mission_value_in_seconds(self, small_mission_data: dict[str, Any]) -> None:
        """The mission value is given in minutes and used in seconds."""
        small_mission_data["constraints"]["solver_time_limit_minutes"] = 1.5
        assert solver_time_limit(parse_mission(small_mission_data)) == 90.0

    def test_explicit_limit_overrides_mission(self, small_mission_data: dict[str, Any]) -> None:
        """A time limit passed at solve time wins over the mission value."""
        small_mission_data["constraints"]["solver_time_limit_minutes"] = 1.5
        assert solver_time_limit(parse_mission(small_mission_data), 10.0) == 10.0

    def test_non_positive_limit_is_rejected(self, small_mission_data: dict[str, Any]) -> None:
        """The time limit must be positive."""
        small_mission_data["constraints"]["solver_time_limit_minutes"] = 0
        with pytest.raises(ValueError):
            parse_mission(small_mission_data)
