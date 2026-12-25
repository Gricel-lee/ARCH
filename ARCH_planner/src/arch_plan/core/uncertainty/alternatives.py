"""Generate alternative task plans with task retries from a deterministic plan.

``generate_alternative_plans`` takes the plan of a mission (made by the CP-SAT planner),
writes the EvoChecker and PRISM models of the plan with retries, runs EvoChecker with the
parameters of ``config.json``, and saves the plan and its Pareto optimal retry
configurations in one JSON. Every file goes to ``<json folder>/output_<json name>/``.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path as FilePath

from arch_plan.core.deterministic.solution import (
    PlanAction,
    PlanSolution,
    parse_plan_text,
    plan_output_path,
)
from arch_plan.core.mission_loader import Mission, load_mission
from arch_plan.core.uncertainty.config import DEFAULT_CONFIG_FILE, UncertaintyConfig, load_config
from arch_plan.core.uncertainty.evochecker import (
    EVOCHECKER_LOG_FILE,
    EvoCheckerResult,
    NoParetoFrontError,
    run_evochecker,
    write_config_properties,
)
from arch_plan.core.uncertainty.model import RetryModel, RetryModelFiles, write_model_files
from arch_plan.core.uncertainty.solution import (
    ALTERNATIVES_FILE,
    PlanAlternatives,
    combine_alternatives,
    read_alternatives,
)

PlanInput = PlanSolution | Iterable[PlanAction] | str | FilePath | None
"""A solved plan, its actions, the path of a plan.txt file, or None (the saved plan.txt)."""


@dataclass(frozen=True)
class AlternativesRun:
    """Everything produced by ``generate_alternative_plans``."""

    alternatives: PlanAlternatives
    alternatives_file: FilePath
    model_files: RetryModelFiles
    evochecker_config: FilePath
    evochecker: EvoCheckerResult | None
    """None if EvoChecker was not needed (no task can be retried) or found no Pareto front."""
    note: str = ""
    """Why ``evochecker`` is None (empty if EvoChecker made the front)."""


def plan_actions(mission_file: str | FilePath, plan: PlanInput = None) -> list[PlanAction]:
    """Actions of the plan to make alternatives for.

    Args:
        mission_file: Path of the planning problem JSON.
        plan: A ``PlanSolution``, a list of actions, a plan.txt path, or None to read
            ``<json folder>/output_<json name>/plan.txt``.

    Raises:
        FileNotFoundError: if the plan file does not exist (run the deterministic planner first).
    """
    if isinstance(plan, PlanSolution):
        return list(plan.actions)
    if plan is None or isinstance(plan, str | FilePath):
        plan_file = FilePath(plan) if plan is not None else plan_output_path(mission_file)
        if not plan_file.is_file():
            raise FileNotFoundError(
                f"No plan at {plan_file}: make one first with "
                "arch_plan.core.deterministic.solver.solve_mission_file"
            )
        return parse_plan_text(plan_file.read_text(encoding="utf-8"))
    return list(plan)


def generate_alternative_plans(
    mission_file: str | FilePath,
    plan: PlanInput = None,
    config_file: str | FilePath = DEFAULT_CONFIG_FILE,
    mission: Mission | None = None,
    time_limit: float | None = None,
    config: UncertaintyConfig | None = None,
) -> AlternativesRun:
    """Alternative retry configurations of a plan, found by EvoChecker.

    Files written to ``<json folder>/output_<json name>/``:

    * ``retries_evochecker.pm`` / ``retries_evochecker.props``: EvoChecker model and properties;
    * ``retries.prism`` / ``retries.props``: PRISM model (retries as constants) and properties;
    * ``evochecker_config.properties``, ``evochecker_log.txt`` and ``evochecker/`` (results);
    * ``plan_alternatives.json``: the plan and its Pareto optimal retry configurations.

    If no task of the plan can be retried, there is only one configuration (0 retries) and
    EvoChecker has nothing to search for: its quality of service is calculated directly.

    If EvoChecker ends normally without a Pareto front, the plan is still valid: the JSON is
    saved with an empty ``pareto``, and ``note`` says so.

    Args:
        mission_file: Path of the planning problem JSON.
        plan: The plan (see ``plan_actions``); None reads the saved plan.txt.
        config_file: ``config.json`` with ``EVOLUTION_PARAMS`` and ``EVOCHECKER``.
        mission: The loaded mission, to avoid loading ``mission_file`` again.
        time_limit: Seconds before EvoChecker is aborted (None = ``EVOLUTION_PARAMS.TIME_LIMIT_SECONDS``).
        config: Settings to use instead of the content of ``config_file`` (e.g. values edited
            in the UI); relative paths are still resolved from the folder of ``config_file``.

    Raises:
        FileNotFoundError: if there is no plan.
        EvoCheckerError: if EvoChecker is missing, fails, or is aborted at the time limit.
    """
    mission_file = FilePath(mission_file)
    mission = mission or load_mission(mission_file)
    actions = plan_actions(mission_file, plan)
    file_config, base_dir = load_config(config_file)
    config = config or file_config
    evochecker_dir = config.evochecker_dir(base_dir)
    output_dir = plan_output_path(mission_file).parent
    min_probability = mission.constraints.mission_probability_of_success

    model = RetryModel(mission, actions)
    model_files = write_model_files(model, output_dir, min_probability)
    config_properties = write_config_properties(
        output_dir,
        f"retries-{mission_file.parent.name}",
        model_files.evochecker_model,
        model_files.evochecker_properties,
        config,
        evochecker_dir,
    )
    variables = model.retry_variables()
    result: EvoCheckerResult | None = None
    note = ""
    if model.evolvable_variables():
        try:
            result = run_evochecker(config_properties, config, evochecker_dir, time_limit)
            alternatives = read_alternatives(
                actions, variables, result.front_file, result.set_file, min_probability
            )
        except NoParetoFrontError:
            note = f"no Pareto front found by EvoChecker, see {output_dir / EVOCHECKER_LOG_FILE}"
            alternatives = combine_alternatives(actions, variables, [], [], [], min_probability)
    else:
        note = "no task can be retried: EvoChecker not needed"
        alternatives = combine_alternatives(
            actions, variables, [model.qos_without_retries()], [], [[]], min_probability
        )
    alternatives_file = alternatives.write(output_dir / ALTERNATIVES_FILE)
    return AlternativesRun(alternatives, alternatives_file, model_files, config_properties, result, note)
