"""Alternative task plans with retries: EvoChecker results combined with the plan in one JSON.

EvoChecker writes two files per run:

* Pareto front (``*_Front``): a header with the two objectives, then one line per solution
  with the probability of mission success and the expected time (minutes)::

      P=? [ F "success" ]	R{"time"}=? [ F "done" ]
      0.965	10.337

* Pareto set (``*_Set``): a header with the names of the retry variables, then (after a
  blank line) the values of the variables of each solution, in the same order as the front.

``combine_alternatives`` merges them with the plan into a ``PlanAlternatives`` that is saved
as a single JSON (same layout as ``generate_combined_json`` of the previous code)::

    {"plan": [...], "pareto": [{"paretoSolutionId": 1, "QoS": {...}, "tasksRetries": [...]}]}
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path as FilePath

from pydantic import BaseModel, ConfigDict, Field

from arch_plan.core.deterministic.solution import PlanAction
from arch_plan.core.uncertainty.model import RetryVariable

ALTERNATIVES_FILE = "plan_alternatives.json"


class AlternativesModel(BaseModel):
    """Base of the output JSON models: strict fields, serialised with the JSON key names."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class PlanStepOut(AlternativesModel):
    """One plan action in the output JSON."""

    name: str = Field(description='"move" or "dotask".')
    agent: str
    initialLocation: str
    endLocation: str
    taskId: str | None = None
    start: int = Field(description="Start time in plan time units.")
    end: int = Field(description="End time in plan time units.")

    @classmethod
    def from_action(cls, action: PlanAction) -> PlanStepOut:
        """Output step of a plan action."""
        return cls(
            name=action.kind,
            agent=action.agent_id,
            initialLocation=action.start_location,
            endLocation=action.end_location,
            taskId=action.task,
            start=action.start,
            end=action.end,
        )


class QoS(AlternativesModel):
    """Quality of service of one alternative."""

    probabilitySucc: float = Field(ge=0, le=1, description="Probability of mission success.")
    cost: float = Field(ge=0, description="Expected time of all moves and task attempts (minutes).")
    meetsMinProbability: bool = Field(description="probabilitySucc >= mission_probability_of_success.")


class TaskRetry(AlternativesModel):
    """Maximum retries of one task run in one alternative."""

    maxRetry: int = Field(ge=0, description="Retries allowed after the first failed attempt.")
    agent: str
    task: str = Field(description="Task name in the plan (task id, with #k for repeated runs).")
    variable: str = Field(description="Name of the variable in the EvoChecker / PRISM model.")


class ParetoSolution(AlternativesModel):
    """One alternative: a retry configuration of the plan and its quality of service."""

    paretoSolutionId: int = Field(ge=1)
    QoS: QoS
    tasksRetries: list[TaskRetry]


class PlanAlternatives(AlternativesModel):
    """The plan and its alternatives (Pareto optimal retry configurations)."""

    plan: list[PlanStepOut]
    pareto: list[ParetoSolution]
    minProbability: float = Field(ge=0, le=1, description="mission_probability_of_success.")

    def write(self, file_path: str | FilePath) -> FilePath:
        """Save the JSON to ``file_path`` (folders are created) and return the path."""
        target = FilePath(file_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.model_dump_json(indent=4), encoding="utf-8")
        return target

    def best(self) -> ParetoSolution | None:
        """Alternative with the lowest cost among those meeting the minimum probability."""
        feasible = [s for s in self.pareto if s.QoS.meetsMinProbability]
        return min(feasible, key=lambda s: s.QoS.cost, default=None)


def _data_lines(file_path: str | FilePath) -> tuple[str, list[str]]:
    """Header and non-blank data lines of an EvoChecker output file."""
    lines = FilePath(file_path).read_text(encoding="utf-8").splitlines()
    if not lines:
        raise ValueError(f"Empty EvoChecker file: {file_path}")
    return lines[0], [line for line in lines[1:] if line.strip()]


def parse_pareto_front(file_path: str | FilePath) -> list[tuple[float, float]]:
    """(probability of success, expected time) of every solution of a ``*_Front`` file.

    Raises:
        ValueError: if a data line does not hold two numbers.
    """
    _, lines = _data_lines(file_path)
    points = []
    for line in lines:
        values = line.split()
        if len(values) != 2:
            raise ValueError(f"Expected 2 values in Pareto front line: '{line}'")
        points.append((float(values[0]), float(values[1])))
    return points


def parse_pareto_set(file_path: str | FilePath) -> tuple[list[str], list[list[int]]]:
    """Variable names and the values of every solution of a ``*_Set`` file.

    Raises:
        ValueError: if a solution does not have one value per variable.
    """
    header, lines = _data_lines(file_path)
    names = header.split()
    rows = [[int(value) for value in line.split()] for line in lines]
    for row in rows:
        if len(row) != len(names):
            raise ValueError(f"Expected {len(names)} values in Pareto set line, got {row}")
    return names, rows


def task_retries(
    variables: Sequence[RetryVariable], names: Sequence[str], values: Sequence[int]
) -> list[TaskRetry]:
    """Retries of every task run of the plan for one solution.

    Variables EvoChecker did not change (``max_retries`` = 0) get 0.

    Raises:
        KeyError: if a name in the Pareto set is not a variable of the model.
    """
    chosen = dict(zip(names, values, strict=True))
    known = {v.name for v in variables}
    unknown = set(chosen) - known
    if unknown:
        raise KeyError(f"Unknown variables in Pareto set: {sorted(unknown)}")
    return [
        TaskRetry(maxRetry=chosen.get(v.name, 0), agent=v.agent_id, task=v.run_id, variable=v.name)
        for v in variables
    ]


def combine_alternatives(
    actions: Iterable[PlanAction],
    variables: Sequence[RetryVariable],
    front: Sequence[tuple[float, float]],
    names: Sequence[str],
    rows: Sequence[Sequence[int]],
    min_probability: float,
) -> PlanAlternatives:
    """Plan and Pareto solutions in one ``PlanAlternatives``.

    Repeated solutions (same retries) are kept once. Solutions are sorted by decreasing
    probability of success, then by increasing cost.

    Raises:
        ValueError: if the front and the set do not have the same number of solutions.
    """
    if len(front) != len(rows):
        raise ValueError(f"Pareto front has {len(front)} solutions but Pareto set has {len(rows)}")
    unique: dict[tuple[int, ...], tuple[float, float]] = {}
    for point, row in zip(front, rows, strict=True):
        unique.setdefault(tuple(row), point)
    ordered = sorted(unique.items(), key=lambda item: (-item[1][0], item[1][1]))
    pareto = [
        ParetoSolution(
            paretoSolutionId=i,
            QoS=QoS(
                probabilitySucc=min(max(probability, 0.0), 1.0),
                cost=max(cost, 0.0),
                meetsMinProbability=probability >= min_probability,
            ),
            tasksRetries=task_retries(variables, names, row),
        )
        for i, (row, (probability, cost)) in enumerate(ordered, start=1)
    ]
    plan = [PlanStepOut.from_action(a) for a in sorted(actions, key=lambda a: (a.start, a.agent_id, a.end))]
    return PlanAlternatives(plan=plan, pareto=pareto, minProbability=min_probability)


def read_alternatives(
    actions: Iterable[PlanAction],
    variables: Sequence[RetryVariable],
    front_file: str | FilePath,
    set_file: str | FilePath,
    min_probability: float,
) -> PlanAlternatives:
    """``combine_alternatives`` from the EvoChecker ``*_Front`` and ``*_Set`` files."""
    names, rows = parse_pareto_set(set_file)
    return combine_alternatives(
        actions, variables, parse_pareto_front(front_file), names, rows, min_probability
    )


def load_alternatives(file_path: str | FilePath) -> PlanAlternatives:
    """Read and validate a saved alternatives JSON."""
    return PlanAlternatives.model_validate_json(FilePath(file_path).read_text(encoding="utf-8"))
