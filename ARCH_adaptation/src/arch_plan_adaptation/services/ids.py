"""Problem IDs, run IDs and the file names built from them.

A problem ID is a random 12-digit number made once per planning problem. Run ``k`` of a
problem has the run ID ``<problem_id>_<k>``; the initial run (``k = 0``) is the problem ID itself.
Mission JSON files, all in ``<data dir>/<problem_id>/``:

* initial problem, run ``908288123456``: ``908288123456_planning_problem.json``
* 1st adaptation, run ``908288123456_1``: ``908288123456_1_planning_problem_t120.json``
* 2nd adaptation, run ``908288123456_2``: ``908288123456_2_planning_problem_t300.json``

The planner saves its outputs in ``output_<json name>/`` next to each JSON, so every run
has its own output folder.
"""

from __future__ import annotations

import re
from uuid import uuid4

PROBLEM_ID_DIGITS: int = 12
"""Number of digits of a problem ID."""

PROBLEM_ID_PATTERN: str = r"^\d{12}$"
"""Regular expression of a valid problem ID."""

RUN_ID_PATTERN: str = r"^\d{12}(_\d+)?$"
"""Regular expression of a valid run ID."""


def new_problem_id() -> str:
    """A random problem ID: the first 12 digits of a random UUID4 integer."""
    return str(uuid4().int)[:PROBLEM_ID_DIGITS]


def run_id(problem_id: str, index: int) -> str:
    """Run ID of run ``index`` of a problem: the problem ID for ``index = 0``, else ``<problem_id>_<index>``."""
    if index < 0:
        raise ValueError(f"Run index must be >= 0, got {index}")
    return problem_id if index == 0 else f"{problem_id}_{index}"


def problem_of(run: str) -> str:
    """Problem ID of a run ID."""
    if not re.match(RUN_ID_PATTERN, run):
        raise ValueError(f"Not a run ID: '{run}'")
    return run.split("_", 1)[0]


def format_time(time_of_change: float) -> str:
    """Time of change as written in file names: ``120`` or ``120.5`` (no trailing zeros)."""
    return f"{time_of_change:g}"


def mission_file_name(run: str, json_stem: str, time_of_change: float | None = None) -> str:
    """File name of the mission JSON of a run.

    Args:
        run: Run ID.
        json_stem: Name of the original JSON, without ``.json`` (e.g. ``planning_problem``).
        time_of_change: Time of the change that made this run (None for the initial run).
    """
    if time_of_change is None:
        return f"{run}_{json_stem}.json"
    return f"{run}_{json_stem}_t{format_time(time_of_change)}.json"


def output_dir_name(mission_file: str) -> str:
    """Folder where the planner saves the outputs of a mission JSON: ``output_<json name>``."""
    return f"output_{mission_file.removesuffix('.json')}"
