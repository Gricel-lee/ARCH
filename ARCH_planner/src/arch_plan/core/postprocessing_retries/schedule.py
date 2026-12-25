"""Read the plan with retries, the agent metrics and the violations from a solved ``RetryCPModel``.

In the plan, every attempt of a task run is one ``dotask`` action: the first attempt keeps
the run's name, retry k is named ``<run>#retry<k>``. Retries are done in place: a retry
starts and ends at the location where the previous attempt ended.

Fatigue and task time count every attempt (as the EvoChecker model does); steps and height
change count the routes once, since retries are done in place.
"""

from __future__ import annotations

import re
from typing import Any

from cpmpy.transformations.get_variables import get_variables

from arch_plan.core.deterministic.solution import PlanAction, move_actions
from arch_plan.core.postprocessing_retries.model import PlannedVisit, RetryCPModel, SoftConstraint
from arch_plan.core.postprocessing_retries.retries import retry_label
from arch_plan.core.postprocessing_retries.schemas import AgentRetryMetrics, ConstraintViolation

_RUN_IN_NAME = re.compile(r"^(?:start|finish|end|done)\[(.+)\]$")
"""Variable names that hold a task run (or task) id, e.g. ``start[harvest_row05]``."""
_VISIT_IN_NAME = re.compile(r"^visited\[[^,]+,(.+)\[[^\[\]]*->[^\[\]]*\]\]$")
"""``visited[<agent>,<run>[<entry>-><exit>]]``."""

SOFT_MESSAGES: dict[str, str] = {
    "dependencies": "a task starts before a task it depends on ends (task_graph)",
    "predecessor_start": "a task does not start where its predecessor ended",
    "item_stock": "a task consumes items before they are produced at its start location",
    "no_shared_paths": "two agents use the same path at the same time",
}


def value(expression: Any) -> int:
    """Integer value of a solved cpmpy expression or of a constant."""
    return int(expression) if isinstance(expression, int) else int(expression.value())


# ----------------------------------------------------------------------
# Plan with retries
# ----------------------------------------------------------------------


def attempt_actions(model: RetryCPModel, planned: PlannedVisit) -> list[PlanAction]:
    """One ``dotask`` per attempt of a task run: the first attempt, then each retry in place."""
    visit, run_id = planned.visit, planned.visit.run_id or ""
    start, attempt_time = value(model.base.run_start[run_id]), model.attempt_time(visit)
    actions = [
        PlanAction("dotask", visit.agent_id, visit.entry, visit.exit, start, start + attempt_time, run_id)
    ]
    for k in range(1, model.attempts(run_id)):
        begin = start + k * attempt_time
        actions.append(
            PlanAction(
                "dotask",
                visit.agent_id,
                visit.exit,
                visit.exit,
                begin,
                begin + attempt_time,
                retry_label(run_id, k),
            )
        )
    return actions


def agent_plan(model: RetryCPModel, agent_id: str) -> list[PlanAction]:
    """Moves and task attempts of one agent, in time order."""
    actions: list[PlanAction] = []
    location = model.problem.mission.agents[agent_id].initial_location
    departure = model.problem.available_at(agent_id)
    for planned in model.planned.get(agent_id, []):
        visit = planned.visit
        actions.extend(move_actions(model.base, agent_id, location, visit.entry, departure))
        actions.extend(attempt_actions(model, planned))
        location, departure = visit.exit, value(model.base.run_finish[visit.run_id])
    return actions


def plan_with_retries(model: RetryCPModel) -> list[PlanAction]:
    """Every agent's moves and task attempts, sorted by start time."""
    actions = [a for agent_id in model.base.agent_ids for a in agent_plan(model, agent_id)]
    return sorted(actions, key=lambda a: (a.start, a.agent_id, a.end))


# ----------------------------------------------------------------------
# Metrics
# ----------------------------------------------------------------------


def agent_fatigue(model: RetryCPModel, agent_id: str) -> float:
    """init_fatigue + fatigue_function_per_agent, with the fatigue and time of every attempt."""
    base, scale = model.base, model.base.scale
    planned = model.planned.get(agent_id, [])
    values = {
        "fatigue": sum(model.attempts(p.visit.run_id) * model.problem.task_fatigue(p.visit) for p in planned),
        "steps": value(base.agent_steps(agent_id)),
        "altitude_travelled": value(base.agent_height(agent_id)),
        "duration": sum(model.attempts(p.visit.run_id) * model.attempt_time(p.visit) for p in planned),
    }
    function = model.problem.mission.functions.fatigue_function_per_agent
    initial = (model.problem.mission.agents[agent_id].init_fatigue or 0) * scale
    return (initial + function.evaluate(values)) / scale


def agent_end(model: RetryCPModel, agent_id: str) -> int:
    """Time units at which the agent's last task run (with its retries) ends; 0 without tasks."""
    return max(
        (value(model.base.run_finish[p.visit.run_id]) for p in model.planned.get(agent_id, [])), default=0
    )


def agent_metrics(model: RetryCPModel, agent_id: str) -> AgentRetryMetrics:
    """End time, attempts, fatigue and steps of one agent."""
    base, scale = model.base, model.base.scale
    planned = model.planned.get(agent_id, [])
    return AgentRetryMetrics(
        end=agent_end(model, agent_id) / scale,
        attempts=sum(model.attempts(p.visit.run_id) for p in planned),
        fatigue=agent_fatigue(model, agent_id) if agent_id in base.fatigue_agents() else None,
        steps=value(base.agent_total_steps(agent_id)) / scale if agent_id in base.steps_agents() else None,
    )


# ----------------------------------------------------------------------
# Violations
# ----------------------------------------------------------------------


def tasks_in(constraint: Any) -> list[str]:
    """Task runs (or tasks) whose variables appear in a constraint, sorted."""
    names = set()
    for variable in get_variables(constraint):
        match = _RUN_IN_NAME.match(variable.name) or _VISIT_IN_NAME.match(variable.name)
        if match:
            names.add(match.group(1))
    return sorted(names)


def soft_violation(soft: SoftConstraint) -> ConstraintViolation:
    """The violation of a soft constraint whose flag is 0."""
    return ConstraintViolation(
        kind=soft.family, tasks=tasks_in(soft.constraint), message=SOFT_MESSAGES[soft.family]
    )


def deadline_violation(model: RetryCPModel, run_id: str) -> ConstraintViolation:
    """The violation of a task run that ends after max_duration."""
    scale = model.base.scale
    constraints = model.problem.mission.constraints
    end = value(model.base.run_finish[run_id]) / scale
    return ConstraintViolation(
        kind="deadline",
        tasks=[run_id],
        message=f"ends at {end:.2f} min, after max_duration = {constraints.max_duration:g} min "
        f"(deadline_formulation: {constraints.deadline_formulation})",
        hard=constraints.deadline_formulation == "hard",
    )


def violations(model: RetryCPModel) -> list[ConstraintViolation]:
    """Soft constraints that do not hold, then task runs that end after max_duration."""
    found = [soft_violation(s) for s in model.soft if not value(s.holds)]
    found += [deadline_violation(model, r) for r, late in model.late.items() if value(late)]
    return found
