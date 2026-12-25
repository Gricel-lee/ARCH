"""Tests of the alternative plans with task retries (EvoChecker / PRISM models and results)."""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from arch_plan.core.deterministic.solution import PlanAction, PlanSolution, plan_output_path
from arch_plan.core.mission_loader import Mission, parse_mission
from arch_plan.core.uncertainty import (
    EvoCheckerError,
    generate_alternative_plans,
    load_config,
    plan_actions,
)
from arch_plan.core.uncertainty.config import (
    DEFAULT_CONFIG_FILE,
    EVOCHECKER_DIR_ENV_VAR,
    EVOCHECKER_JAR,
    UncertaintyConfig,
)
from arch_plan.core.uncertainty.evochecker import (
    NoParetoFrontError,
    check_installed,
    config_properties,
    find_results,
    library_variable,
    run_evochecker,
)
from arch_plan.core.uncertainty.model import (
    RetryModel,
    identifier,
    retry_probability,
    task_of_run,
    write_model_files,
)
from arch_plan.core.uncertainty.solution import (
    combine_alternatives,
    load_alternatives,
    parse_pareto_front,
    parse_pareto_set,
    read_alternatives,
)

SECTION3 = Path(__file__).resolve().parent / "data" / "section3_rows3_drones2_humans2" / "planning_problem.json"


@pytest.fixture
def small_mission(small_mission_data: dict[str, Any]) -> Mission:
    """The small two-row mission of conftest."""
    return parse_mission(small_mission_data)


@pytest.fixture
def small_plan() -> list[PlanAction]:
    """Hand-made plan of the small mission: harvest and deliver row 1, drone and tractor runs."""
    return [
        PlanAction("move", "human1", "cp", "r1_start", 0, 30),
        PlanAction("dotask", "human1", "r1_start", "r1_end", 30, 300, "harvest_r1"),
        PlanAction("dotask", "human1", "r1_end", "hp", 300, 320, "deliver_hp_r1"),
        PlanAction("dotask", "drone1", "hp", "cp", 320, 330, "drone_run#1"),
        PlanAction("dotask", "drone1", "hp", "cp", 340, 350, "drone_run#2"),
        PlanAction("dotask", "tractor1", "cp", "winery", 400, 450, "final_delivery"),
    ]


@pytest.fixture
def small_model(small_mission: Mission, small_plan: list[PlanAction]) -> RetryModel:
    """Retry model of the hand-made plan."""
    return RetryModel(small_mission, small_plan)


def write_evochecker_files(folder: Path, names: list[str], front: list[str], rows: list[str]) -> tuple[Path, Path]:
    """Write fake EvoChecker ``_Front`` and ``_Set`` files."""
    folder.mkdir(parents=True, exist_ok=True)
    front_file, set_file = folder / "RUN_NSGAII_Front", folder / "RUN_NSGAII_Set"
    front_file.write_text('P=? [ F "success" ]\tR{"time"}=? [ F "done" ]\n' + "\n".join(front) + "\n")
    set_file.write_text(" ".join(names) + "\n\n" + "\n".join(rows) + "\n")
    return front_file, set_file


def evochecker_available() -> bool:
    """True if java and the EvoChecker jar of config.json are available."""
    try:
        config, base_dir = load_config()
        check_installed(config.evochecker_dir(base_dir))
    except (EvoCheckerError, FileNotFoundError):
        return False
    return shutil.which(config.EVOCHECKER.JAVA) is not None


EVOCHECKER_SECTION: dict[str, Any] = {
    "DIRECTORY": "apps/EvoChecker",
    "ALGORITHM": "NSGAII",
    "PROCESSORS": 1,
    "JAVA": "java",
    "JAVA_MAX_HEAP": "3g",
}
"""A complete EVOCHECKER section of config.json."""

# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------


class TestHelpers:
    """Names and the retry probability."""

    def test_identifier(self) -> None:
        assert identifier("drone_pick_n_deliver#2") == "drone_pick_n_deliver_2"
        assert identifier("a-b c") == "a_b_c"
        assert identifier("1abc") == "_1abc"

    def test_task_of_run(self) -> None:
        assert task_of_run("drone_pick_n_deliver#12") == "drone_pick_n_deliver"
        assert task_of_run("harvest_row01") == "harvest_row01"

    def test_retry_probability_grows_from_p_to_one(self) -> None:
        values = [retry_probability(0.9, 1.0, k) for k in range(6)]
        assert values[0] == pytest.approx(0.9)
        assert all(a < b for a, b in zip(values, values[1:], strict=False))
        assert all(v <= 1.0 for v in values)
        assert retry_probability(1.0, 2.0, 3) == pytest.approx(1.0)


class TestRetryModel:
    """DTMC of a plan with retries."""

    def test_steps_per_agent_in_plan_order(self, small_model: RetryModel) -> None:
        assert small_model.agent_ids == ["human1", "drone1", "tractor1"]
        human = small_model.steps["human1"]
        assert [s.action.kind for s in human] == ["move", "dotask", "dotask"]
        assert human[0].retry is None and human[1].retry is not None

    def test_agents_without_actions_are_left_out(self, small_mission: Mission, small_plan: list[PlanAction]) -> None:
        model = RetryModel(small_mission, [a for a in small_plan if a.agent_id == "human1"])
        assert model.agent_ids == ["human1"]

    def test_retry_variables(self, small_model: RetryModel) -> None:
        variables = {v.run_id: v for v in small_model.retry_variables()}
        assert set(variables) == {"harvest_r1", "deliver_hp_r1", "drone_run#1", "drone_run#2", "final_delivery"}
        harvest = variables["harvest_r1"]
        assert (harvest.agent_id, harvest.task_id, harvest.max_retries) == ("human1", "harvest_r1", 3)
        assert harvest.probability == 0.98 and harvest.steepness == 1.0
        assert variables["drone_run#2"].name == "drone1_maxRetry_drone_run_2"
        assert variables["drone_run#2"].task_id == "drone_run"
        assert len({v.name for v in variables.values()}) == len(variables)
        assert [v.run_id for v in small_model.evolvable_variables()] == ["harvest_r1"]

    def test_step_time_and_fatigue_from_mission(self, small_mission: Mission, small_model: RetryModel) -> None:
        human = small_model.steps["human1"]
        assert human[1].time == pytest.approx(small_mission.task_duration("human1", "harvest_r1"))
        assert human[1].fatigue == pytest.approx(small_mission.task_fatigue("human1", "harvest_r1"))
        agent = small_mission.agents["human1"]
        assert human[0].time == pytest.approx(small_mission.locations.travel_time(agent, "cp", "r1_start"))
        assert human[0].fatigue == 0.0

    def test_unknown_task_or_agent_raises(self, small_mission: Mission) -> None:
        with pytest.raises(KeyError):
            RetryModel(small_mission, [PlanAction("dotask", "drone1", "r1_start", "r1_end", 0, 5, "harvest_r1")])
        with pytest.raises(KeyError):
            RetryModel(small_mission, [PlanAction("move", "ghost", "cp", "hp", 0, 5)])

    def test_evochecker_model_declares_evolvable_retries(self, small_model: RetryModel) -> None:
        text = small_model.model_text(evolvable=True)
        assert text.startswith("dtmc")
        assert "evolve int human1_maxRetry_harvest_r1 [0..3];" in text
        assert "const int human1_maxRetry_deliver_hp_r1 = 0;" in text
        assert "label " not in text
        assert "module human1_plan" in text and "module tractor1_plan" in text
        assert 'rewards "time"' in text and 'rewards "fatigue"' in text

    def test_prism_model_uses_constants_and_labels(self, small_model: RetryModel) -> None:
        text = small_model.model_text(evolvable=False)
        assert "evolve" not in text
        assert "const int human1_maxRetry_harvest_r1;" in text
        assert 'label "success" = human1=human1_final & drone1=drone1_final & tractor1=tractor1_final;' in text

    def test_task_with_retries_has_retry_and_fail_commands(self, small_model: RetryModel) -> None:
        commands = small_model.step_commands("human1", small_model.steps["human1"][1])
        assert len(commands) == 2
        assert "human1_retry < human1_maxRetry_harvest_r1" in commands[0]
        assert "(human1_retry'=human1_retry+1)" in commands[0]
        assert "(human1'=human1_fail)" in commands[1]

    def test_task_without_retries_fails_directly(self, small_model: RetryModel) -> None:
        commands = small_model.step_commands("human1", small_model.steps["human1"][2])
        assert len(commands) == 1
        assert "(human1'=3)" in commands[0] and "(human1'=human1_fail)" in commands[0]

    def test_states_and_counters(self, small_model: RetryModel) -> None:
        text = small_model.model_text(evolvable=True)
        assert "const int human1_final = 3;" in text and "const int human1_fail = 4;" in text
        assert "human1_retry : [0..3] init 0;" in text
        assert "drone1_retry : [0..1] init 0;" in text

    def test_time_rewards_on_every_step(self, small_model: RetryModel) -> None:
        rewards = small_model.rewards("time")
        assert rewards[0] == 'rewards "time"' and rewards[-1] == "endrewards"
        assert sum(1 for line in rewards if line.strip().startswith("[")) == 6
        fatigue = small_model.rewards("fatigue")
        assert sum(1 for line in fatigue if line.strip().startswith("[")) == 2

    def test_evochecker_properties(self, small_model: RetryModel) -> None:
        text = small_model.evochecker_properties(0.9)
        assert "//objective, max\nP=? [ F \"success\" ]" in text
        assert '//objective, min\nR{"time"}=? [ F "done" ]' in text
        assert "//constraint, min, 0.9\n" in text

    def test_write_model_files(self, small_model: RetryModel, tmp_path: Path) -> None:
        files = write_model_files(small_model, tmp_path / "out", 0.9)
        for path in (files.evochecker_model, files.evochecker_properties, files.prism_model, files.prism_properties):
            assert path.is_file() and path.parent == tmp_path / "out"
        assert "evolve int" in files.evochecker_model.read_text()
        assert "evolve" not in files.prism_model.read_text()

    def test_model_from_solved_plan(self, small_mission: Mission) -> None:
        from arch_plan.core.deterministic.solver import solve_deterministic

        solution = solve_deterministic(small_mission, time_limit=30)
        assert solution is not None
        model = RetryModel(small_mission, solution.actions)
        runs = {v.run_id for v in model.retry_variables()}
        assert runs == set(solution.task_agent)


# ---------------------------------------------------------------------------
# Solution
# ---------------------------------------------------------------------------


class TestSolution:
    """Reading EvoChecker results and the combined JSON."""

    def test_parse_front_and_set(self, tmp_path: Path) -> None:
        front_file, set_file = write_evochecker_files(tmp_path, ["a", "b"], ["0.9\t10.5", "0.8\t9"], ["1 2", "0 0"])
        assert parse_pareto_front(front_file) == [(0.9, 10.5), (0.8, 9.0)]
        assert parse_pareto_set(set_file) == (["a", "b"], [[1, 2], [0, 0]])

    def test_wrong_set_line_raises(self, tmp_path: Path) -> None:
        _, set_file = write_evochecker_files(tmp_path, ["a", "b"], ["0.9 1"], ["1"])
        with pytest.raises(ValueError):
            parse_pareto_set(set_file)

    def test_combine_sorts_dedupes_and_checks_min_probability(
        self, small_model: RetryModel, small_plan: list[PlanAction]
    ) -> None:
        name = small_model.evolvable_variables()[0].name
        result = combine_alternatives(
            small_plan,
            small_model.retry_variables(),
            [(0.85, 9.0), (0.97, 12.0), (0.97, 12.0)],
            [name],
            [[0], [3], [3]],
            0.9,
        )
        assert [s.paretoSolutionId for s in result.pareto] == [1, 2]
        best, worst = result.pareto
        assert best.QoS.probabilitySucc == 0.97 and best.QoS.meetsMinProbability
        assert not worst.QoS.meetsMinProbability
        retries = {r.task: r.maxRetry for r in best.tasksRetries}
        assert retries["harvest_r1"] == 3 and retries["deliver_hp_r1"] == 0
        assert len(best.tasksRetries) == len(small_model.retry_variables())
        assert result.best() == best
        assert [s.start for s in result.plan] == sorted(s.start for s in result.plan)

    def test_combine_errors(self, small_model: RetryModel, small_plan: list[PlanAction]) -> None:
        variables = small_model.retry_variables()
        with pytest.raises(ValueError):
            combine_alternatives(small_plan, variables, [(0.9, 1.0)], ["x"], [], 0.9)
        with pytest.raises(KeyError):
            combine_alternatives(small_plan, variables, [(0.9, 1.0)], ["unknown"], [[1]], 0.9)

    def test_json_layout_and_round_trip(
        self, small_model: RetryModel, small_plan: list[PlanAction], tmp_path: Path
    ) -> None:
        name = small_model.evolvable_variables()[0].name
        front_file, set_file = write_evochecker_files(tmp_path, [name], ["0.95 11"], ["2"])
        result = read_alternatives(small_plan, small_model.retry_variables(), front_file, set_file, 0.9)
        saved = result.write(tmp_path / "out" / "plan_alternatives.json")
        data = json.loads(saved.read_text())
        assert set(data) == {"plan", "pareto", "minProbability"}
        assert set(data["plan"][0]) == {"name", "agent", "initialLocation", "endLocation", "taskId", "start", "end"}
        assert set(data["pareto"][0]) == {"paretoSolutionId", "QoS", "tasksRetries"}
        assert set(data["pareto"][0]["QoS"]) == {"probabilitySucc", "cost", "meetsMinProbability"}
        assert set(data["pareto"][0]["tasksRetries"][0]) == {"maxRetry", "agent", "task", "variable"}
        assert load_alternatives(saved) == result


# ---------------------------------------------------------------------------
# Solver: config, EvoChecker and pipeline
# ---------------------------------------------------------------------------


class TestConfig:
    """config.json settings."""

    def test_project_config(self) -> None:
        config, base_dir = load_config(DEFAULT_CONFIG_FILE)
        assert config.EVOLUTION_PARAMS.POPULATION_SIZE >= 2
        assert base_dir == DEFAULT_CONFIG_FILE.parent
        assert config.evochecker_dir(base_dir) == (base_dir / "apps" / "EvoChecker").resolve()

    def test_other_sections_ignored_and_values_checked(self, tmp_path: Path) -> None:
        good = tmp_path / "config.json"
        good.write_text(
            json.dumps(
                {
                    "EVOLUTION_PARAMS": {"POPULATION_SIZE": 4, "MAX_EVALUATIONS": 8, "TIME_LIMIT_SECONDS": 90},
                    "EVOCHECKER": EVOCHECKER_SECTION,
                    "OTHER": 1,
                }
            )
        )
        config, _ = load_config(good)
        params = config.EVOLUTION_PARAMS
        assert (params.POPULATION_SIZE, params.MAX_EVALUATIONS, params.TIME_LIMIT_SECONDS) == (4, 8, 90)
        bad = tmp_path / "bad.json"
        bad.write_text(json.dumps({"EVOLUTION_PARAMS": {"POPULATION_SIZE": 0}, "EVOCHECKER": EVOCHECKER_SECTION}))
        with pytest.raises(ValidationError):
            load_config(bad)
        typo = tmp_path / "typo.json"
        typo.write_text(json.dumps({"EVOLUTION_PARAMS": {"POPULATION": 10}, "EVOCHECKER": EVOCHECKER_SECTION}))
        with pytest.raises(ValidationError):
            load_config(typo)
        no_time = tmp_path / "no_time.json"
        no_time.write_text(json.dumps({"EVOLUTION_PARAMS": {"TIME_LIMIT_SECONDS": 0}, "EVOCHECKER": EVOCHECKER_SECTION}))
        with pytest.raises(ValidationError):
            load_config(no_time)

    def test_evochecker_section_is_required(self, tmp_path: Path) -> None:
        missing = tmp_path / "missing.json"
        missing.write_text(json.dumps({"EVOLUTION_PARAMS": {}}))
        with pytest.raises(ValidationError):
            load_config(missing)
        for field in EVOCHECKER_SECTION:
            partial = tmp_path / f"no_{field}.json"
            section = {k: v for k, v in EVOCHECKER_SECTION.items() if k != field}
            partial.write_text(json.dumps({"EVOLUTION_PARAMS": {}, "EVOCHECKER": section}))
            with pytest.raises(ValidationError):
                load_config(partial)

    def test_evolution_params_section_is_required(self, tmp_path: Path) -> None:
        missing = tmp_path / "missing.json"
        missing.write_text(json.dumps({"EVOCHECKER": EVOCHECKER_SECTION}))
        with pytest.raises(ValidationError):
            load_config(missing)

    def test_environment_variable_overrides_directory(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        config, base_dir = load_config()
        monkeypatch.setenv(EVOCHECKER_DIR_ENV_VAR, str(tmp_path))
        assert config.evochecker_dir(base_dir) == tmp_path.resolve()


class TestEvoChecker:
    """EvoChecker files and results."""

    def test_config_properties(self, tmp_path: Path) -> None:
        config, _ = load_config()
        text = config_properties("prob", tmp_path / "m.pm", tmp_path / "m.props", config, tmp_path)
        assert "PROBLEM = prob" in text
        assert f"MODEL_TEMPLATE_FILE = {(tmp_path / 'm.pm').resolve()}" in text
        assert f"POPULATION_SIZE = {config.EVOLUTION_PARAMS.POPULATION_SIZE}" in text
        assert f"MAX_EVALUATIONS = {config.EVOLUTION_PARAMS.MAX_EVALUATIONS}" in text
        assert "ALGORITHM = NSGAII" in text

    def test_missing_installation(self, tmp_path: Path) -> None:
        with pytest.raises(EvoCheckerError):
            check_installed(tmp_path)

    def test_find_results(self, tmp_path: Path) -> None:
        with pytest.raises(EvoCheckerError):
            find_results(tmp_path)
        front_file, set_file = write_evochecker_files(tmp_path / "data" / "p" / "NSGAII", ["a"], ["0.9 1"], ["1"])
        assert find_results(tmp_path) == (front_file, set_file)


@pytest.mark.skipif(sys.platform == "win32", reason="needs a POSIX shell")
def test_evochecker_is_aborted_at_time_limit(tmp_path: Path) -> None:
    """A run longer than the time limit is aborted, with the processes it started."""
    evochecker_dir = tmp_path / "EvoChecker"
    (evochecker_dir / "libs").mkdir(parents=True)
    (evochecker_dir / EVOCHECKER_JAR).write_text("")
    child_pid = tmp_path / "child.pid"
    fake_java = tmp_path / "fake_java.sh"
    fake_java.write_text(f"#!/bin/sh\nsleep 60 &\necho $! > {child_pid}\nsleep 60\n")
    fake_java.chmod(0o755)
    config = UncertaintyConfig.model_validate(
        {"EVOLUTION_PARAMS": {"TIME_LIMIT_SECONDS": 1}, "EVOCHECKER": {**EVOCHECKER_SECTION, "JAVA": str(fake_java)}}
    )
    config_file = tmp_path / "out" / "evochecker_config.properties"
    config_file.parent.mkdir()
    config_file.write_text("")
    started = time.perf_counter()
    with pytest.raises(EvoCheckerError, match="time limit of 1 s"):
        run_evochecker(config_file, config, evochecker_dir)
    assert time.perf_counter() - started < 10
    assert not (config_file.parent / "evochecker" / "libs").exists()
    pid = int(child_pid.read_text())
    for _ in range(50):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.1)
    else:
        pytest.fail("process started by EvoChecker is still running")


class TestPlanActions:
    """Which plan the alternatives are made for."""

    def test_from_solution_list_and_file(self, small_plan: list[PlanAction], tmp_path: Path) -> None:
        solution = PlanSolution(small_plan, {}, [], {}, 0.0, 0.0, "OPTIMAL", 0.0)
        mission_file = tmp_path / "problem.json"
        assert plan_actions(mission_file, solution) == small_plan
        assert plan_actions(mission_file, small_plan) == small_plan
        solution.write_plan(plan_output_path(mission_file))
        assert sorted(plan_actions(mission_file), key=lambda a: (a.start, a.agent_id)) == sorted(
            small_plan, key=lambda a: (a.start, a.agent_id)
        )

    def test_missing_plan_file(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            plan_actions(tmp_path / "problem.json")


def test_generate_alternative_plans_without_front(
    tmp_path: Path, small_mission_data: dict[str, Any], small_plan: list[PlanAction], monkeypatch: pytest.MonkeyPatch
) -> None:
    """EvoChecker ends without a Pareto front: an empty front is saved, and the note says so."""

    def no_front(*args: Any, **kwargs: Any) -> None:
        """EvoChecker ended normally without a front."""
        raise NoParetoFrontError("no front")

    monkeypatch.setattr("arch_plan.core.uncertainty.alternatives.run_evochecker", no_front)
    mission_file = tmp_path / "problem.json"
    mission_file.write_text(json.dumps(small_mission_data))
    run = generate_alternative_plans(mission_file, small_plan)
    assert run.evochecker is None and "no Pareto front found" in run.note
    assert load_alternatives(run.alternatives_file).pareto == []


def test_generate_alternative_plans_without_retries(
    tmp_path: Path, small_mission_data: dict[str, Any], small_plan: list[PlanAction], monkeypatch: pytest.MonkeyPatch
) -> None:
    """No task can be retried: one solution with 0 retries, without running EvoChecker."""

    def not_needed(*args: Any, **kwargs: Any) -> None:
        """Fail if EvoChecker is run."""
        raise AssertionError("EvoChecker must not run")

    monkeypatch.setattr("arch_plan.core.uncertainty.alternatives.run_evochecker", not_needed)
    for agent in small_mission_data["agents"]:
        for capability in agent["tasks"]:
            capability["number_of_retries"] = 0
    mission_file = tmp_path / "problem.json"
    mission_file.write_text(json.dumps(small_mission_data))
    run = generate_alternative_plans(mission_file, small_plan)
    assert run.evochecker is None
    (solution,) = run.alternatives.pareto
    variables = RetryModel(parse_mission(small_mission_data), small_plan).retry_variables()
    probability = 1.0
    for variable in variables:
        probability *= variable.probability
    assert solution.QoS.probabilitySucc == pytest.approx(probability)
    assert solution.QoS.cost > 0
    assert solution.QoS.meetsMinProbability == (probability >= run.alternatives.minProbability)
    assert [r.maxRetry for r in solution.tasksRetries] == [0] * len(variables)
    assert load_alternatives(run.alternatives_file) == run.alternatives


@pytest.mark.skipif(not evochecker_available(), reason="java or EvoChecker not available")
def test_generate_alternative_plans_with_evochecker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Whole pipeline on section 3 with a small population (runs EvoChecker).

    The library variable is already set, as by ROS or GitHub's setup-python: it must not reach EvoChecker.
    """
    monkeypatch.setenv(library_variable(), "/usr/lib")
    mission_file = tmp_path / "section3" / "planning_problem.json"
    mission_file.parent.mkdir()
    shutil.copy(SECTION3, mission_file)
    plan = PlanSolution(
        [
            PlanAction("move", "human1", "collection_point", "row01_start", 0, 14),
            PlanAction("dotask", "human1", "row01_start", "row01_end", 14, 705, "harvest_row01"),
            PlanAction("dotask", "human1", "row01_end", "collection_point", 705, 720, "deliver_to_collection_point_row01"),
            PlanAction("dotask", "tractor1", "collection_point", "final_destination", 720, 760, "final_delivery"),
        ],
        {}, [], {}, 0.0, 0.0, "OPTIMAL", 0.0,
    )
    config, base_dir = load_config()
    config_file = tmp_path / "config.json"
    config_file.write_text(
        json.dumps(
            {
                "EVOLUTION_PARAMS": {"POPULATION_SIZE": 6, "MAX_EVALUATIONS": 12},
                "EVOCHECKER": {**EVOCHECKER_SECTION, "DIRECTORY": str(config.evochecker_dir(base_dir))},
            }
        )
    )
    run = generate_alternative_plans(mission_file, plan, config_file)
    output_dir = mission_file.parent / "output_planning_problem"
    assert run.alternatives_file == output_dir / "plan_alternatives.json"
    for path in (
        run.model_files.evochecker_model,
        run.model_files.evochecker_properties,
        run.model_files.prism_model,
        run.evochecker_config,
    ):
        assert path.parent == output_dir and path.is_file()
    assert not (output_dir / "evochecker" / "libs").exists()
    pareto = run.alternatives.pareto
    assert pareto, (output_dir / "evochecker_log.txt").read_text()
    for solution in pareto:
        assert 0 < solution.QoS.probabilitySucc <= 1 and solution.QoS.cost > 0
        assert {r.task for r in solution.tasksRetries} == {
            "harvest_row01",
            "deliver_to_collection_point_row01",
            "final_delivery",
        }
    assert load_alternatives(run.alternatives_file) == run.alternatives
