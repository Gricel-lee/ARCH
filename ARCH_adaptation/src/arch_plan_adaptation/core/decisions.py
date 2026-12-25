"""Choose how to adapt to a change (C1 to C4): no adaptation, A1, A2 or A3.

The Pareto front is kept as the set of retry budgets that are still verified: no solution is
chosen. The plan (agents, order, times) is shared by every solution.

* **none**: the change removes no Pareto solution and does not change the plan.
* **A1**: the change removes some Pareto solutions, but not all, or retimes the plan without
  a solver (right-shift after a task failure).
* **A2**: same agents and task order; EvoChecker is run again on the remaining part of the plan.
* **A3**: the remaining tasks are planned again.

One function per change:

* C1, a task failed: A1 if a solution still complies and the right-shift is valid, else A3.
* C2, new minimum probability of mission success: filter the front (none, A1, or A3 if empty).
* C3, new minimum assignment probability: none, or A3 if a task left is assigned to an agent
  below it.
* C4, new probability of an agent for a task: none if the task is not left to that agent or
  the probability rose; A3 if it fell below the minimum assignment probability; else A2.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any, Literal

from arch_plan_adaptation.core.pareto_front import Front, compliant
from arch_plan_adaptation.core.plan_check import broken_constraints
from arch_plan_adaptation.core.plan_shift import ShiftedPlan, shift_plan
from arch_plan_adaptation.core.plan_split import PlanSplit
from arch_plan_adaptation.core.plan_text import PlanAction, units_to_minutes
from arch_plan_adaptation.core.remaining_mission import capability
from arch_plan_adaptation.trigger import ChangeEvent, ChangeType

Adaptation = Literal["none", "A1", "A2", "A3"]
"""How a change is adapted to (see the module docstring)."""

Mission = dict[str, Any]


@dataclass(frozen=True)
class Situation:
    """Everything known when a change happens."""

    change: ChangeEvent
    mission: Mission
    """The mission JSON of the run being executed (before the change)."""
    mission_plan: list[PlanAction]
    """The plan of ``mission`` being executed."""
    split: PlanSplit
    """``mission_plan``, split at the time of the change."""
    failures: Counter[str]
    """Failures per task since the Pareto front in use was made (a new failure included)."""
    front: Front | None
    """The Pareto front in use (None if there is none)."""

    @property
    def min_probability(self) -> float:
        """Minimum probability of mission success of the mission (before the change)."""
        return self.mission.get("constraints", {}).get("mission_probability_of_success", 0.0)

    @property
    def min_assignment(self) -> float:
        """Minimum assignment probability of the mission (before the change)."""
        return self.mission.get("constraints", {}).get("min_assignment_probability", 0.0)


@dataclass(frozen=True)
class Decision:
    """How to adapt to a change, and why."""

    adaptation: Adaptation
    reason: str
    shifted: ShiftedPlan | None = None
    """The right-shifted plan (only for A1 after a task failure)."""
    min_probability: float | None = None
    """Minimum probability of success the kept Pareto solutions reach (only for C2)."""


def decide(situation: Situation) -> Decision:
    """The adaptation to a change.

    Raises:
        ValueError: for C4, if the agent or the task does not exist, or the agent cannot do the task.
    """
    change = situation.change
    match change.change_type:
        case ChangeType.TASK_FAILURE:
            return decide_c1(situation)
        case ChangeType.MIN_SUCCESS_PROBABILITY:
            assert change.new_mission_probability_of_success is not None
            return decide_c2(situation, change.new_mission_probability_of_success)
        case ChangeType.MIN_ASSIGNMENT_PROBABILITY:
            assert change.new_min_assignment_probability is not None
            return decide_c3(situation, change.new_min_assignment_probability)
        case ChangeType.AGENT_TASK_PROBABILITY:
            assert change.agent and change.task and change.new_probability_of_success is not None
            return decide_c4(situation, change.agent, change.task, change.new_probability_of_success)
        case _:
            raise ValueError(f"Unsupported change type: {change.change_type!r}")


def decide_c1(situation: Situation) -> Decision:
    """C1, a task failed: A1 if a Pareto solution still complies and the right-shift is valid, else A3."""
    if situation.front is None:
        return Decision("A3", "there is no Pareto front")
    if not compliant(situation.front, situation.failures, situation.min_probability):
        return Decision("A3", f"no Pareto solution allows the failures so far ({_counts(situation.failures)})")
    shifted = shift_plan(situation.mission, situation.mission_plan, situation.split)
    broken = broken_constraints(situation.mission, situation.mission_plan, shifted.actions)
    if broken:
        return Decision("A3", f"the right-shift ({_delays(shifted)}) is not valid: {_first_ones(broken)}")
    return Decision("A1", f"right-shift is valid: {_delays(shifted)}", shifted)


def decide_c2(situation: Situation, new_probability: float) -> Decision:
    """C2, new minimum probability of mission success: keep the Pareto solutions that reach it."""
    old = situation.min_probability
    if situation.front is None:
        if new_probability <= old:
            return Decision("none", f"the target fell from {old:g} to {new_probability:g}, and there is no Pareto front")
        return Decision("A3", f"the target rose from {old:g} to {new_probability:g}, and there is no Pareto front")
    before = compliant(situation.front, situation.failures, old)
    after = compliant(situation.front, situation.failures, new_probability)
    if not after:
        return Decision("A3", f"no Pareto solution reaches {new_probability:g}")
    removed = len([s for s in before if s not in after])
    if removed == 0:
        return Decision(
            "none", f"no Pareto solution is removed: {len(after)} reach {new_probability:g}", min_probability=new_probability
        )
    return Decision(
        "A1", f"{len(after)} of {len(before)} Pareto solutions reach {new_probability:g}", min_probability=new_probability
    )


def decide_c3(situation: Situation, new_minimum: float) -> Decision:
    """C3, new minimum assignment probability: A3 if a task left is assigned to an agent below it."""
    below = [
        f"{run.agent_id} for {run.task} ({probability:g})"
        for run in situation.split.remaining
        if (probability := _probability(situation.mission, run)) < new_minimum
    ]
    if below:
        return Decision("A3", f"below the new minimum assignment probability {new_minimum:g}: {_first_ones(below)}")
    return Decision("none", f"every task left is assigned to an agent with a probability of at least {new_minimum:g}")


def decide_c4(situation: Situation, agent: str, task: str, new_probability: float) -> Decision:
    """C4, new probability of ``agent`` for ``task``.

    * none: the task is not left to do by that agent, or the probability did not fall (the
      Pareto front probabilities are then lower bounds);
    * A3: it fell below the minimum assignment probability;
    * A2: it fell, but not below the minimum assignment probability.

    Raises:
        ValueError: if the agent or the task does not exist, or the agent cannot do the task.
    """
    old = capability(situation.mission, agent, task).get("probability_of_success", 0.0)
    if not [run for run in situation.split.remaining if run.agent_id == agent and run.task_id == task]:
        return Decision("none", f"{agent} has no run of {task} left to do")
    if new_probability >= old:
        return Decision(
            "none",
            f"the Pareto front probabilities are lower bounds: the probability of ({agent}, {task}) "
            f"rose from {old:g} to {new_probability:g}",
        )
    if new_probability < situation.min_assignment:
        return Decision(
            "A3", f"{agent} for {task}: {new_probability:g} is below the minimum assignment probability "
            f"{situation.min_assignment:g}"
        )
    return Decision(
        "A2", f"the probability of ({agent}, {task}) fell from {old:g} to {new_probability:g}: new Pareto front"
    )


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------


def _probability(mission: Mission, run: PlanAction) -> float:
    """Probability of success of the run's agent for its task."""
    return capability(mission, run.agent_id, run.task_id or "").get("probability_of_success", 0.0)


def _delays(shifted: ShiftedPlan) -> str:
    """Delay of every agent with a new plan, in words: ``human1 +7.4 min, drone1 +2.0 min``."""
    return ", ".join(f"{a} +{units_to_minutes(shifted.delays[a]):.1f} min" for a in shifted.agents_with_new_plan)


def _first_ones(sentences: list[str], shown: int = 3) -> str:
    """The first sentences, and how many are left out."""
    left_out = len(sentences) - shown
    return "; ".join(sentences[:shown]) + (f"; and {left_out} more" if left_out > 0 else "")


def _counts(failures: Counter[str]) -> str:
    """Failures per task in words: ``harvest_row07: 2``."""
    return ", ".join(f"{task_id}: {count}" for task_id, count in sorted(failures.items()))
