"""Probabilistic model (DTMC) of a deterministic plan where failed tasks can be retried.

Each agent of the plan is a PRISM module whose state walks through the agent's plan actions
in order (``move`` and ``dotask`` lines of the ``SequentialPlan``):

* ``move``: always succeeds, the agent goes to its next action.
* ``dotask``: succeeds with the probability of the attempt; on a failure the agent retries
  the task while its retry counter is below the task's maximum retries, otherwise the agent
  goes to its fail state. The counter is reset to 0 when the task succeeds.

The probability of success of an attempt grows with the retries already done (learning
curve of the agent capability, ``k`` = retries done so far)::

    p(k) = 2 * (1 - p) / (1 + 1 / e^(k * steepness)) + 2 * p - 1      (p(0) = p, p(k) -> 1)

The maximum number of retries of every task run is a variable of the model:

* EvoChecker model (``.pm``): ``evolve int <agent>_maxRetry_<task> [0..number_of_retries]``,
  so that EvoChecker searches for the retry configurations that trade off the probability of
  mission success against the expected time.
* PRISM model (``.prism``): ``const int <agent>_maxRetry_<task>;`` (undefined constants, to
  be set when model checking it with PRISM).

Rewards: ``"time"`` (minutes of every move and every task attempt) and ``"fatigue"``
(fatigue of every task attempt). The mission succeeds when every agent reaches its final
state; it is done when every agent is in its final or fail state.

The model only uses the generic mission data (agents, capabilities and the location graph),
so it works for any domain.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path as FilePath

from arch_plan.core.deterministic.solution import PlanAction
from arch_plan.core.mission_loader import Mission

RUN_SEPARATOR = "#"
"""Separator between a task id and the run number in plan task names (``task#2``)."""

TIME_REWARD = "time"
FATIGUE_REWARD = "fatigue"
SUCCESS_LABEL = "success"
DONE_LABEL = "done"

EVOCHECKER_MODEL_FILE = "retries_evochecker.pm"
EVOCHECKER_PROPERTIES_FILE = "retries_evochecker.props"
PRISM_MODEL_FILE = "retries.prism"
PRISM_PROPERTIES_FILE = "retries.props"


def identifier(text: str) -> str:
    """PRISM identifier made from ``text``: every character other than ``[A-Za-z0-9_]`` -> ``_``."""
    name = re.sub(r"\W", "_", text, flags=re.ASCII)
    return name if name and not name[0].isdigit() else f"_{name}"


def task_of_run(run_id: str) -> str:
    """Task id of a plan task name: ``drone_pick_n_deliver#2`` -> ``drone_pick_n_deliver``."""
    return run_id.split(RUN_SEPARATOR, 1)[0]


def retry_probability(probability: float, steepness: float, retries_done: int) -> float:
    """Probability of success of an attempt after ``retries_done`` failed attempts.

    Same learning curve as the ``p_...`` formulas of the model:
    ``2 * (1 - p) / (1 + 1 / e^(k * steepness)) + 2 * p - 1``.
    """
    return 2 * (1 - probability) / (1 + 1 / math.exp(retries_done * steepness)) + 2 * probability - 1


def number(value: float) -> str:
    """Number written in a PRISM file (up to 6 decimals, no trailing zeros)."""
    return f"{value:.6f}".rstrip("0").rstrip(".") or "0"


@dataclass(frozen=True)
class RetryVariable:
    """Maximum retries of one task run of one agent: a variable of the model."""

    name: str
    """PRISM name, e.g. ``human1_maxRetry_harvest_row01``."""
    agent_id: str
    run_id: str
    """Task name in the plan, e.g. ``drone_pick_n_deliver#2``."""
    task_id: str
    max_retries: int
    """Upper bound of the variable: ``number_of_retries`` of the agent capability."""
    probability: float
    """Probability of success of the first attempt."""
    steepness: float


@dataclass(frozen=True)
class PlanStep:
    """One action of an agent's plan, as one state of the agent's module."""

    index: int
    action: PlanAction
    time: float
    """Minutes of the move, or of one attempt of the task."""
    fatigue: float
    """Fatigue of one attempt of the task (0 for moves)."""
    retry: RetryVariable | None = None
    """Retry variable of a ``dotask`` step (None for moves)."""


class RetryModel:
    """DTMC of a plan with task retries, written as an EvoChecker model or a PRISM model.

    Args:
        mission: The mission the plan was made for.
        actions: The plan actions (``PlanSolution.actions`` or ``parse_plan_text``), any order.

    Raises:
        KeyError: if a plan action names an unknown agent or task, or a task the agent
            cannot perform.
    """

    def __init__(self, mission: Mission, actions: Iterable[PlanAction]) -> None:
        """Group the plan actions per agent (sorted by start time) and build the steps."""
        self.mission = mission
        ordered = sorted(actions, key=lambda a: (a.start, a.end))
        unknown = sorted({a.agent_id for a in ordered} - set(mission.agents))
        if unknown:
            raise KeyError(f"Unknown agents in the plan: {unknown}")
        self.agent_ids: list[str] = [a for a in mission.agents if any(x.agent_id == a for x in ordered)]
        self._names: set[str] = set()
        self.steps: dict[str, list[PlanStep]] = {
            agent_id: self._agent_steps(agent_id, [a for a in ordered if a.agent_id == agent_id])
            for agent_id in self.agent_ids
        }

    # ------------------------------------------------------------------ steps
    def _agent_steps(self, agent_id: str, actions: Sequence[PlanAction]) -> list[PlanStep]:
        """Steps of one agent, in plan order."""
        return [self._step(i, action) for i, action in enumerate(actions)]

    def _step(self, index: int, action: PlanAction) -> PlanStep:
        """Step of a ``move`` (time of the path) or a ``dotask`` (time, fatigue, retries)."""
        agent = self.mission.agents[action.agent_id]
        if action.kind == "move":
            time = self.mission.locations.travel_time(agent, action.start_location, action.end_location)
            return PlanStep(index, action, time, 0.0)
        task_id = task_of_run(action.task or "")
        capability = self.mission.capability(action.agent_id, task_id)
        length = self.mission.route(action.agent_id, action.start_location, action.end_location).length_m
        retry = RetryVariable(
            name=self._unique_name(f"{action.agent_id}_maxRetry_{action.task}"),
            agent_id=action.agent_id,
            run_id=action.task or task_id,
            task_id=task_id,
            max_retries=capability.number_of_retries,
            probability=capability.probability_of_success,
            steepness=capability.steepness,
        )
        return PlanStep(
            index,
            action,
            capability.duration_per_meter * length,
            capability.fatigue_per_meter * length,
            retry,
        )

    def _unique_name(self, text: str) -> str:
        """PRISM identifier for ``text``, with a numeric suffix if already used."""
        base = identifier(text)
        name, k = base, 2
        while name in self._names:
            name, k = f"{base}_{k}", k + 1
        self._names.add(name)
        return name

    def task_steps(self, agent_id: str) -> list[PlanStep]:
        """``dotask`` steps of an agent."""
        return [s for s in self.steps[agent_id] if s.retry is not None]

    def retry_variables(self) -> list[RetryVariable]:
        """Retry variables of every task run in the plan, agents in mission order."""
        return [s.retry for a in self.agent_ids for s in self.task_steps(a) if s.retry is not None]

    def evolvable_variables(self) -> list[RetryVariable]:
        """Retry variables EvoChecker can change (those with ``max_retries`` > 0)."""
        return [v for v in self.retry_variables() if v.max_retries > 0]

    def qos_without_retries(self) -> tuple[float, float]:
        """Probability of mission success and expected time (minutes) when no task is retried.

        The exact values of the two objectives of ``evochecker_properties``, without a model
        checker: every task attempt must succeed, and an agent stops at its first failure, so
        each step's time is paid with the probability that its agent reaches the step.
        """
        success, expected_time = 1.0, 0.0
        for agent_id in self.agent_ids:
            reached = 1.0
            for step in self.steps[agent_id]:
                expected_time += reached * step.time
                if step.retry is not None:
                    reached *= step.retry.probability
            success *= reached
        return success, expected_time

    # ------------------------------------------------------------- names
    @staticmethod
    def state(agent_id: str) -> str:
        """Name of the state variable of an agent's module."""
        return identifier(agent_id)

    @staticmethod
    def retry_counter(agent_id: str) -> str:
        """Name of the retries counter of an agent (retries done on its current task)."""
        return f"{identifier(agent_id)}_retry"

    @staticmethod
    def final_state(agent_id: str) -> str:
        """Name of the constant with the final (success) state of an agent."""
        return f"{identifier(agent_id)}_final"

    @staticmethod
    def fail_state(agent_id: str) -> str:
        """Name of the constant with the fail state of an agent."""
        return f"{identifier(agent_id)}_fail"

    @staticmethod
    def probability_name(variable: RetryVariable) -> str:
        """Name of the formula with the probability of success of the next attempt."""
        return f"p_{variable.name}"

    @staticmethod
    def action_label(agent_id: str, index: int) -> str:
        """Label of the commands of step ``index`` of an agent (used by the rewards)."""
        return f"{identifier(agent_id)}_{index}"

    def max_counter(self, agent_id: str) -> int:
        """Upper bound of an agent's retries counter: its largest ``number_of_retries``."""
        return max((s.retry.max_retries for s in self.task_steps(agent_id) if s.retry), default=0)

    # ------------------------------------------------------------- model text
    def retry_declarations(self, evolvable: bool) -> list[str]:
        """``evolve int`` (EvoChecker) or ``const int`` (PRISM) declarations of the retries."""
        lines = []
        for v in self.retry_variables():
            if v.max_retries == 0:
                lines.append(f"const int {v.name} = 0;")
            elif evolvable:
                lines.append(f"evolve int {v.name} [0..{v.max_retries}];")
            else:
                lines.append(f"const int {v.name};")
        return lines

    def probability_formulas(self) -> list[str]:
        """Learning-curve probability of success of each task run (see the module docstring)."""
        lines = ["const double e = 2.718281828459045;"]
        for v in self.retry_variables():
            k = self.retry_counter(v.agent_id)
            p = number(v.probability)
            lines.append(
                f"formula {self.probability_name(v)} = 2 * (1 - {p}) / (1 + 1 / pow(e, {k} * {number(v.steepness)}))"
                f" + (2 * {p} - 1);"
            )
        return lines

    def state_constants(self) -> list[str]:
        """Final and fail state of every agent."""
        lines = []
        for agent_id in self.agent_ids:
            n = len(self.steps[agent_id])
            lines.append(f"const int {self.final_state(agent_id)} = {n};")
            lines.append(f"const int {self.fail_state(agent_id)} = {n + 1};")
        return lines

    def step_commands(self, agent_id: str, step: PlanStep) -> list[str]:
        """Commands of one step: a move, or a task attempt with retry or fail on failure."""
        s, k = self.state(agent_id), self.retry_counter(agent_id)
        label = self.action_label(agent_id, step.index)
        guard = f"{s}={step.index}"
        if step.retry is None:
            return [f"  [{label}] {guard} -> 1 : ({s}'={step.index + 1});"]
        p = self.probability_name(step.retry)
        success = f"{p} : ({s}'={step.index + 1}) & ({k}'=0)"
        fail = f"(1 - {p}) : ({s}'={self.fail_state(agent_id)}) & ({k}'=0)"
        if step.retry.max_retries == 0:
            return [f"  [{label}] {guard} -> {success} + {fail};"]
        retry = f"(1 - {p}) : ({k}'={k}+1)"
        m = step.retry.name
        return [
            f"  [{label}] {guard} & {k} < {m} -> {success} + {retry};",
            f"  [{label}] {guard} & {k} >= {m} -> {success} + {fail};",
        ]

    def module(self, agent_id: str) -> list[str]:
        """PRISM module of one agent."""
        s, k = self.state(agent_id), self.retry_counter(agent_id)
        lines = [
            f"module {s}_plan",
            f"  {s} : [0..{self.fail_state(agent_id)}] init 0;",
            f"  {k} : [0..{max(self.max_counter(agent_id), 1)}] init 0;",
        ]
        for step in self.steps[agent_id]:
            lines.extend(self.step_commands(agent_id, step))
        lines.append(f"  [] {s}>={self.final_state(agent_id)} -> 1 : true;")
        lines.append("endmodule")
        return lines

    def rewards(self, name: str) -> list[str]:
        """Reward structure ``"time"`` or ``"fatigue"``: paid on every move and task attempt."""
        lines = [f'rewards "{name}"']
        for agent_id in self.agent_ids:
            for step in self.steps[agent_id]:
                value = step.time if name == TIME_REWARD else step.fatigue
                if value > 0:
                    lines.append(f"  [{self.action_label(agent_id, step.index)}] true : {number(value)};")
        lines.append("endrewards")
        return lines

    def labels(self) -> list[str]:
        """Labels ``"success"`` (every agent in its final state) and ``"done"`` (final or fail)."""
        success = " & ".join(f"{self.state(a)}={self.final_state(a)}" for a in self.agent_ids) or "true"
        done = (
            " & ".join(
                f"({self.state(a)}={self.final_state(a)} | {self.state(a)}={self.fail_state(a)})"
                for a in self.agent_ids
            )
            or "true"
        )
        return [f'label "{SUCCESS_LABEL}" = {success};', f'label "{DONE_LABEL}" = {done};']

    def model_text(self, evolvable: bool) -> str:
        """Whole DTMC: EvoChecker template (``evolvable=True``) or PRISM model.

        The EvoChecker template has no labels (EvoChecker reads them from the properties
        file); the PRISM model includes them.
        """
        parts = [
            ["dtmc"],
            [] if evolvable else self.labels(),
            self.retry_declarations(evolvable),
            self.probability_formulas(),
            self.state_constants(),
            *[self.module(a) for a in self.agent_ids],
            self.rewards(TIME_REWARD),
            self.rewards(FATIGUE_REWARD),
        ]
        return "\n\n".join("\n".join(p) for p in parts if p) + "\n"

    def evochecker_properties(self, min_probability: float) -> str:
        """EvoChecker properties: maximise success, minimise expected time, success >= minimum."""
        return "\n".join(
            [
                *self.labels(),
                "",
                "//objective, max",
                f'P=? [ F "{SUCCESS_LABEL}" ]',
                "",
                "//objective, min",
                f'R{{"{TIME_REWARD}"}}=? [ F "{DONE_LABEL}" ]',
                "",
                f"//constraint, min, {number(min_probability)}",
                f'P=? [ F "{SUCCESS_LABEL}" ]',
                "",
            ]
        )

    def prism_properties(self) -> str:
        """PRISM properties: probability of success, expected time and expected fatigue."""
        return "\n".join(
            [
                f'P=? [ F "{SUCCESS_LABEL}" ]',
                f'R{{"{TIME_REWARD}"}}=? [ F "{DONE_LABEL}" ]',
                f'R{{"{FATIGUE_REWARD}"}}=? [ F "{DONE_LABEL}" ]',
                "",
            ]
        )


@dataclass(frozen=True)
class RetryModelFiles:
    """Paths of the model files written for a plan."""

    evochecker_model: FilePath
    evochecker_properties: FilePath
    prism_model: FilePath
    prism_properties: FilePath


def write_model_files(model: RetryModel, output_dir: str | FilePath, min_probability: float) -> RetryModelFiles:
    """Write the EvoChecker model and properties, and the PRISM model and properties.

    Args:
        model: The retry model of the plan.
        output_dir: Folder of the files (created if needed).
        min_probability: Minimum probability of mission success (EvoChecker constraint).
    """
    folder = FilePath(output_dir)
    folder.mkdir(parents=True, exist_ok=True)
    files = RetryModelFiles(
        evochecker_model=folder / EVOCHECKER_MODEL_FILE,
        evochecker_properties=folder / EVOCHECKER_PROPERTIES_FILE,
        prism_model=folder / PRISM_MODEL_FILE,
        prism_properties=folder / PRISM_PROPERTIES_FILE,
    )
    files.evochecker_model.write_text(model.model_text(evolvable=True), encoding="utf-8")
    files.evochecker_properties.write_text(model.evochecker_properties(min_probability), encoding="utf-8")
    files.prism_model.write_text(model.model_text(evolvable=False), encoding="utf-8")
    files.prism_properties.write_text(model.prism_properties(), encoding="utf-8")
    return files
