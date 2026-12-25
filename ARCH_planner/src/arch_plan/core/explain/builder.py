"""Build the ``ExplanationContext`` of one Pareto solution from the mission and the CP check.

Inputs:

* the mission (``Mission``);
* the plan and its Pareto solutions checked with their retries
  (``PlanAlternativesRetries``, from ``plan_alternatives_retriesOK.json``): its plan is the
  best case, and the ``retryCheck`` of the selected solution is the worst case;
* the best case values per agent (``RetryCheck`` of the plan with no retries, see
  ``best_case_check``).

Each function computes one part of the context.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence

from arch_plan.core.deterministic.problem import PlanningProblem
from arch_plan.core.explain.context import (
    AgentHighlight,
    AgentOutcome,
    AgentSchedule,
    CaseOutcome,
    ConstraintFacts,
    ExplanationContext,
    FrontPoint,
    FrontPosition,
    Highlights,
    MissionFacts,
    PlanOverview,
    QualityOfService,
    RetryFacts,
    TaskRetryFact,
    ViolationFact,
)
from arch_plan.core.mission_loader import Mission
from arch_plan.core.postprocessing_retries.retries import plan_of
from arch_plan.core.postprocessing_retries.schemas import (
    CheckedParetoSolution,
    PlanAlternativesRetries,
    RetryCheck,
)
from arch_plan.core.postprocessing_retries.solver import check_solution
from arch_plan.core.uncertainty.solution import ParetoSolution, PlanStepOut, QoS

BEST_CASE = "plan without retries: no task fails"
WORST_CASE = "plan with every retry of the solution: every task fails as often as allowed"
MOST_RETRIED_SHOWN = 5
RUN_SEPARATOR = "#"
"""Runs of repeatable tasks are named ``<task id>#<k>`` in the plan."""


def rounded(value: float | None, digits: int = 1) -> float | None:
    """``value`` rounded to ``digits`` decimals (None stays None)."""
    return None if value is None else round(value, digits)


def find_solution(alternatives: PlanAlternativesRetries, solution_id: int) -> CheckedParetoSolution:
    """The checked Pareto solution with ``paretoSolutionId`` = ``solution_id``.

    Raises:
        KeyError: if there is no such solution.
    """
    for solution in alternatives.pareto:
        if solution.paretoSolutionId == solution_id:
            return solution
    known = [s.paretoSolutionId for s in alternatives.pareto]
    raise KeyError(f"No Pareto solution #{solution_id} (solutions: {known})")


# ----------------------------------------------------------------------
# Mission and plan
# ----------------------------------------------------------------------


def mission_facts(mission: Mission) -> MissionFacts:
    """Name, agents, number of tasks and constraints of the mission."""
    spec = mission.spec
    return MissionFacts(
        name=spec.metadata.name,
        description=spec.metadata.description,
        agents={a.id: a.type for a in spec.agents},
        tasks_in_mission=len(spec.tasks),
        deadline_min=spec.constraints.max_duration,
        deadline_formulation=spec.constraints.deadline_formulation,
        min_probability_of_success=spec.constraints.mission_probability_of_success,
    )


def step_line(step: PlanStepOut, time_resolution: int) -> str:
    """A task of the plan as one line: ``harvest_row01: row01_start -> row01_end, 0.0-25.5 min``."""
    start, end = step.start / time_resolution, step.end / time_resolution
    return f"{step.taskId}: {step.initialLocation} -> {step.endLocation}, {start:.1f}-{end:.1f} min"


def agent_schedules(mission: Mission, plan: Sequence[PlanStepOut], time_resolution: int) -> list[AgentSchedule]:
    """Tasks of every agent of the plan, in time order (moves between tasks are left out)."""
    tasks: dict[str, list[PlanStepOut]] = {}
    for step in sorted(plan, key=lambda s: (s.start, s.end)):
        if step.name == "dotask":
            tasks.setdefault(step.agent, []).append(step)
    return [
        AgentSchedule(
            agent=agent_id,
            agent_type=mission.agents[agent_id].type,
            tasks=[step_line(step, time_resolution) for step in tasks[agent_id]],
        )
        for agent_id in mission.agents
        if agent_id in tasks
    ]


def best_case_check(
    mission: Mission, alternatives: PlanAlternativesRetries, time_limit: float = 60.0
) -> RetryCheck:
    """Values of the plan without retries (agents' end, fatigue and steps), with the same CP check.

    Uses ``check_solution`` with no retries, so the best and the worst case are computed the
    same way.
    """
    problem = PlanningProblem(mission, alternatives.timeResolution)
    no_retries = ParetoSolution(
        paretoSolutionId=1, QoS=QoS(probabilitySucc=0, cost=0, meetsMinProbability=False), tasksRetries=[]
    )
    return check_solution(problem, plan_of(alternatives), no_retries, time_limit)


def case_outcome(mission: Mission, check: RetryCheck, case: str) -> CaseOutcome:
    """Timespan, lateness and per-agent values of a checked plan."""
    return CaseOutcome(
        case=case,
        timespan_min=rounded(check.timespan),
        lateness_min=round(check.lateness, 1),
        agents=[
            AgentOutcome(
                agent=agent_id,
                agent_type=mission.agents[agent_id].type,
                end_min=round(metrics.end, 1),
                task_attempts=metrics.attempts,
                fatigue=rounded(metrics.fatigue),
                steps=rounded(metrics.steps, 0),
            )
            for agent_id, metrics in check.agents.items()
        ],
    )


def plan_overview(
    mission: Mission, alternatives: PlanAlternativesRetries, best: RetryCheck, worst: RetryCheck
) -> PlanOverview:
    """Schedule of the plan, and the best and worst case outcomes."""
    extra = None
    if best.timespan is not None and worst.timespan is not None:
        extra = round(worst.timespan - best.timespan, 1)
    return PlanOverview(
        schedule=agent_schedules(mission, alternatives.plan, alternatives.timeResolution),
        best_case=case_outcome(mission, best, BEST_CASE),
        worst_case=case_outcome(mission, worst, WORST_CASE),
        extra_time_worst_case_min=extra,
    )


# ----------------------------------------------------------------------
# Retries and quality of service
# ----------------------------------------------------------------------


def retry_facts(solution: CheckedParetoSolution, all_retries: bool = False) -> RetryFacts:
    """Totals and the most retried task runs of the solution.

    Args:
        solution: The checked Pareto solution.
        all_retries: Also list every task run with at least one retry.
    """
    entries = [TaskRetryFact(agent=r.agent, task=r.task, max_retries=r.maxRetry) for r in solution.tasksRetries]
    retried = sorted((e for e in entries if e.max_retries > 0), key=lambda e: (-e.max_retries, e.agent, e.task))
    per_agent: Counter[str] = Counter()
    for entry in entries:
        per_agent[entry.agent] += entry.max_retries
    return RetryFacts(
        total_retries=sum(e.max_retries for e in entries),
        task_runs_with_retries=len(retried),
        task_runs_without_retries=len(entries) - len(retried),
        retries_per_agent=dict(per_agent),
        most_retried_tasks=retried[:MOST_RETRIED_SHOWN],
        all_task_retries=retried if all_retries else [],
    )


def quality_of_service(
    solution: CheckedParetoSolution, min_probability: float, retries: RetryFacts
) -> QualityOfService:
    """Probability of success, expected cost and retries of the solution."""
    return QualityOfService(
        probability_of_success=round(solution.QoS.probabilitySucc, 4),
        probability_of_success_percent=round(100 * solution.QoS.probabilitySucc, 1),
        expected_cost_min=round(solution.QoS.cost, 1),
        min_probability_of_success=min_probability,
        meets_min_probability=solution.QoS.meetsMinProbability,
        retries=retries,
    )


# ----------------------------------------------------------------------
# What to watch
# ----------------------------------------------------------------------


def most_fatigued(best: CaseOutcome, worst: CaseOutcome) -> AgentHighlight | None:
    """The agent with the highest fatigue in the worst case."""
    tracked = [a for a in worst.agents if a.fatigue is not None]
    if not tracked:
        return None
    agent = max(tracked, key=lambda a: a.fatigue or 0.0)
    before = next((a.fatigue for a in best.agents if a.agent == agent.agent), None)
    return AgentHighlight(
        agent=agent.agent, reason="highest fatigue", value_best_case=before, value_worst_case=agent.fatigue
    )


def most_attempts(best: CaseOutcome, worst: CaseOutcome) -> AgentHighlight | None:
    """The agent with the most task attempts in the worst case."""
    if not worst.agents:
        return None
    agent = max(worst.agents, key=lambda a: a.task_attempts)
    before = next((a.task_attempts for a in best.agents if a.agent == agent.agent), None)
    return AgentHighlight(
        agent=agent.agent,
        reason="most task attempts (first attempts plus retries)",
        value_best_case=before,
        value_worst_case=agent.task_attempts,
    )


def last_to_finish(best: CaseOutcome, worst: CaseOutcome) -> AgentHighlight | None:
    """The agent that finishes last in the worst case."""
    if not worst.agents:
        return None
    agent = max(worst.agents, key=lambda a: a.end_min)
    before = next((a.end_min for a in best.agents if a.agent == agent.agent), None)
    return AgentHighlight(
        agent=agent.agent, reason="finishes last (minutes)", value_best_case=before, value_worst_case=agent.end_min
    )


def highlights(overview: PlanOverview, deadline: float) -> Highlights:
    """Agents that stand out and the margin to the deadline in the worst case."""
    best, worst = overview.best_case, overview.worst_case
    margin = None if worst.timespan_min is None else round(deadline - worst.timespan_min, 1)
    return Highlights(
        most_fatigued_agent=most_fatigued(best, worst),
        agent_with_most_attempts=most_attempts(best, worst),
        last_agent_to_finish_worst_case=last_to_finish(best, worst),
        deadline_margin_worst_case_min=margin,
    )


# ----------------------------------------------------------------------
# Pareto front
# ----------------------------------------------------------------------


def front_point(solution: CheckedParetoSolution) -> FrontPoint:
    """One solution of the front in a few numbers."""
    return FrontPoint(
        solution=solution.paretoSolutionId,
        probability_of_success=round(solution.QoS.probabilitySucc, 4),
        expected_cost_min=round(solution.QoS.cost, 1),
        worst_case_timespan_min=rounded(solution.retryCheck.timespan),
        total_retries=solution.retryCheck.totalRetries,
    )


def rank(solution: CheckedParetoSolution, ordered: Sequence[CheckedParetoSolution]) -> int:
    """1-based position of ``solution`` in ``ordered``."""
    return [s.paretoSolutionId for s in ordered].index(solution.paretoSolutionId) + 1


def lowest_cost_meeting_minimum(front: Iterable[CheckedParetoSolution]) -> int | None:
    """Id of the solution with the lowest expected cost among those meeting the minimum probability."""
    feasible = [s for s in front if s.QoS.meetsMinProbability]
    best = min(feasible, key=lambda s: s.QoS.cost, default=None)
    return None if best is None else best.paretoSolutionId


def front_position(alternatives: PlanAlternativesRetries, solution: CheckedParetoSolution) -> FrontPosition:
    """Ranks and differences of ``solution`` against the solutions that passed the CP check.

    The selected solution is counted in the front even if it did not pass the check.
    """
    front = [s for s in alternatives.passed() if s.paretoSolutionId != solution.paretoSolutionId] + [solution]
    by_probability = sorted(front, key=lambda s: (-s.QoS.probabilitySucc, s.QoS.cost))
    by_cost = sorted(front, key=lambda s: (s.QoS.cost, -s.QoS.probabilitySucc))
    cheapest, most_reliable = by_cost[0], by_probability[0]
    extra_cost = solution.QoS.cost - cheapest.QoS.cost
    return FrontPosition(
        solutions_in_front=len(front),
        rank_by_probability=rank(solution, by_probability),
        rank_by_cost=rank(solution, by_cost),
        cheapest_solution=cheapest.paretoSolutionId,
        cost_above_cheapest_percent=round(100 * extra_cost / cheapest.QoS.cost, 1) if cheapest.QoS.cost else 0.0,
        cost_above_cheapest_min=round(extra_cost, 1),
        most_reliable_solution=most_reliable.paretoSolutionId,
        probability_below_most_reliable_points=round(
            100 * (most_reliable.QoS.probabilitySucc - solution.QoS.probabilitySucc), 1
        ),
        lowest_cost_meeting_min_probability=lowest_cost_meeting_minimum(front),
        front=[front_point(s) for s in by_probability],
    )


# ----------------------------------------------------------------------
# Constraints
# ----------------------------------------------------------------------


def done_tasks(plan: Iterable[PlanStepOut]) -> set[str]:
    """Ids of the mission tasks done in the plan (``<task>#<k>`` runs count for ``<task>``)."""
    return {
        str(step.taskId).split(RUN_SEPARATOR, 1)[0] for step in plan if step.name == "dotask" and step.taskId
    }


def unchosen_alternatives(mission: Mission, done: set[str]) -> set[str]:
    """Tasks not done because another task of the same XOR dependency is done."""
    unchosen: set[str] = set()
    for node in mission.task_graph.values():
        if node.dependency_type == "XOR" and any(d in done for d in node.depends_on):
            unchosen.update(d for d in node.depends_on if d in mission.tasks and d not in done)
    return unchosen


def tasks_not_done(mission: Mission, plan: Iterable[PlanStepOut]) -> tuple[list[str], list[str], int]:
    """Required tasks not done, optional tasks not done, and the number of unchosen XOR alternatives."""
    done = done_tasks(plan)
    unchosen = unchosen_alternatives(mission, done)
    missing = [task_id for task_id in mission.tasks if task_id not in done and task_id not in unchosen]
    required = [t for t in missing if mission.tasks[t].is_required]
    optional = [t for t in missing if not mission.tasks[t].is_required]
    return required, optional, len(unchosen)


def constraint_facts(
    mission: Mission, alternatives: PlanAlternativesRetries, solution: CheckedParetoSolution, best: RetryCheck
) -> ConstraintFacts:
    """Probability, tasks not done, lateness and the violations found by the CP check."""
    required, optional, unchosen = tasks_not_done(mission, alternatives.plan)
    check = solution.retryCheck
    violations = [ViolationFact(kind=v.kind, hard=v.hard, tasks=v.tasks, message=v.message) for v in check.violations]
    meets_probability = solution.QoS.meetsMinProbability
    return ConstraintFacts(
        meets_min_probability=meets_probability,
        meets_all_constraints=solution.meetsAllConstraints,
        required_tasks_not_done=required,
        optional_tasks_not_done=optional,
        alternative_tasks_not_chosen=unchosen,
        lateness_best_case_min=round(best.lateness, 1),
        lateness_worst_case_min=round(check.lateness, 1),
        violations=violations,
        any_violation=bool(
            violations or required or not meets_probability or not solution.meetsAllConstraints or check.lateness > 0
        ),
    )


# ----------------------------------------------------------------------
# All together
# ----------------------------------------------------------------------


def build_context(
    mission: Mission,
    alternatives: PlanAlternativesRetries,
    solution_id: int,
    best: RetryCheck,
    include_front: bool = False,
    all_retries: bool = False,
) -> ExplanationContext:
    """Facts about one Pareto solution for the explanation model.

    Args:
        mission: The mission the plan was made for.
        alternatives: The plan and its Pareto solutions checked with their retries.
        solution_id: ``paretoSolutionId`` of the solution to explain.
        best: Values of the plan without retries (``best_case_check``).
        include_front: Add the comparison with the rest of the Pareto front (for AI experts).
        all_retries: List the retries of every task run, not only the most retried ones.

    Raises:
        KeyError: if there is no solution ``solution_id``.
    """
    solution = find_solution(alternatives, solution_id)
    overview = plan_overview(mission, alternatives, best, solution.retryCheck)
    return ExplanationContext(
        solution=solution_id,
        mission=mission_facts(mission),
        plan_overview=overview,
        highlights=highlights(overview, mission.constraints.max_duration),
        quality_of_service=quality_of_service(
            solution, alternatives.minProbability, retry_facts(solution, all_retries)
        ),
        front_position=front_position(alternatives, solution) if include_front else None,
        constraints=constraint_facts(mission, alternatives, solution, best),
    )
