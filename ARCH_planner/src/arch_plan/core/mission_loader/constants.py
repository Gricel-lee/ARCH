"""Constants and vocabularies shared by the mission modules."""

from __future__ import annotations

from typing import Literal

DependencyType = Literal["AND", "XOR"]
RequiredType = Literal["hard", "soft"]
"""``hard``: the task must be done; ``soft``: the planner may leave it out."""

DeadlineFormulation = Literal["hard", "soft"]
"""``hard``: the mission must end by ``max_duration``; ``soft``: it may end later, and the
time past ``max_duration`` (``lateness``) is penalised in the objective."""

FATIGUE_VARIABLES: frozenset[str] = frozenset(
    {"fatigue", "steps", "altitude_travelled", "duration"}
)
"""Variables allowed in ``functions.fatigue_function_per_agent``."""

OBJECTIVE_VARIABLES: frozenset[str] = frozenset(
    {
        "timespan",
        "total_timespan",
        "avr_fatigue",
        "avr_steps",
        "max_fatigue",
        "max_steps",
        "total_fatigue",
        "total_steps",
        "lateness",
    }
)
"""Variables allowed in ``functions.objective_deterministic_planning``.

* ``timespan``: time at which the last task of the mission finishes.
* ``total_timespan``: sum over agents of the time each agent finishes its last task.
* ``avr_fatigue`` / ``max_fatigue`` / ``total_fatigue``: average, maximum and sum of the
  fatigue of the agents that track fatigue.
* ``avr_steps`` / ``max_steps`` / ``total_steps``: same for the steps of the agents that
  track steps.
* ``lateness``: minutes the timespan goes past ``max_duration`` (0 if it does not). Always
  0 with a hard deadline; required in the objective with a soft deadline.
"""
