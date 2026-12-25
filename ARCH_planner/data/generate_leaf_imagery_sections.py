"""Generate the leaf imagery planning problems in ``data/vineyard_sections/``.

Human workers and drones collect leaf imagery along the vineyard rows, for later use in
identifying grape varieties. Every row has one task ``collect_images_rowXX`` that walks
(or flies) the row from one end to the other. There is no task hierarchy, no items are
moved and no tractor is needed: the planner allocates every row to a human worker or a
drone and schedules it, complying with the deadline and success-probability constraints.

The row geometry is the one of ``generate_vineyard_sections.py``. Each section gets its
own folder with ``planning_problem.json`` (x, y, z in meters, origin at the base station)
and ``locations_geo.json`` (the same locations in latitude, longitude and altitude).

Run from the repository root::

    python data/generate_leaf_imagery_sections.py
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from generate_vineyard_sections import (
    BACKGROUND_IMAGE,
    DEFAULT_USER,
    HUMAN_PROFILES,
    SectionLayout,
    location,
    path,
    per_meter,
    row_geometry,
    row_name,
    to_lat_lon,
    to_xyz,
    write_json,
)

OUTPUT_DIR: Path = Path(__file__).parent / "vineyard_sections"
BASE_STATION: str = "base_station"
"""Location where every human worker and drone starts."""
TASK_TYPE: str = "collect_images"
"""Task type of every row."""
DRONE_SPEED: float = 5.0
"""Drone travel speed in m/s."""
DRONE_IMAGING_SPEED: float = 0.2
"""Drone speed in m/s while hovering close to the canopy along a row taking leaf images."""


@dataclass(frozen=True)
class ImagerySection:
    """A vineyard section (row geometry and fleet) and the access of its base station."""

    layout: SectionLayout
    base_station_offset: tuple[float, float, float]
    """(along, across, altitude) offset of the base station from the start of row 1."""
    base_access_rows: tuple[tuple[int, str], ...]
    """Row ends reached on foot or by drone from the base station."""
    drone_access_rows: tuple[tuple[int, str], ...]
    """Extra row ends reached only by drone (direct flight) from the base station."""
    human_imaging_per_m: tuple[float, ...] = (0.12, 0.14, 0.16)
    """Minutes per meter of row of each human worker while taking leaf images."""


def build_locations(section: ImagerySection) -> list[dict[str, Any]]:
    """Row ends and the base station, in latitude, longitude and altitude."""
    layout = section.layout
    locations: list[dict[str, Any]] = []
    for i in range(1, layout.n_rows + 1):
        across, length, alt_start, alt_end = row_geometry(layout, i)
        name = row_name(i)
        locations.append(
            location(f"{name}_start", "row_end", f"Row {i} start", *to_lat_lon(layout, 0.0, across), alt_start)
        )
        locations.append(
            location(f"{name}_end", "row_end", f"Row {i} end", *to_lat_lon(layout, length, across), alt_end)
        )
    _, _, alt1, _ = row_geometry(layout, 1)
    a, c, h = section.base_station_offset
    locations.append(
        location(BASE_STATION, BASE_STATION, "Base station (workers and drones start here)",
                 *to_lat_lon(layout, a, c), alt1 + h)
    )
    return locations


def base_origin(geo_locations: list[dict[str, Any]]) -> dict[str, float]:
    """Latitude, longitude and altitude of the base station (origin of x, y, z)."""
    return next(loc["coordinates"] for loc in geo_locations if loc["id"] == BASE_STATION)


def build_xyz_locations(geo_locations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The locations with x, y, z coordinates in meters relative to the base station."""
    origin = base_origin(geo_locations)
    return [{**loc, "coordinates": to_xyz(loc["coordinates"], origin)} for loc in geo_locations]


def build_geo_file(layout: SectionLayout, geo_locations: list[dict[str, Any]]) -> dict[str, Any]:
    """Reference file with the locations in latitude, longitude and altitude."""
    return {
        "_comment": "Reference only: the loader reads planning_problem.json, whose x, y, z (meters) are "
                    "relative to the origin below (x east, y north, z altitude above the origin).",
        "metadata": {"name": layout.name, "description": layout.description,
                     "origin": base_origin(geo_locations)},
        "locations": geo_locations,
    }


def build_paths(section: ImagerySection) -> list[dict[str, Any]]:
    """Paths along and between rows and to the base station (humans and drones), plus drone flights."""
    both = ["human", "drone"]
    n_rows = section.layout.n_rows
    paths = [path(f"{row_name(i)}_start", f"{row_name(i)}_end", both) for i in range(1, n_rows + 1)]
    for i in range(1, n_rows):
        for end in ("start", "end"):
            paths.append(path(f"{row_name(i)}_{end}", f"{row_name(i + 1)}_{end}", both))
    for i, end in section.base_access_rows:
        paths.append(path(BASE_STATION, f"{row_name(i)}_{end}", both))
    for i, end in section.drone_access_rows:
        paths.append(path(BASE_STATION, f"{row_name(i)}_{end}", ["drone"]))
    return paths


def build_task_types() -> list[dict[str, Any]]:
    """The only task type of the leaf imagery scenario."""
    return [{"id": TASK_TYPE, "description": "Collect leaf images along a row, for grape variety identification"}]


def build_tasks(section: ImagerySection) -> list[dict[str, Any]]:
    """One hard ``collect_images_rowXX`` task per row, in either direction, with no items."""
    return [
        {"id": f"{TASK_TYPE}_{row_name(i)}", "task_type": TASK_TYPE,
         "start_location": f"{row_name(i)}_start", "end_location": f"{row_name(i)}_end",
         "start_end_location_interchangeable": True, "required": "hard"}
        for i in range(1, section.layout.n_rows + 1)
    ]


def build_agents(section: ImagerySection) -> list[dict[str, Any]]:
    """Human workers (walking with a camera) and drones (hovering along the rows)."""
    layout = section.layout
    agents: list[dict[str, Any]] = []
    for h in range(layout.n_humans):
        profile = layout.human_profiles[h % len(layout.human_profiles)]
        agents.append({
            "id": f"human{h + 1}", "type": "human",
            "description": "Worker: walks a row taking leaf images with a handheld camera",
            "initial_location": BASE_STATION,
            "travel_speed_m_per_s": profile["speed"], "climb_penalty_s_per_m": 6.0,
            "init_fatigue": 0, "init_steps": 0,
            "tasks": [
                {"id": TASK_TYPE,
                 "duration_per_meter": section.human_imaging_per_m[h % len(section.human_imaging_per_m)],
                 "fatigue_per_meter": 0.01, "probability_of_success": profile["p"], "number_of_retries": 3},
            ],
        })
    for d in range(layout.n_drones):
        agents.append({
            "id": f"drone{d + 1}", "type": "drone",
            "description": "Drone: flies along a row taking leaf images",
            "initial_location": BASE_STATION,
            "travel_speed_m_per_s": DRONE_SPEED, "battery_level": 100,
            "tasks": [
                {"id": TASK_TYPE, "duration_per_meter": per_meter(DRONE_IMAGING_SPEED),
                 "probability_of_success": 0.92, "number_of_retries": 2},
            ],
        })
    return agents


@dataclass(frozen=True)
class MissionParts:
    """Scenario specific parts of a human and drone planning problem with no task hierarchy."""

    generator: str
    """Script that writes the planning problem, e.g. ``data/generate_leaf_imagery_sections.py``."""
    layout: SectionLayout
    geo_locations: list[dict[str, Any]]
    paths: list[dict[str, Any]]
    task_types: list[dict[str, Any]]
    tasks: list[dict[str, Any]]
    tasks_comment: str
    agents: list[dict[str, Any]]


def assemble_mission(parts: MissionParts) -> dict[str, Any]:
    """Full planning problem from ``parts``, with locations in x, y, z meters relative to the base station.

    Functions, constraints, background and user preferences are shared by every human and
    drone scenario without task hierarchy.
    """
    layout = parts.layout
    return {
        "_comment": f"Generated by {parts.generator}. Times in minutes, distances in meters. "
                    "Coordinates: x east, y north, z height, origin at the base station.",
        "metadata": {"name": layout.name, "description": layout.description,
                     "time_unit": "minute", "steps_per_km": 1600},
        "locations": build_xyz_locations(parts.geo_locations),
        "_comment_paths": "Paths are bidirectional. agent_types lists who may use each path.",
        "paths": parts.paths,
        "agent_types": ["human", "drone"],
        "item_types": [],
        "task_types": parts.task_types,
        "_comment_tasks": parts.tasks_comment,
        "tasks": parts.tasks,
        "_comment_task_graph": "No dependencies between tasks.",
        "task_graph": {},
        "_comment_agents": "Task time = duration_per_meter x length of the task route; task fatigue = "
                           "fatigue_per_meter x the same length. travel_speed_m_per_s is only used when moving "
                           "between tasks. climb_penalty_s_per_m: extra seconds per meter climbed when moving "
                           "between tasks (only uphill; not applied to task time).",
        "agents": parts.agents,
        "functions": {
            "fatigue_function_per_agent": "fatigue + steps + altitude_travelled",
            "objective_deterministic_planning": "100*timespan + 1*total_timespan + 1*avr_fatigue + 1*avr_steps + 100*lateness",
        },
        "_comment_constraints": "max_duration is the mission deadline in minutes. deadline_formulation: 'hard' = the "
                                "mission must end by max_duration; 'soft' = it may end later, and 'lateness' (minutes "
                                "past max_duration) must appear in objective_deterministic_planning to penalise it. "
                                "solver_time_limit_minutes: time limit of the CP solver.",
        "constraints": {
            "mission_probability_of_success": 0.9,
            "min_assignment_probability": 0.5,
            "max_duration": layout.max_duration,
            "deadline_formulation": "soft",
            "no_shared_paths": True,
            "solver_time_limit_minutes": 1.5,
        },
        "_comment_background": "Image shown by the editor only (not used by the planner); path relative to this file.",
        "background": {"path": BACKGROUND_IMAGE, "description": "Terraced vineyard of the Douro valley"},
        "_comment_user": "Who explanations of the plan are written for. role: AI-expert | domain-expert | non-expert; "
                         "tone: formal | informal; format: paragraphs | bullets; level_of_detail: high | medium | low.",
        "user": dict(DEFAULT_USER),
    }


def build_mission(section: ImagerySection, geo_locations: list[dict[str, Any]]) -> dict[str, Any]:
    """Full leaf imagery planning problem for ``section``."""
    return assemble_mission(MissionParts(
        generator="data/generate_leaf_imagery_sections.py",
        layout=section.layout,
        geo_locations=geo_locations,
        paths=build_paths(section),
        task_types=build_task_types(),
        tasks=build_tasks(section),
        tasks_comment="One task per row, done in either direction. Every task is 'hard': all rows must be "
                      "imaged. No items are consumed or produced.",
        agents=build_agents(section),
    ))


SECTIONS: tuple[ImagerySection, ...] = (
    ImagerySection(
        layout=SectionLayout(
            name="section1",
            description="Leaf imagery of 8 terraced rows following the contour lines, for grape variety "
                        "identification; workers and drones start at the base station at the bottom.",
            origin_lat=41.16215, origin_lon=-7.62800, origin_alt=120.0,
            n_rows=8, row_bearing_deg=15.0, row_spacing_m=3.0,
            row_length_m=100.0, row_length_variation_m=8.0,
            altitude_gain_per_row_m=1.2, altitude_gain_along_row_m=0.5,
            boxes_per_row=0, n_humans=3, n_drones=2, load_box=0,
            collection_point_offset=(0.0, 0.0, 0.0), handover_point_offset=(0.0, 0.0, 0.0),
            final_destination=(0.0, 0.0, 0.0),
            collection_access_rows=(), handover_access_rows=(),
            human_profiles=HUMAN_PROFILES,
        ),
        base_station_offset=(-10.0, -6.0, -2.0),
        base_access_rows=((1, "start"), (1, "end")),
        drone_access_rows=((4, "start"), (8, "start"), (8, "end")),
    ),
)


def folder_name(section: ImagerySection) -> str:
    """Folder name such as ``section1_rows8_drones2_humans3``."""
    layout = section.layout
    return f"{layout.name}_rows{layout.n_rows}_drones{layout.n_drones}_humans{layout.n_humans}"


def main() -> None:
    """Write the planning problem and the geo reference of every leaf imagery section."""
    for section in SECTIONS:
        folder = OUTPUT_DIR / folder_name(section)
        folder.mkdir(parents=True, exist_ok=True)
        geo_locations = build_locations(section)
        write_json(folder / "planning_problem.json", build_mission(section, geo_locations))
        write_json(folder / "locations_geo.json", build_geo_file(section.layout, geo_locations))


if __name__ == "__main__":
    main()
