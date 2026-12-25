"""Files written by the CP check, in ``<json folder>/output_<json name>/``:

* ``plan_alternatives_retriesOK.json``: the plan and every Pareto solution with its check;
* ``retries/plan_retries_<paretoSolutionId>.txt``: the plan with retries of each solution,
  in the ``SequentialPlan`` format of ``plan.txt``.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path as FilePath

from arch_plan.core.deterministic.solution import PlanAction, plan_output_path
from arch_plan.core.postprocessing_retries.retries import action_of_step
from arch_plan.core.postprocessing_retries.schemas import PlanAlternativesRetries

RETRIES_OK_FILE = "plan_alternatives_retriesOK.json"
RETRY_PLANS_DIR = "retries"


def output_dir(mission_file: str | FilePath) -> FilePath:
    """Output folder of a mission: ``<json folder>/output_<json name>/``."""
    return plan_output_path(mission_file).parent


def retries_ok_path(mission_file: str | FilePath) -> FilePath:
    """Where the checked alternatives of a mission are saved."""
    return output_dir(mission_file) / RETRIES_OK_FILE


def retry_plan_path(folder: str | FilePath, solution_id: int) -> FilePath:
    """Where the plan with retries of one Pareto solution is saved, inside the output ``folder``."""
    return FilePath(folder) / RETRY_PLANS_DIR / f"plan_retries_{solution_id}.txt"


def plan_text(actions: Iterable[PlanAction]) -> str:
    """Actions in ``SequentialPlan`` format, sorted by start time (as ``plan.txt``)."""
    ordered = sorted(actions, key=lambda a: (a.start, a.agent_id, a.end))
    return "\n".join(["SequentialPlan:", *(f"    {a.to_line()}" for a in ordered)]) + "\n"


def write_retry_plans(alternatives: PlanAlternativesRetries, folder: str | FilePath) -> dict[int, FilePath]:
    """Write the plan with retries of every solution that has one; returns {solution id: file}."""
    written: dict[int, FilePath] = {}
    for solution in alternatives.pareto:
        if not solution.retryCheck.plan:
            continue
        target = retry_plan_path(folder, solution.paretoSolutionId)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(plan_text(action_of_step(s) for s in solution.retryCheck.plan), encoding="utf-8")
        written[solution.paretoSolutionId] = target
    return written


def write_results(
    alternatives: PlanAlternativesRetries, folder: str | FilePath
) -> tuple[FilePath, dict[int, FilePath]]:
    """Write ``plan_alternatives_retriesOK.json`` and the plans with retries into ``folder``."""
    json_file = alternatives.write(FilePath(folder) / RETRIES_OK_FILE)
    return json_file, write_retry_plans(alternatives, folder)
