"""Check the Pareto solutions of EvoChecker with CP, with all their task retries in the plan.

Each Pareto solution gives the maximum retries of every task run of the plan. Retries take
time, so the plan is recomputed with CP (same agents, same task order, every retry right
after its task) and the mission constraints are checked again. The solutions that still meet
every constraint are saved in ``plan_alternatives_retriesOK.json`` with ``meetsAllConstraints``.
"""

from arch_plan.core.postprocessing_retries.config import RetryCheckParams, load_retry_check_params
from arch_plan.core.postprocessing_retries.model import RetryCPModel
from arch_plan.core.postprocessing_retries.output import RETRIES_OK_FILE, retries_ok_path, write_results
from arch_plan.core.postprocessing_retries.retries import plan_of, retry_label
from arch_plan.core.postprocessing_retries.schemas import (
    AgentRetryMetrics,
    CheckedParetoSolution,
    ConstraintViolation,
    PlanAlternativesRetries,
    RetryCheck,
    load_alternatives_retries,
)
from arch_plan.core.postprocessing_retries.solver import (
    RetryCheckRun,
    check_alternatives,
    check_alternatives_file,
    check_solution,
)

__all__ = [
    "RETRIES_OK_FILE",
    "AgentRetryMetrics",
    "CheckedParetoSolution",
    "ConstraintViolation",
    "PlanAlternativesRetries",
    "RetryCPModel",
    "RetryCheck",
    "RetryCheckParams",
    "RetryCheckRun",
    "check_alternatives",
    "check_alternatives_file",
    "check_solution",
    "load_alternatives_retries",
    "load_retry_check_params",
    "plan_of",
    "retries_ok_path",
    "retry_label",
    "write_results",
]
