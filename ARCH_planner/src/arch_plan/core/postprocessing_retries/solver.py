"""Check every Pareto solution of EvoChecker with CP, with all its retries in the plan.

``check_solution`` checks one solution, ``check_alternatives`` all of them, and
``check_alternatives_file`` does the same from the files of a mission and saves the results
(see ``output``)::

    from arch_plan.core.postprocessing_retries import check_alternatives_file

    run = check_alternatives_file("data/vineyard_sections/section3_rows10_drones2_humans2/planning_problem.json")
    print(len(run.alternatives.passed()), "of", len(run.alternatives.pareto), "solutions pass")
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path as FilePath

from arch_plan.core.deterministic.problem import PlanningProblem
from arch_plan.core.deterministic.solution import PlanAction
from arch_plan.core.mission_loader import Mission, load_mission
from arch_plan.core.postprocessing_retries.config import RetryCheckParams, load_retry_check_params
from arch_plan.core.postprocessing_retries.model import RetryCPModel, planned_visits
from arch_plan.core.postprocessing_retries.output import output_dir, write_results
from arch_plan.core.postprocessing_retries.retries import plan_of, retries_of, run_retries, total_retries
from arch_plan.core.postprocessing_retries.schedule import (
    agent_metrics,
    plan_with_retries,
    value,
    violations,
)
from arch_plan.core.postprocessing_retries.schemas import (
    CheckedParetoSolution,
    ConstraintViolation,
    PlanAlternativesRetries,
    RetryCheck,
)
from arch_plan.core.uncertainty.config import DEFAULT_CONFIG_FILE
from arch_plan.core.uncertainty.solution import (
    ALTERNATIVES_FILE,
    ParetoSolution,
    PlanAlternatives,
    PlanStepOut,
    load_alternatives,
)


@dataclass(frozen=True)
class RetryCheckRun:
    """Everything produced by ``check_alternatives_file``."""

    alternatives: PlanAlternativesRetries
    alternatives_file: FilePath
    plan_files: dict[int, FilePath]
    """Plan with retries of each Pareto solution that has a schedule, by solution id."""


def no_schedule(status: str, solve_time: float, max_duration: float, retries: int) -> RetryCheck:
    """Outcome when the solver finds no schedule (infeasible, or none within the time limit)."""
    return RetryCheck(
        status=status,
        solveTime=solve_time,
        maxDuration=max_duration,
        totalRetries=retries,
        violations=[
            ConstraintViolation(
                kind="no_schedule",
                message=f"the solver found no schedule for the plan with retries (status {status})",
            )
        ],
    )


def solved_check(model: RetryCPModel, status: str, solve_time: float) -> RetryCheck:
    """Outcome read from a solved model."""
    scale = model.base.scale
    return RetryCheck(
        status=status,
        solveTime=solve_time,
        timespan=value(model.base.timespan) / scale,
        lateness=value(model.base.lateness) / scale,
        maxDuration=model.problem.mission.constraints.max_duration,
        totalRetries=total_retries(model.retries),
        agents={a: agent_metrics(model, a) for a in model.base.agent_ids if model.planned.get(a)},
        violations=violations(model),
        plan=[PlanStepOut.from_action(a) for a in plan_with_retries(model)],
    )


def check_solution(
    problem: PlanningProblem,
    actions: Sequence[PlanAction],
    solution: ParetoSolution,
    time_limit: float = 60.0,
    solver: str = "ortools",
) -> RetryCheck:
    """Recompute the plan with every retry of ``solution`` and check the mission constraints.

    Args:
        problem: The mission's integer data (same ``time_resolution`` as the plan's times).
        actions: The plan the solution was made for.
        solution: A Pareto solution of EvoChecker (its ``tasksRetries``).
        time_limit: Solver time limit in seconds.
        solver: CPMpy solver name.

    Raises:
        ValueError: if the plan does not match the mission, or the solution has retries for
            task runs that are not in the plan.
    """
    retries = run_retries(actions, retries_of(solution))
    model = RetryCPModel(problem, actions, retries)
    cp_model = model.build()
    started = time.perf_counter()
    found = cp_model.solve(solver=solver, time_limit=time_limit)
    solve_time = time.perf_counter() - started
    status = cp_model.status().exitstatus.name
    if not found:
        return no_schedule(
            status, solve_time, problem.mission.constraints.max_duration, total_retries(retries)
        )
    return solved_check(model, status, solve_time)


def check_alternatives(
    mission: Mission,
    alternatives: PlanAlternatives,
    time_limit: float = 60.0,
    solver: str = "ortools",
    time_resolution: int = 60,
) -> PlanAlternativesRetries:
    """Check every Pareto solution of ``alternatives`` (see ``check_solution``).

    Args:
        mission: The mission the plan was made for.
        alternatives: The plan and its Pareto solutions (``plan_alternatives.json``).
        time_limit: Solver time limit per solution, in seconds.
        solver: CPMpy solver name.
        time_resolution: Plan time units per minute (60 = seconds, as the deterministic planner).

    Raises:
        ValueError: if the plan does not match the mission (checked before any solution).
    """
    problem = PlanningProblem(mission, time_resolution)
    actions = plan_of(alternatives)
    planned_visits(problem, actions)
    checked = [
        CheckedParetoSolution.from_check(
            solution, check_solution(problem, actions, solution, time_limit, solver)
        )
        for solution in alternatives.pareto
    ]
    return PlanAlternativesRetries(
        plan=alternatives.plan,
        pareto=checked,
        minProbability=alternatives.minProbability,
        timeResolution=time_resolution,
    )


def check_alternatives_file(
    mission_file: str | FilePath,
    alternatives_file: str | FilePath | None = None,
    config_file: str | FilePath = DEFAULT_CONFIG_FILE,
    time_limit: float | None = None,
    solver: str = "ortools",
    time_resolution: int = 60,
    mission: Mission | None = None,
    params: RetryCheckParams | None = None,
) -> RetryCheckRun:
    """Check the saved Pareto solutions of a mission and save the results next to them.

    Reads ``<json folder>/output_<json name>/plan_alternatives.json`` (unless
    ``alternatives_file`` is given) and writes ``plan_alternatives_retriesOK.json`` and
    ``retries/plan_retries_<id>.txt`` in the same folder.

    Args:
        mission_file: Path of the planning problem JSON.
        alternatives_file: The alternatives JSON (None = the one saved next to the mission).
        config_file: ``config.json`` with the optional ``RETRY_CHECK`` section.
        time_limit: Solver time limit per solution, in seconds (None = ``RETRY_CHECK.TIME_LIMIT_SECONDS``).
        solver: CPMpy solver name.
        time_resolution: Plan time units per minute (60 = seconds).
        mission: The loaded mission, to avoid loading ``mission_file`` again.
        params: Settings to use instead of ``RETRY_CHECK`` of ``config_file``.

    Raises:
        FileNotFoundError: if there is no alternatives JSON (run EvoChecker first).
        ValueError: if the plan does not match the mission.
    """
    folder = output_dir(mission_file)
    source = FilePath(alternatives_file) if alternatives_file is not None else folder / ALTERNATIVES_FILE
    if not source.is_file():
        raise FileNotFoundError(
            f"No alternatives at {source}: make them first with "
            "arch_plan.core.uncertainty.generate_alternative_plans"
        )
    params = params or load_retry_check_params(config_file)
    checked = check_alternatives(
        mission or load_mission(mission_file),
        load_alternatives(source),
        time_limit if time_limit is not None else params.TIME_LIMIT_SECONDS,
        solver,
        time_resolution,
    )
    json_file, plan_files = write_results(checked, folder)
    return RetryCheckRun(checked, json_file, plan_files)
