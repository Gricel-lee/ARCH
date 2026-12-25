"""File storage of problems: one folder per problem ID, with its mission JSON files and manifest.

Layout of the data folder (shared with the planner, started with the same ``--data-dir``)::

    <data dir>/<problem_id>/
        manifest.json                                   every run of the problem
        <problem_id>_<stem>.json                        initial mission JSON
        output_<problem_id>_<stem>/                     planner outputs of the initial run
        <problem_id>_1_<stem>_t<time>.json              1st adapted mission JSON
        output_<problem_id>_1_<stem>_t<time>/           its outputs; after a task failure:
            plan.txt                                    the whole mission (executed part + new plan)
            plan_remaining.txt                          the plan of this run's mission, without failed attempts
        changes/<run_id>_plan.txt                       plan given with each change
        <background image>                              copied from the source mission

Every mission JSON written here holds a ``_meta`` block (problem ID, run ID, parent run
ID). The planner ignores keys starting with ``_``.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import threading
from collections.abc import Callable
from pathlib import Path as FilePath
from typing import Any

from arch_plan_adaptation.core.decisions import Adaptation
from arch_plan_adaptation.schemas import Manifest, RunEntry, now
from arch_plan_adaptation.services.ids import (
    PROBLEM_ID_PATTERN,
    mission_file_name,
    new_problem_id,
    output_dir_name,
    problem_of,
    run_id,
)
from arch_plan_adaptation.trigger import ChangeEvent

MANIFEST_FILE: str = "manifest.json"
CHANGES_DIR: str = "changes"
META_KEY: str = "_meta"
PLAN_FILE: str = "plan.txt"
"""Plan of the whole mission, as the UI shows it."""
REMAINING_PLAN_FILE: str = "plan_remaining.txt"
"""Plan of the run's own mission, when ``plan.txt`` also holds failed attempts or earlier missions."""


class ProblemNotFoundError(KeyError):
    """Raised when a problem ID has no folder or manifest."""


class ProblemStore:
    """Create problems and their runs, and read and update their manifests, under a data folder."""

    MAX_ID_ATTEMPTS: int = 20
    """New IDs tried before giving up (an ID is refused if its folder exists)."""

    def __init__(self, data_dir: str | FilePath, id_factory: Callable[[], str] = new_problem_id) -> None:
        """Use ``data_dir`` as the data folder (created if missing) and ``id_factory`` for new problem IDs."""
        self.data_dir: FilePath = FilePath(data_dir).resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._id_factory: Callable[[], str] = id_factory
        self._lock = threading.RLock()

    # ------------------------------------------------------------------
    # Paths
    # ------------------------------------------------------------------

    def problem_dir(self, problem_id: str) -> FilePath:
        """Folder of a problem.

        Raises:
            ValueError: if ``problem_id`` is not a valid problem ID.
        """
        if not re.match(PROBLEM_ID_PATTERN, problem_id):
            raise ValueError(f"Not a problem ID: '{problem_id}'")
        return self.data_dir / problem_id

    def manifest_file(self, problem_id: str) -> FilePath:
        """``manifest.json`` of a problem."""
        return self.problem_dir(problem_id) / MANIFEST_FILE

    def relative(self, file_path: FilePath) -> str:
        """Path of ``file_path`` relative to the data folder, with ``/`` separators."""
        return file_path.resolve().relative_to(self.data_dir).as_posix()

    def from_data_dir(self, file_path: FilePath) -> str:
        """Path of ``file_path`` from the data folder (``..`` allowed), so no absolute path is saved.

        Falls back to the absolute path only when no relative path exists (another drive on Windows).
        """
        try:
            return FilePath(os.path.relpath(file_path.resolve(), self.data_dir)).as_posix()
        except ValueError:
            return file_path.resolve().as_posix()

    def absolute(self, relative_path: str) -> FilePath:
        """Absolute path of a path relative to the data folder."""
        target = (self.data_dir / relative_path).resolve()
        if not target.is_relative_to(self.data_dir):
            raise ValueError(f"Path '{relative_path}' is outside the data folder")
        return target

    # ------------------------------------------------------------------
    # Manifests
    # ------------------------------------------------------------------

    def read_manifest(self, problem_id: str) -> Manifest:
        """The manifest of a problem.

        Raises:
            ProblemNotFoundError: if the problem does not exist.
        """
        target = self.manifest_file(problem_id)
        if not target.is_file():
            raise ProblemNotFoundError(f"No problem '{problem_id}'")
        return Manifest.model_validate_json(target.read_text(encoding="utf-8"))

    def list_manifests(self) -> list[Manifest]:
        """Manifests of every problem, oldest first."""
        manifests = [
            Manifest.model_validate_json(path.read_text(encoding="utf-8"))
            for path in self.data_dir.glob(f"*/{MANIFEST_FILE}")
        ]
        return sorted(manifests, key=lambda m: m.created_at)

    def _write_manifest(self, manifest: Manifest) -> None:
        """Save a manifest (written to a temporary file, then renamed, so it is never half written)."""
        target = self.manifest_file(manifest.problem_id)
        temporary = target.with_suffix(".json.tmp")
        temporary.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
        os.replace(temporary, target)

    def update_run(self, run: str, **changes: Any) -> RunEntry:
        """Change fields of a run in its manifest, and return the updated run.

        Raises:
            ProblemNotFoundError: if the problem does not exist.
            KeyError: if the run does not exist.
        """
        with self._lock:
            manifest = self.read_manifest(problem_of(run))
            entry = manifest.run(run)
            updated = RunEntry.model_validate({**entry.model_dump(), **changes, "updated_at": now()})
            manifest.runs[manifest.runs.index(entry)] = updated
            self._write_manifest(manifest)
            return updated

    # ------------------------------------------------------------------
    # Missions
    # ------------------------------------------------------------------

    def read_mission(self, json_path: str) -> dict[str, Any]:
        """The mission JSON at ``json_path`` (relative to the data folder)."""
        return json.loads(self.absolute(json_path).read_text(encoding="utf-8"))

    def _write_mission(self, target: FilePath, mission: dict[str, Any], meta: dict[str, Any]) -> None:
        """Write a mission JSON with its ``_meta`` block first."""
        content = {META_KEY: meta, **{k: v for k, v in mission.items() if k != META_KEY}}
        target.write_text(json.dumps(content, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # ------------------------------------------------------------------
    # Problems and runs
    # ------------------------------------------------------------------

    def create_problem(self, source_file: FilePath) -> tuple[Manifest, RunEntry]:
        """Start a problem from a mission JSON: new problem ID, folder, initial mission JSON and manifest.

        The background image of the mission, if any, is copied into the problem folder.

        Raises:
            FileNotFoundError: if ``source_file`` does not exist.
            ValueError: if ``source_file`` is not a JSON object.
        """
        source_file = FilePath(source_file).resolve()
        if not source_file.is_file():
            raise FileNotFoundError(f"No mission file '{source_file}'")
        mission = json.loads(source_file.read_text(encoding="utf-8"))
        if not isinstance(mission, dict):
            raise ValueError(f"'{source_file}' is not a JSON object")
        with self._lock:
            problem_id, folder = self._new_problem_folder()
            mission = _copy_background(mission, source_file.parent, folder)
            first = run_id(problem_id, 0)
            target = folder / mission_file_name(first, source_file.stem)
            self._write_mission(target, mission, {"problem_id": problem_id, "run_id": first, "parent_run_id": None})
            entry = RunEntry(
                run_id=first,
                json_path=self.relative(target),
                output_dir=self.relative(folder / output_dir_name(target.name)),
            )
            manifest = Manifest(
                problem_id=problem_id,
                source_json=self.from_data_dir(source_file),
                json_stem=source_file.stem,
                runs=[entry],
            )
            self._write_manifest(manifest)
            return manifest, entry

    def add_run(
        self,
        problem_id: str,
        parent_run_id: str | None,
        change: ChangeEvent,
        make_mission: Callable[[dict[str, Any]], dict[str, Any]],
        adaptation: Adaptation | None = None,
        adaptation_reason: str | None = None,
    ) -> RunEntry:
        """Add an adapted run: its mission JSON is ``make_mission(<mission of the parent run>)``.

        Args:
            problem_id: The problem.
            parent_run_id: Run to adapt (None = the latest run).
            change: The change; its plan, if any, is saved in ``changes/<run_id>_plan.txt``.
            make_mission: Makes the new mission JSON from the parent's.
            adaptation: How the change is adapted to (none, A1, A2 or A3).
            adaptation_reason: Why that adaptation was chosen.

        Raises:
            ProblemNotFoundError: if the problem does not exist.
            KeyError: if the parent run does not exist.
        """
        with self._lock:
            manifest = self.read_manifest(problem_id)
            parent = manifest.run(parent_run_id) if parent_run_id else manifest.latest()
            new_run = run_id(problem_id, len(manifest.runs))
            folder = self.problem_dir(problem_id)
            mission = make_mission(self.read_mission(parent.json_path))
            target = folder / mission_file_name(new_run, manifest.json_stem, change.time_of_change)
            meta = {
                "problem_id": problem_id,
                "run_id": new_run,
                "parent_run_id": parent.run_id,
                "time_of_change": change.time_of_change,
                "change_type": change.change_type.value,
                "change_description": change.description,
            }
            meta.update(change.values)
            self._write_mission(target, mission, meta)
            entry = RunEntry(
                run_id=new_run,
                parent_run_id=parent.run_id,
                json_path=self.relative(target),
                output_dir=self.relative(folder / output_dir_name(target.name)),
                time_of_change=change.time_of_change,
                change_description=change.description,
                change_type=change.change_type,
                change_values=change.values,
                failed_task=change.failed_task,
                adaptation=adaptation,
                adaptation_reason=adaptation_reason,
                plan_at_change=self._save_plan_at_change(folder, new_run, change.plan),
            )
            manifest.runs.append(entry)
            self._write_manifest(manifest)
            return entry

    def saved_plan(self, run: RunEntry) -> str | None:
        """Text of the ``plan.txt`` of a run: the plan of the whole mission (None if there is none)."""
        plan_file = self.absolute(run.output_dir) / PLAN_FILE
        return plan_file.read_text(encoding="utf-8") if plan_file.is_file() else None

    def mission_plan(self, run: RunEntry) -> str | None:
        """Text of the plan of the run's own mission JSON (None if there is none).

        After a task failure ``plan.txt`` also holds the failed attempt and, after a replan, the
        executed part; the plan of the mission alone is then in ``plan_remaining.txt``.
        """
        remaining = self.absolute(run.output_dir) / REMAINING_PLAN_FILE
        return remaining.read_text(encoding="utf-8") if remaining.is_file() else self.saved_plan(run)

    def _save_plan_at_change(self, folder: FilePath, run: str, plan: str | None) -> str | None:
        """Save the plan given with a change; return its path relative to the data folder."""
        if plan is None:
            return None
        target = folder / CHANGES_DIR / f"{run}_plan.txt"
        target.parent.mkdir(exist_ok=True)
        target.write_text(plan, encoding="utf-8")
        return self.relative(target)

    def _new_problem_folder(self) -> tuple[str, FilePath]:
        """A new problem ID and its (new, empty) folder."""
        for _ in range(self.MAX_ID_ATTEMPTS):
            problem_id = self._id_factory()
            folder = self.problem_dir(problem_id)
            try:
                folder.mkdir(parents=True, exist_ok=False)
            except FileExistsError:
                continue
            return problem_id, folder
        raise RuntimeError(f"No free problem ID after {self.MAX_ID_ATTEMPTS} attempts")


def _copy_background(mission: dict[str, Any], source_dir: FilePath, target_dir: FilePath) -> dict[str, Any]:
    """Copy the background image of a mission into ``target_dir`` and point ``background.path`` to the copy.

    The mission is returned unchanged if it has no background, or if the image does not exist.
    """
    background = mission.get("background")
    if not isinstance(background, dict) or not isinstance(background.get("path"), str):
        return mission
    image = (source_dir / background["path"]).resolve()
    if not image.is_file():
        return mission
    shutil.copy2(image, target_dir / image.name)
    return {**mission, "background": {**background, "path": image.name}}
