"""Gantt charts of a plan before and after its retries are added (matplotlib).

Tasks are blue, retries orange, moves grey; task runs with a violation are outlined in red,
and ``max_duration`` is a dashed red line. matplotlib is only needed by this module
(``pip install -e .[notebook]``).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from arch_plan.core.deterministic.solution import PlanAction
from arch_plan.core.postprocessing_retries.retries import RETRY_SEPARATOR, action_of_step, is_retry
from arch_plan.core.postprocessing_retries.schemas import CheckedParetoSolution

if TYPE_CHECKING:
    from matplotlib.axes import Axes
    from matplotlib.figure import Figure

COLOR_TASK = "#2a78d6"
COLOR_RETRY = "#eb6834"
COLOR_MOVE = "#c3c2b7"
COLOR_VIOLATION = "#d03b3b"


def agents_of(actions: Sequence[PlanAction]) -> list[str]:
    """Agents of a plan, in order of first appearance."""
    return list(dict.fromkeys(a.agent_id for a in actions))


def run_of(task_name: str | None) -> str:
    """Task run of an attempt: ``harvest_row05#retry2`` -> ``harvest_row05``."""
    return (task_name or "").split(RETRY_SEPARATOR, 1)[0]


def action_color(action: PlanAction) -> str:
    """Bar colour: move, task (first attempt) or retry."""
    if action.kind == "move":
        return COLOR_MOVE
    return COLOR_RETRY if is_retry(action.task) else COLOR_TASK


def verdict_text(solution: CheckedParetoSolution) -> str:
    """Outcome of the check in words, e.g. ``3 violations`` or ``meets all constraints (2 soft violations)``."""
    violations = solution.retryCheck.violations
    hard = sum(v.hard for v in violations)
    soft = len(violations) - hard
    if solution.meetsAllConstraints:
        return "meets all constraints" + (f" ({soft} soft violation{'s' * (soft != 1)})" if soft else "")
    return f"{hard} violation{'s' * (hard != 1)}" if hard else "no schedule found"


def draw_plan(
    ax: Axes,
    actions: Sequence[PlanAction],
    agents: Sequence[str],
    title: str,
    time_resolution: int = 60,
    max_duration: float | None = None,
    violating_runs: frozenset[str] = frozenset(),
) -> None:
    """Draw one plan as a Gantt chart on ``ax``, one row per agent, time in minutes."""
    rows = {agent: k for k, agent in enumerate(agents)}
    for action in actions:
        start, width = action.start / time_resolution, (action.end - action.start) / time_resolution
        height = 0.25 if action.kind == "move" else 0.6
        violated = action.kind == "dotask" and run_of(action.task) in violating_runs
        ax.barh(
            rows[action.agent_id],
            width,
            left=start,
            height=height,
            color=action_color(action),
            edgecolor=COLOR_VIOLATION if violated else "white",
            linewidth=1.5 if violated else 0.5,
        )
    if max_duration is not None:
        ax.axvline(max_duration, color=COLOR_VIOLATION, linestyle="--", linewidth=1.2)
    ax.set_yticks(range(len(agents)), labels=list(agents))
    ax.invert_yaxis()
    ax.set_xlabel("time (min)")
    ax.set_title(title, loc="left")
    ax.grid(axis="x", alpha=0.3)


def plot_retry_comparison(
    original: Sequence[PlanAction], solution: CheckedParetoSolution, time_resolution: int = 60
) -> Figure:
    """Two Gantt charts with a shared time axis: the plan, and the plan with the solution's retries."""
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch

    check = solution.retryCheck
    with_retries = [action_of_step(s) for s in check.plan]
    agents = agents_of([*original, *with_retries])
    violating = frozenset(t for v in check.violations for t in v.tasks)
    figure, (top, bottom) = plt.subplots(2, 1, sharex=True, figsize=(12, 1.2 + 1.1 * len(agents)))
    draw_plan(top, original, agents, "Plan without retries", time_resolution, check.maxDuration)
    verdict = verdict_text(solution)
    draw_plan(
        bottom,
        with_retries,
        agents,
        f"Solution #{solution.paretoSolutionId} with {check.totalRetries} retries: {verdict}",
        time_resolution,
        check.maxDuration,
        violating,
    )
    legend = [
        Patch(color=COLOR_TASK, label="task"),
        Patch(color=COLOR_RETRY, label="retry"),
        Patch(color=COLOR_MOVE, label="move"),
        Patch(facecolor="white", edgecolor=COLOR_VIOLATION, label="violation"),
    ]
    figure.legend(handles=legend, loc="upper right", ncols=4, frameon=False)
    figure.tight_layout(rect=(0, 0, 1, 0.95))
    return figure
