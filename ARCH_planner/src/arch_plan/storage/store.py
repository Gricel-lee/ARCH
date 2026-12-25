"""File storage of planning problem JSON files and their saved plans.

Every mission is a JSON file somewhere under one data folder (e.g. ``data/``) and is
identified by its path relative to that folder, written with ``/``, e.g.
``vineyard_sections/section3_rows10_drones2_humans2/planning_problem.json``.
Paths that leave the data folder are refused.

Files are read and written as text, so a mission that is not valid JSON (or not a
valid mission) can still be opened and fixed.
"""

from __future__ import annotations

import json
from pathlib import Path as FilePath

from pydantic import BaseModel, ConfigDict

from arch_plan.core.deterministic.solution import plan_output_path
from arch_plan.core.mission_loader.mission_classes import IMAGE_SUFFIXES


class StoreError(ValueError):
    """Raised for a refused mission path (outside the data folder, not a .json file)."""


class MissionFileInfo(BaseModel):
    """One mission file found in the data folder."""

    model_config = ConfigDict(frozen=True)

    path: str
    """Path relative to the data folder, with ``/`` separators."""
    name: str
    """``metadata.name`` of the mission, or the file name if it cannot be read."""
    readable_json: bool
    """False if the file is not valid JSON (it can still be opened and fixed)."""
    has_plan: bool
    """True if a plan was saved for this mission (``output_<name>/plan.txt``)."""


class MissionStore:
    """Read, list and write mission JSON files and their plans under a data folder."""

    MISSION_KEYS: frozenset[str] = frozenset({"paths", "task_types", "tasks", "agents"})
    """A parseable JSON file is listed as a mission if it has at least one of these keys."""

    def __init__(self, data_dir: str | FilePath) -> None:
        """Use ``data_dir`` as the data folder (created if missing)."""
        self.data_dir: FilePath = FilePath(data_dir).resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Paths
    # ------------------------------------------------------------------

    def resolve(self, relative_path: str) -> FilePath:
        """Absolute path of a mission file given relative to the data folder.

        Raises:
            StoreError: if the path is empty, not a ``.json`` file, or outside the data folder.
        """
        cleaned = relative_path.strip().lstrip("/")
        if not cleaned:
            raise StoreError("The mission path is empty")
        if not cleaned.endswith(".json"):
            raise StoreError(f"Mission files must end with .json: '{relative_path}'")
        target = (self.data_dir / cleaned).resolve()
        if not target.is_relative_to(self.data_dir):
            raise StoreError(f"Path '{relative_path}' is outside the data folder")
        return target

    def resolve_image(self, image_path: str, mission_path: str | None = None) -> FilePath:
        """Absolute path of an image given relative to a mission file (or to the data folder).

        Args:
            image_path: Path as written in the mission's ``background.path``.
            mission_path: The mission the path is relative to; None for the data folder
                itself (missions not saved yet).

        Raises:
            StoreError: if the path is not an image, or is outside the data folder.
            FileNotFoundError: if the image does not exist.
        """
        base = self.resolve(mission_path).parent if mission_path else self.data_dir
        target = (base / image_path.strip()).resolve()
        if not target.is_relative_to(self.data_dir):
            raise StoreError(f"Image '{image_path}' is outside the data folder")
        if target.suffix.lower() not in IMAGE_SUFFIXES:
            raise StoreError(f"Not an image file: '{image_path}'")
        if not target.is_file():
            raise FileNotFoundError(f"No image '{image_path}'")
        return target

    def relative(self, file_path: FilePath) -> str:
        """Path of ``file_path`` relative to the data folder, with ``/`` separators."""
        return file_path.resolve().relative_to(self.data_dir).as_posix()

    def plan_file(self, relative_path: str) -> FilePath:
        """Where the plan of a mission is saved: ``<json folder>/output_<json name>/plan.txt``."""
        return plan_output_path(self.resolve(relative_path))

    # ------------------------------------------------------------------
    # Missions
    # ------------------------------------------------------------------

    def list_missions(self) -> list[MissionFileInfo]:
        """Mission files under the data folder, sorted by path.

        JSON files that parse but have none of ``MISSION_KEYS`` (e.g. the geo reference
        ``locations_geo.json``) are left out; files that do not parse are listed, so that they can be fixed.
        """
        missions: list[MissionFileInfo] = []
        for file_path in sorted(self.data_dir.rglob("*.json")):
            info = self._file_info(file_path)
            if info is not None:
                missions.append(info)
        return missions

    def _file_info(self, file_path: FilePath) -> MissionFileInfo | None:
        """Listing entry of ``file_path``, or None if it is JSON but not a mission."""
        has_plan = plan_output_path(file_path).is_file()
        try:
            data = json.loads(file_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return MissionFileInfo(
                path=self.relative(file_path), name=file_path.stem, readable_json=False, has_plan=has_plan
            )
        if not isinstance(data, dict) or not self.MISSION_KEYS & set(data):
            return None
        metadata = data.get("metadata")
        name = metadata.get("name") if isinstance(metadata, dict) else None
        return MissionFileInfo(
            path=self.relative(file_path),
            name=str(name or file_path.stem),
            readable_json=True,
            has_plan=has_plan,
        )

    def exists(self, relative_path: str) -> bool:
        """True if the mission file exists."""
        return self.resolve(relative_path).is_file()

    def read_text(self, relative_path: str) -> str:
        """Text of a mission file.

        Raises:
            FileNotFoundError: if the file does not exist.
            StoreError: if the path is refused.
        """
        target = self.resolve(relative_path)
        if not target.is_file():
            raise FileNotFoundError(f"No mission file '{relative_path}'")
        return target.read_text(encoding="utf-8")

    def write_text(self, relative_path: str, text: str) -> FilePath:
        """Write a mission file (folders are created) and return its absolute path."""
        target = self.resolve(relative_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        return target

    # ------------------------------------------------------------------
    # Plans
    # ------------------------------------------------------------------

    def read_plan_text(self, relative_path: str) -> str:
        """Text of the plan saved for a mission.

        Raises:
            FileNotFoundError: if no plan was saved.
        """
        plan_file = self.plan_file(relative_path)
        if not plan_file.is_file():
            raise FileNotFoundError(f"No plan saved for '{relative_path}'")
        return plan_file.read_text(encoding="utf-8")

    def write_plan_text(self, relative_path: str, text: str) -> FilePath:
        """Save the plan of a mission (folders are created) and return its absolute path."""
        plan_file = self.plan_file(relative_path)
        plan_file.parent.mkdir(parents=True, exist_ok=True)
        plan_file.write_text(text, encoding="utf-8")
        return plan_file
