"""Tests of the CP check of the Pareto solutions with their retries (``core.postprocessing_retries``)."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from arch_plan.core.deterministic.problem import PlanningProblem
from arch_plan.core.deterministic.solution import PlanAction, PlanSolution, plan_output_path
from arch_plan.core.deterministic.solver import solve_deterministic
from arch_plan.core.mission_loader import Mission, load_mission, parse_mission
from arch_plan.core.postprocessing_retries import (
    RETRIES_OK_FILE,
    CheckedParetoSolution,
    PlanAlternativesRetries,
    RetryCheck,
    check_alternatives,
    check_alternatives_file,
    check_solution,
    load_alternatives_retries,
    load_retry_check_params,
    plan_of,
    retry_label,
)
from arch_plan.core.postprocessing_retries.output import plan_text, retry_plan_path
from arch_plan.core.postprocessing_retries.retries import is_retry, retries_of, run_retries, task_actions
from arch_plan.core.uncertainty.solution import (
    ALTERNATIVES_FILE,
    ParetoSolution,
    PlanAlternatives,
    PlanStepOut,
    QoS,
    TaskRetry,
)

SECTION3 = Path(__file__).resolve().parent / "data" / "section3_rows3_drones2_humans2"


# ----------------------------------------------------------------------
# Helpers and fixtures
# ----------------------------------------------------------------------


def pareto_solution(
    actions: Sequence[PlanAction], retries: Mapping[str, int], solution_id: int = 1
) -> ParetoSolution:
    """A Pareto solution with ``retries`` per task run of the plan (0 for the other runs)."""
    entries = [
        TaskRetry(
            maxRetry=retries.get(a.task or "", 0),
            agent=a.agent_id,
            task=a.task or "",
            variable=f"{a.agent_id}_{a.task}",
        )
        for agent_actions in task_actions(actions).values()
        for a in agent_actions
    ]
    qos = QoS(probabilitySucc=0.95, cost=10.0, meetsMinProbability=True)
    return ParetoSolution(paretoSolutionId=solution_id, QoS=qos, tasksRetries=entries)


def alternatives_of(actions: Sequence[PlanAction], solutions: Sequence[ParetoSolution]) -> PlanAlternatives:
    """``plan_alternatives.json`` content for a plan and its solutions."""
    plan = [PlanStepOut.from_action(a) for a in sorted(actions, key=lambda a: (a.start, a.agent_id, a.end))]
    return PlanAlternatives(plan=plan, pareto=list(solutions), minProbability=0.9)


def check(
    mission: Mission, actions: Sequence[PlanAction], retries: Mapping[str, int], **kwargs: Any
) -> RetryCheck:
    """``check_solution`` of one solution with ``retries``."""
    return check_solution(PlanningProblem(mission), actions, pareto_solution(actions, retries), **kwargs)


def task_of(check_result: RetryCheck, task: str) -> PlanStepOut:
    """The step of a task attempt in the plan with retries."""
    return next(s for s in check_result.plan if s.taskId == task)


def runs_of(actions: Sequence[PlanAction]) -> dict[str, PlanAction]:
    """Task runs of a plan by name."""
    return {a.task: a for a in actions if a.kind == "dotask" and a.task}


@pytest.fixture
def small_mission(small_mission_data: dict[str, Any]) -> Mission:
    """The small two-row mission of conftest."""
    return parse_mission(small_mission_data)


@pytest.fixture
def small_solution(small_mission: Mission) -> PlanSolution:
    """Optimal deterministic plan of the small mission."""
    solution = solve_deterministic(small_mission, time_limit=30)
    assert solution is not None
    return solution


@pytest.fixture
def small_actions(small_solution: PlanSolution) -> list[PlanAction]:
    """Actions of the small plan."""
    return list(small_solution.actions)


@pytest.fixture
def harvest_run(small_actions: list[PlanAction]) -> str:
    """A harvest task run of the small plan that a delivery depends on."""
    return next(t for t in runs_of(small_actions) if t.startswith("harvest"))


# ----------------------------------------------------------------------
# Retries
# ----------------------------------------------------------------------


class TestRetries:
    def test_retry_label(self) -> None:
        assert retry_label("harvest_r1") == "harvest_r1"
        assert retry_label("drone_run#2", 3) == "drone_run#2#retry3"
        assert is_retry("harvest_r1#retry1") and not is_retry("drone_run#2") and not is_retry(None)

    def test_plan_of_round_trip(self, small_actions: list[PlanAction]) -> None:
        alternatives = alternatives_of(small_actions, [])
        assert sorted(plan_of(alternatives), key=lambda a: (a.start, a.agent_id)) == sorted(
            small_actions, key=lambda a: (a.start, a.agent_id)
        )

    def test_run_retries_defaults_to_zero(self, small_actions: list[PlanAction], harvest_run: str) -> None:
        retries = run_retries(small_actions, retries_of(pareto_solution(small_actions, {harvest_run: 2})))
        assert retries[harvest_run] == 2
        assert set(retries) == set(runs_of(small_actions))
        assert sum(retries.values()) == 2

    def test_unknown_task_run_is_refused(self, small_actions: list[PlanAction]) -> None:
        with pytest.raises(ValueError, match="not in the plan"):
            run_retries(small_actions, {("human1", "no_such_task"): 1})

    def test_duplicate_entries_are_refused(self, small_actions: list[PlanAction], harvest_run: str) -> None:
        solution = pareto_solution(small_actions, {})
        entry = solution.tasksRetries[0]
        duplicated = solution.model_copy(update={"tasksRetries": [entry, entry]})
        with pytest.raises(ValueError, match="twice"):
            retries_of(duplicated)


# ----------------------------------------------------------------------
# CP check
# ----------------------------------------------------------------------


class TestCheckSolution:
    def test_zero_retries_keep_the_plan(self, small_mission: Mission, small_solution: PlanSolution) -> None:
        result = check(small_mission, small_solution.actions, {})
        assert result.status == "OPTIMAL"
        assert result.timespan == pytest.approx(small_solution.timespan)
        assert result.totalRetries == 0 and result.violations == []
        assert result.meets_all_constraints
        assert {(s.taskId, s.start, s.end) for s in result.plan if s.name == "dotask"} == {
            (a.task, a.start, a.end) for a in small_solution.actions if a.kind == "dotask"
        }

    def test_retries_take_the_task_time(
        self, small_mission: Mission, small_actions: list[PlanAction], harvest_run: str
    ) -> None:
        result = check(small_mission, small_actions, {harvest_run: 2})
        original = runs_of(small_actions)[harvest_run]
        attempt = original.end - original.start
        first, second, third = (task_of(result, retry_label(harvest_run, k)) for k in range(3))
        assert first.end - first.start == second.end - second.start == third.end - third.start == attempt
        assert second.start == first.end and third.start == second.end
        assert second.initialLocation == second.endLocation == first.endLocation  # retried in place
        assert result.totalRetries == 2
        assert sum(m.attempts for m in result.agents.values()) == len(runs_of(small_actions)) + 2

    def test_retries_delay_dependent_tasks(
        self, small_mission: Mission, small_actions: list[PlanAction], harvest_run: str
    ) -> None:
        without = check(small_mission, small_actions, {})
        with_retries = check(small_mission, small_actions, {harvest_run: 3})
        assert with_retries.timespan > without.timespan
        harvest_end = task_of(with_retries, retry_label(harvest_run, 3)).end
        deliveries = [
            s
            for s in with_retries.plan
            if s.taskId and s.taskId.startswith("deliver") and s.taskId.endswith(harvest_run[-2:])
        ]
        assert deliveries and all(s.start >= harvest_end for s in deliveries)
        assert with_retries.meets_all_constraints

    def test_retries_add_fatigue(
        self, small_mission: Mission, small_actions: list[PlanAction], harvest_run: str
    ) -> None:
        without = check(small_mission, small_actions, {})
        with_retries = check(small_mission, small_actions, {harvest_run: 2})
        agent = runs_of(small_actions)[harvest_run].agent_id
        assert with_retries.agents[agent].fatigue > without.agents[agent].fatigue
        assert with_retries.agents[agent].steps == without.agents[agent].steps  # retries are done in place
        assert with_retries.agents[agent].end > without.agents[agent].end

    def test_tasks_never_start_earlier_than_planned(
        self, small_mission: Mission, small_actions: list[PlanAction], harvest_run: str
    ) -> None:
        result = check(small_mission, small_actions, {harvest_run: 1})
        for task, action in runs_of(small_actions).items():
            assert task_of(result, task).start >= action.start

    def test_item_stock_holds_with_retries(
        self, small_mission: Mission, small_actions: list[PlanAction], harvest_run: str
    ) -> None:
        result = check(small_mission, small_actions, {harvest_run: 2})
        final = task_of(result, "final_delivery")
        into_cp = [
            s
            for s in result.plan
            if s.name == "dotask" and s.endLocation == "cp" and s.taskId != final.taskId
        ]
        assert into_cp and all(s.end <= final.start for s in into_cp)
        assert not [v for v in result.violations if v.kind == "item_stock"]

    def test_agents_never_overlap(
        self, small_mission: Mission, small_actions: list[PlanAction], harvest_run: str
    ) -> None:
        result = check(small_mission, small_actions, {harvest_run: 3})
        for agent in result.agents:
            steps = sorted((s for s in result.plan if s.agent == agent), key=lambda s: s.start)
            assert all(a.end <= b.start for a, b in zip(steps, steps[1:], strict=False))


class TestDeadline:
    def tight(self, data: dict[str, Any], formulation: str, actions: list[PlanAction]) -> Mission:
        """The mission with max_duration a bit after the plan's end."""
        data["constraints"]["max_duration"] = max(a.end for a in actions) / 60 + 0.5
        data["constraints"]["deadline_formulation"] = formulation
        if formulation == "soft":
            data["functions"]["objective_deterministic_planning"] += " + 100*lateness"
        return parse_mission(data)

    def test_hard_deadline_is_violated(
        self, small_mission_data: dict[str, Any], small_actions: list[PlanAction], harvest_run: str
    ) -> None:
        mission = self.tight(small_mission_data, "hard", small_actions)
        assert check(mission, small_actions, {}).meets_all_constraints
        result = check(mission, small_actions, {harvest_run: 3})
        late = [v for v in result.violations if v.kind == "deadline"]
        assert late and all(v.hard for v in late)
        assert "final_delivery" in {t for v in late for t in v.tasks}
        assert result.lateness > 0 and not result.meets_all_constraints

    def test_soft_deadline_is_reported_but_allowed(
        self, small_mission_data: dict[str, Any], small_actions: list[PlanAction], harvest_run: str
    ) -> None:
        mission = self.tight(small_mission_data, "soft", small_actions)
        result = check(mission, small_actions, {harvest_run: 3})
        late = [v for v in result.violations if v.kind == "deadline"]
        assert late and not any(v.hard for v in late)
        assert result.meets_all_constraints


class TestViolations:
    def out_of_order_plan(self) -> list[PlanAction]:
        """human1 delivers row 1 before harvesting it: dependencies and item stock cannot hold."""
        return [
            PlanAction("dotask", "human1", "r2_start", "r2_end", 100, 200, "harvest_r2"),
            PlanAction("dotask", "human1", "r2_end", "cp", 300, 400, "deliver_cp_r2"),
            PlanAction("dotask", "human1", "r1_end", "cp", 500, 600, "deliver_cp_r1"),
            PlanAction("dotask", "human1", "r1_start", "r1_end", 700, 800, "harvest_r1"),
            PlanAction("dotask", "tractor1", "cp", "winery", 900, 1000, "final_delivery"),
        ]

    def test_out_of_order_plan_is_reported(self, small_mission: Mission) -> None:
        result = check(small_mission, self.out_of_order_plan(), {})
        kinds = {v.kind for v in result.violations}
        assert {"dependencies", "item_stock"} <= kinds
        dependency = next(v for v in result.violations if v.kind == "dependencies")
        assert "deliver_cp_r1" in dependency.tasks
        assert not result.meets_all_constraints

    def test_plan_of_another_mission_is_refused(self, small_mission: Mission) -> None:
        plan = [PlanAction("dotask", "human1", "r1_start", "cp", 0, 10, "harvest_r1")]
        with pytest.raises(ValueError, match="does not match the mission"):
            check(small_mission, plan, {})

    def test_missing_hard_task_gives_no_schedule(self, small_mission: Mission) -> None:
        plan = [a for a in self.out_of_order_plan() if a.task != "final_delivery"]
        result = check(small_mission, plan, {})
        assert result.timespan is None and result.plan == []
        assert [v.kind for v in result.violations] == ["no_schedule"]
        assert not result.meets_all_constraints


# ----------------------------------------------------------------------
# Alternatives and files
# ----------------------------------------------------------------------


class TestAlternatives:
    def test_check_alternatives_keeps_the_layout(
        self, small_mission: Mission, small_actions: list[PlanAction], harvest_run: str
    ) -> None:
        solutions = [
            pareto_solution(small_actions, {}, 1),
            pareto_solution(small_actions, {harvest_run: 3}, 2),
        ]
        result = check_alternatives(small_mission, alternatives_of(small_actions, solutions), time_limit=30)
        assert [s.paretoSolutionId for s in result.pareto] == [1, 2]
        assert result.plan == alternatives_of(small_actions, []).plan
        assert result.pareto[1].tasksRetries == solutions[1].tasksRetries
        assert result.pareto[1].QoS == solutions[1].QoS
        assert all(s.meetsAllConstraints == s.retryCheck.meets_all_constraints for s in result.pareto)

    def test_only_passed(self) -> None:
        def checked(solution_id: int, passed: bool) -> CheckedParetoSolution:
            qos = QoS(probabilitySucc=0.9, cost=1.0, meetsMinProbability=True)
            retry_check = RetryCheck(status="OPTIMAL", solveTime=0, maxDuration=10, totalRetries=0)
            return CheckedParetoSolution(
                paretoSolutionId=solution_id,
                QoS=qos,
                tasksRetries=[],
                meetsAllConstraints=passed,
                retryCheck=retry_check,
            )

        alternatives = PlanAlternativesRetries(
            plan=[], pareto=[checked(1, True), checked(2, False)], minProbability=0.9
        )
        assert [s.paretoSolutionId for s in alternatives.only_passed().pareto] == [1]
        assert len(alternatives.pareto) == 2

    def test_check_alternatives_file_writes_results(
        self,
        tmp_path: Path,
        small_mission_data: dict[str, Any],
        small_actions: list[PlanAction],
        harvest_run: str,
    ) -> None:
        mission_file = tmp_path / "planning_problem.json"
        mission_file.write_text(json.dumps(small_mission_data), encoding="utf-8")
        folder = plan_output_path(mission_file).parent
        solutions = [pareto_solution(small_actions, {harvest_run: k}, k + 1) for k in range(2)]
        alternatives_of(small_actions, solutions).write(folder / ALTERNATIVES_FILE)

        run = check_alternatives_file(
            mission_file, config_file=tmp_path / "missing_config.json", time_limit=30
        )

        assert run.alternatives_file == folder / RETRIES_OK_FILE
        saved = load_alternatives_retries(run.alternatives_file)
        assert saved == run.alternatives and len(saved.pareto) == 2
        assert set(run.plan_files) == {1, 2}
        retry_plan = retry_plan_path(folder, 2).read_text(encoding="utf-8")
        assert retry_plan.startswith("SequentialPlan:") and retry_label(harvest_run, 1) in retry_plan
        first = saved.pareto[0].retryCheck.plan
        assert retry_plan_path(folder, 1).read_text(encoding="utf-8") == plan_text(
            plan_of(saved.model_copy(update={"plan": first}))
        )

    def test_missing_alternatives_file(self, tmp_path: Path, small_mission_data: dict[str, Any]) -> None:
        mission_file = tmp_path / "planning_problem.json"
        mission_file.write_text(json.dumps(small_mission_data), encoding="utf-8")
        with pytest.raises(FileNotFoundError, match="No alternatives"):
            check_alternatives_file(mission_file)


class TestConfig:
    def test_defaults_without_file_or_section(self, tmp_path: Path) -> None:
        assert load_retry_check_params(tmp_path / "missing.json").TIME_LIMIT_SECONDS == 60.0
        config = tmp_path / "config.json"
        config.write_text(json.dumps({"EVOLUTION_PARAMS": {}}), encoding="utf-8")
        assert load_retry_check_params(config).TIME_LIMIT_SECONDS == 60.0

    def test_section_is_read(self, tmp_path: Path) -> None:
        config = tmp_path / "config.json"
        config.write_text(
            json.dumps({"RETRY_CHECK": {"TIME_LIMIT_SECONDS": 5}}),
            encoding="utf-8",
        )
        params = load_retry_check_params(config)
        assert params.TIME_LIMIT_SECONDS == 5

    def test_unknown_key_is_refused(self, tmp_path: Path) -> None:
        config = tmp_path / "config.json"
        config.write_text(json.dumps({"RETRY_CHECK": {"TIME_LIMIT": 5}}), encoding="utf-8")
        with pytest.raises(ValueError):
            load_retry_check_params(config)


def test_section3_end_to_end() -> None:
    """Section 3: plan, give every task run its maximum retries, and check the plan with CP."""
    mission = load_mission(SECTION3 / "planning_problem.json")
    solution = solve_deterministic(mission, time_limit=60)
    assert solution is not None
    actions = list(solution.actions)
    most = {
        a.task: mission.capability(a.agent_id, a.task.split("#", 1)[0]).number_of_retries
        for a in actions
        if a.kind == "dotask" and a.task
    }
    solutions = [pareto_solution(actions, {}, 1), pareto_solution(actions, most, 2)]
    result = check_alternatives(mission, alternatives_of(actions, solutions), time_limit=60)
    without, with_retries = (s.retryCheck for s in result.pareto)
    assert without.timespan == pytest.approx(solution.timespan)
    assert without.violations == [] and result.pareto[0].meetsAllConstraints
    assert with_retries.timespan > without.timespan
    assert with_retries.totalRetries == sum(most.values())
    attempts = sum(1 for s in with_retries.plan if s.name == "dotask")
    assert attempts == len(runs_of(actions)) + sum(most.values())
