"""Solve the deterministic planning problem of a mission with CPMpy.

``solve_deterministic`` builds the integer problem (``core.deterministic.problem``), the CP
model (``core.deterministic.cp_model``), solves it, and reads the plan
(``core.deterministic.solution``). ``solve_mission_file`` does the same from a JSON file
and saves the plan in ``<json folder>/output_<json name>/plan.txt``.
"""

from __future__ import annotations

import time
from pathlib import Path as FilePath

from arch_plan.core.deterministic.cp_model import DeterministicCPModel
from arch_plan.core.deterministic.problem import PlanningProblem
from arch_plan.core.deterministic.solution import PlanSolution, extract_solution, plan_output_path
from arch_plan.core.mission_loader import Mission, load_mission


def solver_time_limit(mission: Mission, time_limit: float | None = None) -> float:
    """Solver time limit in seconds: ``time_limit`` if given, else the mission's
    ``constraints.solver_time_limit_minutes`` converted to seconds."""
    if time_limit is not None:
        return time_limit
    return mission.constraints.solver_time_limit_minutes * 60.0


def solve_deterministic(
    mission: Mission,
    time_limit: float | None = None,
    solver: str = "ortools",
    time_resolution: int = 60,
    no_shared_paths: bool | None = None,
) -> PlanSolution | None:
    """Plan a mission: allocation of tasks to agents and their schedules.

    Args:
        mission: The validated mission (see ``arch_plan.core.mission_loader.load_mission``).
        time_limit: Solver time limit in seconds (None = the mission's
            ``constraints.solver_time_limit_minutes``).
        solver: CPMpy solver name.
        time_resolution: Integer time units per minute (60 = seconds).
        no_shared_paths: Override the mission's no_shared_paths constraint (None = keep it).

    Returns:
        The best plan found, or None if there is none (or none within the time limit).
    """
    model = DeterministicCPModel(PlanningProblem(mission, time_resolution), no_shared_paths)
    cp_model = model.build()
    started = time.perf_counter()
    found = cp_model.solve(solver=solver, time_limit=solver_time_limit(mission, time_limit))
    solve_time = time.perf_counter() - started
    if not found:
        return None
    status = cp_model.status().exitstatus.name
    return extract_solution(model, int(cp_model.objective_value()), status, solve_time)


def solve_mission_file(
    mission_file: str | FilePath,
    time_limit: float | None = None,
    solver: str = "ortools",
    time_resolution: int = 60,
    no_shared_paths: bool | None = None,
) -> tuple[PlanSolution | None, FilePath | None]:
    """Load a mission JSON, plan it, and save the plan next to the JSON.

    The plan is written to ``<json folder>/output_<json name>/plan.txt``.

    Args:
        mission_file: Path of the planning problem JSON.
        time_limit: Solver time limit in seconds (None = the mission's
            ``constraints.solver_time_limit_minutes``).
        solver: CPMpy solver name.
        time_resolution: Integer time units per minute (60 = seconds).
        no_shared_paths: Override the mission's no_shared_paths constraint (None = keep it).

    Returns:
        The plan (None if no plan was found) and the path of the saved plan file (None if
        nothing was saved).
    """
    solution = solve_deterministic(
        load_mission(mission_file), time_limit, solver, time_resolution, no_shared_paths
    )
    if solution is None:
        return None, None
    return solution, solution.write_plan(plan_output_path(mission_file))
