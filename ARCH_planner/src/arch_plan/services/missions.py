"""Check planning problem JSON documents and report every problem found.

``check_mission_text`` and ``check_mission_data`` never raise for a bad mission: they
return a ``MissionCheck`` listing the issues, each with the JSON location it refers to
(e.g. ``tasks[3].start_location``), so an editor can show what to fix.

Checks run in the same order as ``load_mission``:

1. the text must be JSON (an object);
2. the fields must match the pydantic classes of ``MissionSpec``; all field errors are
   reported together;
3. references between fields (unknown locations, task types, ...) are checked once all
   fields are valid; the first inconsistency found is reported;
4. the expanded mission must be consistent (e.g. each task reachable by some agent).

Warnings (``severity="warning"``) do not stop planning: unused locations, task types
without tasks, agents that cannot do any task.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from arch_plan.core.mission_loader import Mission, MissionValidationError, parse_mission

JsonLocation = list[str | int]
"""Keys and list indices from the top of the JSON document down to a value."""


class MissionIssue(BaseModel):
    """One problem of a mission document."""

    severity: Literal["error", "warning"] = "error"
    location: JsonLocation = Field(default_factory=list)
    """Where the problem is; empty when it concerns the whole mission."""
    path: str = ""
    """``location`` as readable text, e.g. ``tasks[3] (harvest_row01).start_location``."""
    message: str


class MissionCheck(BaseModel):
    """Result of checking a mission document."""

    valid: bool
    """True if the mission loads (warnings allowed) and can be planned."""
    stage: Literal["json", "fields", "mission", "ok"]
    """Last stage reached: ``json`` (not JSON), ``fields`` (schema or references),
    ``mission`` (inconsistent expanded mission) or ``ok``."""
    issues: list[MissionIssue] = Field(default_factory=list)
    counts: dict[str, int] = Field(default_factory=dict)
    """Number of entries per top-level list (locations, paths, tasks, ...)."""

    @property
    def errors(self) -> list[MissionIssue]:
        """Issues with severity ``error``."""
        return [i for i in self.issues if i.severity == "error"]


class InvalidMissionError(ValueError):
    """Raised by services that need a valid mission; carries the full check."""

    def __init__(self, check: MissionCheck) -> None:
        """Keep ``check`` and use its first error as the message."""
        first = check.errors[0].message if check.errors else "invalid mission"
        super().__init__(first)
        self.check: MissionCheck = check


COUNTED_SECTIONS: tuple[str, ...] = ("locations", "paths", "task_types", "tasks", "agents")


# ---------------------------------------------------------------------------
# Template
# ---------------------------------------------------------------------------


def mission_template(name: str = "new_mission") -> dict[str, Any]:
    """An empty mission to start from scratch.

    It is not valid yet (a mission needs locations, task types, tasks and agents); its
    check lists what is missing.
    """
    return {
        "metadata": {"name": name, "description": "", "time_unit": "minute", "steps_per_km": 1600},
        "locations": [],
        "paths": [],
        "agent_types": [],
        "item_types": [],
        "task_types": [],
        "tasks": [],
        "task_graph": {},
        "agents": [],
        "functions": {
            "fatigue_function_per_agent": "fatigue + steps + altitude_travelled",
            "objective_deterministic_planning": "timespan",
        },
        "constraints": {
            "mission_probability_of_success": 0.9,
            "min_assignment_probability": 0.5,
            "max_duration": 480,
            "deadline_formulation": "hard",
            "no_shared_paths": True,
        },
    }


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------


def check_mission_text(text: str) -> tuple[dict[str, Any] | None, MissionCheck]:
    """Parse ``text`` as JSON and check it.

    Returns:
        The parsed document (None if the text is not a JSON object) and its check.
    """
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        issue = MissionIssue(message=f"Not valid JSON: {exc.msg} (line {exc.lineno}, column {exc.colno})")
        return None, MissionCheck(valid=False, stage="json", issues=[issue])
    if not isinstance(data, dict):
        issue = MissionIssue(message="The mission must be a JSON object ({ ... })")
        return None, MissionCheck(valid=False, stage="json", issues=[issue])
    return data, check_mission_data(data)


def check_mission_data(data: Mapping[str, Any]) -> MissionCheck:
    """Check a mission given as a parsed JSON object, without raising."""
    counts = section_counts(data)
    try:
        mission = parse_mission(data)
    except ValidationError as exc:
        issues = [validation_issue(error, data) for error in exc.errors()]
        return MissionCheck(valid=False, stage="fields", issues=issues, counts=counts)
    except MissionValidationError as exc:
        return MissionCheck(
            valid=False, stage="mission", issues=[MissionIssue(message=str(exc))], counts=counts
        )
    return MissionCheck(valid=True, stage="ok", issues=mission_warnings(mission), counts=counts)


def validated_mission(data: Mapping[str, Any]) -> Mission:
    """The ``Mission`` of ``data``.

    Raises:
        InvalidMissionError: with the full check if ``data`` is not a valid mission.
    """
    try:
        return parse_mission(data)
    except (ValidationError, MissionValidationError) as exc:
        raise InvalidMissionError(check_mission_data(data)) from exc


def section_counts(data: Mapping[str, Any]) -> dict[str, int]:
    """Number of entries of each top-level list that is present."""
    return {key: len(data[key]) for key in COUNTED_SECTIONS if isinstance(data.get(key), list)}


def validation_issue(error: Mapping[str, Any], data: Mapping[str, Any]) -> MissionIssue:
    """One pydantic error as a ``MissionIssue`` with a readable location."""
    location: JsonLocation = list(error.get("loc", ()))
    message = error_message(error)
    return MissionIssue(location=location, path=readable_location(location, data), message=message)


def error_message(error: Mapping[str, Any]) -> str:
    """Message of a pydantic error, reworded where pydantic's text is unclear for a JSON file."""
    context = error.get("ctx") or {}
    if error.get("type") == "too_short" and "min_length" in context:
        count = context["min_length"]
        return f"Add at least {count} {'entry' if count == 1 else 'entries'}"
    if error.get("type") == "missing":
        return "Missing required field"
    if error.get("type") == "extra_forbidden":
        return "Unknown field (remove it, or start its name with '_' to keep it as a comment)"
    return str(error.get("msg", "invalid value")).removeprefix("Value error, ")


def readable_location(location: Sequence[str | int], data: Mapping[str, Any]) -> str:
    """``location`` as text, adding the ``id`` of list entries: ``tasks[3] (harvest_r1).end_location``."""
    text = ""
    current: Any = data
    for key in location:
        if isinstance(key, int):
            text += f"[{key}]"
            current = current[key] if isinstance(current, list) and 0 <= key < len(current) else None
            entry_id = current.get("id") if isinstance(current, dict) else None
            if entry_id:
                text += f" ({entry_id})"
        else:
            text += f".{key}" if text else str(key)
            current = current.get(key) if isinstance(current, dict) else None
    return text


def mission_warnings(mission: Mission) -> list[MissionIssue]:
    """Things that do not prevent planning but are likely mistakes."""
    spec = mission.spec
    warnings: list[MissionIssue] = []
    used_locations = {p.start_location for p in spec.paths} | {p.end_location for p in spec.paths}
    for index, location in enumerate(spec.locations):
        if location.id not in used_locations:
            warnings.append(
                _warning("locations", index, location.id, f"Location '{location.id}' is on no path")
            )
    used_types = {t.task_type for t in spec.tasks}
    for index, task_type in enumerate(spec.task_types):
        if task_type.id not in used_types:
            warnings.append(
                _warning("task_types", index, task_type.id, f"Task type '{task_type.id}' has no task")
            )
    for index, agent in enumerate(spec.agents):
        if not any(c.id in used_types for c in agent.tasks):
            warnings.append(
                _warning("agents", index, agent.id, f"Agent '{agent.id}' cannot do any task of the mission")
            )
    return warnings


def _warning(section: str, index: int, entry_id: str, message: str) -> MissionIssue:
    """A warning about entry ``index`` (with id ``entry_id``) of the list ``section``."""
    return MissionIssue(
        severity="warning",
        location=[section, index],
        path=f"{section}[{index}] ({entry_id})",
        message=message,
    )
