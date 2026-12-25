"""Generate the vineyard section planning problems in ``data/vineyard_sections/``.

Each section gets its own folder with two files:

* ``planning_problem.json``: the planning problem read by the loader. Locations are
  3D points in meters (x east, y north, z height) with the origin at the final
  destination.
* ``locations_geo.json``: the same locations in latitude, longitude and altitude,
  for reference only (the loader does not read it).

Each harvest section copies the kind of layout found in the Douro vineyard where the partner
data was recorded (lat 41.161-41.165, lon -7.629 to -7.625, altitude 96-190 m):

* section3: 10 terraced rows following the contour lines.

The small 3-row section that the tests solve (``TEST_SECTION``) is written to ``tests/data/``.

Run from the repository root::

    python data/generate_vineyard_sections.py
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

OUTPUT_DIR: Path = Path(__file__).parent / "vineyard_sections"
METERS_PER_DEG_LAT: float = 111_132.954
"""Approximate meters per degree of latitude."""


@dataclass(frozen=True)
class SectionLayout:
    """Geometry and fleet of one vineyard section (lengths in meters, angles in degrees)."""

    name: str
    description: str
    origin_lat: float
    origin_lon: float
    origin_alt: float
    n_rows: int
    row_bearing_deg: float
    """Direction of the rows, counter-clockwise from east."""
    row_spacing_m: float
    row_length_m: float
    row_length_variation_m: float
    altitude_gain_per_row_m: float
    altitude_gain_along_row_m: float
    boxes_per_row: int
    n_humans: int
    n_drones: int
    load_box: int
    collection_point_offset: tuple[float, float, float]
    """(along, across, altitude) offset from the start of row 1."""
    handover_point_offset: tuple[float, float, float]
    """(along, across, altitude) offset from the end of the middle row."""
    final_destination: tuple[float, float, float]
    """(latitude, longitude, altitude) of the winery."""
    collection_access_rows: tuple[tuple[int, str], ...]
    handover_access_rows: tuple[tuple[int, str], ...]
    max_duration: float = 480.0
    human_profiles: tuple[dict[str, float], ...] = field(default_factory=tuple)


def to_lat_lon(layout: SectionLayout, along: float, across: float) -> tuple[float, float]:
    """Convert local (along row, across rows) meters into latitude and longitude."""
    theta = math.radians(layout.row_bearing_deg)
    east = along * math.cos(theta) - across * math.sin(theta)
    north = along * math.sin(theta) + across * math.cos(theta)
    lat = layout.origin_lat + north / METERS_PER_DEG_LAT
    lon = layout.origin_lon + east / (METERS_PER_DEG_LAT * math.cos(math.radians(layout.origin_lat)))
    return round(lat, 7), round(lon, 7)


def location(loc_id: str, loc_type: str, description: str, lat: float, lon: float, alt: float) -> dict[str, Any]:
    """Build one location entry in latitude, longitude and altitude."""
    return {
        "id": loc_id,
        "type": loc_type,
        "description": description,
        "coordinates": {"latitude": lat, "longitude": lon, "altitude": round(alt, 2)},
    }


def row_name(i: int) -> str:
    """Name of row ``i`` (1-based), e.g. ``row01``."""
    return f"row{i:02d}"


def row_geometry(layout: SectionLayout, i: int) -> tuple[float, float, float, float]:
    """Return (across, length, start altitude, end altitude) of row ``i`` (1-based)."""
    across = (i - 1) * layout.row_spacing_m
    length = layout.row_length_m + layout.row_length_variation_m * math.sin(i / 3.0)
    alt_start = layout.origin_alt + (i - 1) * layout.altitude_gain_per_row_m
    return across, length, alt_start, alt_start + layout.altitude_gain_along_row_m


def build_locations(layout: SectionLayout) -> list[dict[str, Any]]:
    """Row ends, collection point, handover point and final destination."""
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
    a, c, h = layout.collection_point_offset
    locations.append(
        location("collection_point", "collection_point", "Collection point (boxes are loaded on the tractor)",
                 *to_lat_lon(layout, a, c), alt1 + h)
    )
    mid = (layout.n_rows + 1) // 2
    across_mid, length_mid, _, alt_mid_end = row_geometry(layout, mid)
    a, c, h = layout.handover_point_offset
    locations.append(
        location("handover_point", "handover_point", "Handover point (drones pick up boxes)",
                 *to_lat_lon(layout, length_mid + a, across_mid + c), alt_mid_end + h)
    )
    lat, lon, alt = layout.final_destination
    locations.append(location("final_destination", "final_destination", "Winery", lat, lon, alt))
    return locations


def geo_origin(geo_locations: list[dict[str, Any]]) -> dict[str, float]:
    """Latitude, longitude and altitude of the final destination (origin of x, y, z)."""
    return next(loc["coordinates"] for loc in geo_locations if loc["id"] == "final_destination")


def to_xyz(coordinates: dict[str, float], origin: dict[str, float]) -> dict[str, float]:
    """Local meters (x east, y north, z height) of a geo position, relative to ``origin``."""
    meters_per_deg_lon = METERS_PER_DEG_LAT * math.cos(math.radians(origin["latitude"]))
    return {
        "x": round((coordinates["longitude"] - origin["longitude"]) * meters_per_deg_lon, 2),
        "y": round((coordinates["latitude"] - origin["latitude"]) * METERS_PER_DEG_LAT, 2),
        "z": round(coordinates["altitude"] - origin["altitude"], 2),
    }


def build_xyz_locations(geo_locations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The locations with x, y, z coordinates in meters instead of latitude and longitude."""
    origin = geo_origin(geo_locations)
    return [{**loc, "coordinates": to_xyz(loc["coordinates"], origin)} for loc in geo_locations]


def build_geo_file(layout: SectionLayout, geo_locations: list[dict[str, Any]]) -> dict[str, Any]:
    """Reference file with the locations in latitude, longitude and altitude."""
    return {
        "_comment": "Reference only: the loader reads planning_problem.json, whose x, y, z (meters) are "
                    "relative to the origin below (x east, y north, z altitude above the origin).",
        "metadata": {"name": layout.name, "description": layout.description,
                     "origin": geo_origin(geo_locations)},
        "locations": geo_locations,
    }


def path(start: str, end: str, agent_types: list[str]) -> dict[str, Any]:
    """Build one bidirectional path entry."""
    return {"id": f"{start}__{end}", "start_location": start, "end_location": end, "agent_types": agent_types}


def build_paths(layout: SectionLayout) -> list[dict[str, Any]]:
    """Walking paths along and between rows, access to the points, drone and tractor paths."""
    paths: list[dict[str, Any]] = []
    for i in range(1, layout.n_rows + 1):
        paths.append(path(f"{row_name(i)}_start", f"{row_name(i)}_end", ["human"]))
    for i in range(1, layout.n_rows):
        for end in ("start", "end"):
            paths.append(path(f"{row_name(i)}_{end}", f"{row_name(i + 1)}_{end}", ["human"]))
    for i, end in layout.collection_access_rows:
        paths.append(path("collection_point", f"{row_name(i)}_{end}", ["human"]))
    for i, end in layout.handover_access_rows:
        paths.append(path("handover_point", f"{row_name(i)}_{end}", ["human"]))
    paths.append(path("handover_point", "collection_point", ["drone"]))
    paths.append(path("collection_point", "final_destination", ["tractor"]))
    return paths


def build_task_types() -> list[dict[str, Any]]:
    """Task types of the harvest scenario (locations are given by the tasks)."""
    return [
        {"id": "harvest", "description": "Harvest a row of vines, filling its boxes"},
        {"id": "deliver_to_collection_point", "description": "Human carries all boxes of a row to the collection point"},
        {"id": "deliver_to_handover_point", "description": "Human carries all boxes of a row to the handover point"},
        {"id": "drone_pick_n_deliver", "description": "Drone takes boxes from the handover point to the collection point"},
        {"id": "final_delivery", "description": "Tractor takes all boxes from the collection point to the winery"},
    ]


def build_row_tasks(layout: SectionLayout, i: int) -> list[dict[str, Any]]:
    """Harvest of row ``i`` and the two ways of delivering its boxes."""
    row = row_name(i)
    boxes = layout.boxes_per_row
    return [
        {"id": f"harvest_{row}", "task_type": "harvest",
         "start_location": f"{row}_start", "end_location": f"{row}_end",
         "start_end_location_interchangeable": True, "produces": {"box": boxes}, "required": "soft"},
        {"id": f"deliver_to_collection_point_{row}", "task_type": "deliver_to_collection_point",
         "start_location": f"{row}_end", "end_location": "collection_point",
         "starts_at_predecessor_end": True, "consumes": {"box": boxes}, "produces": {"box": boxes},
         "required": "soft"},
        {"id": f"deliver_to_handover_point_{row}", "task_type": "deliver_to_handover_point",
         "start_location": f"{row}_end", "end_location": "handover_point",
         "starts_at_predecessor_end": True, "consumes": {"box": boxes}, "produces": {"box": boxes},
         "required": "soft"},
    ]


def build_tasks(layout: SectionLayout) -> list[dict[str, Any]]:
    """Tasks of every row, the drone run (up to one run per box) and the final delivery."""
    tasks = [task for i in range(1, layout.n_rows + 1) for task in build_row_tasks(layout, i)]
    tasks.append(
        {"id": "drone_pick_n_deliver", "task_type": "drone_pick_n_deliver",
         "start_location": "handover_point", "end_location": "collection_point",
         "consumes": {"box": 1}, "produces": {"box": 1},
         "max_repetitions": layout.n_rows * layout.boxes_per_row,
         "required": "soft",
         "description": "Each run takes one box from the handover point to the collection point"}
    )
    tasks.append(
        {"id": "final_delivery", "task_type": "final_delivery",
         "start_location": "collection_point", "end_location": "final_destination",
         "consumes": {"box": layout.n_rows * layout.boxes_per_row},
         "required": "hard",
         "description": "Starts once every box is at the collection point"}
    )
    return tasks


def build_task_graph(layout: SectionLayout) -> dict[str, Any]:
    """Per row: harvest, then deliver to the collection point XOR to the handover point.

    The final delivery depends on every row being delivered. The drone task has no
    entry: it is driven by boxes waiting at the handover point.
    """
    graph: dict[str, Any] = {}
    for i in range(1, layout.n_rows + 1):
        row = row_name(i)
        graph[f"deliver_to_collection_point_{row}"] = {"depends_on": [f"harvest_{row}"], "dependency_type": "AND"}
        graph[f"deliver_to_handover_point_{row}"] = {"depends_on": [f"harvest_{row}"], "dependency_type": "AND"}
        graph[f"{row}_delivered"] = {
            "depends_on": [f"deliver_to_collection_point_{row}", f"deliver_to_handover_point_{row}"],
            "dependency_type": "XOR",
        }
    graph["all_rows_delivered"] = {
        "depends_on": [f"{row_name(i)}_delivered" for i in range(1, layout.n_rows + 1)],
        "dependency_type": "AND",
    }
    graph["final_delivery"] = {"depends_on": ["all_rows_delivered"], "dependency_type": "AND"}
    return graph


DRONE_SPEED: float = 5.0
"""Drone travel speed in m/s."""
TRACTOR_SPEED: float = 4.0
"""Tractor travel speed in m/s."""
CARRYING_SLOWDOWN: float = 0.8
"""Fraction of the travel speed kept while carrying boxes."""


def per_meter(speed_m_per_s: float) -> float:
    """Minutes per meter at ``speed_m_per_s``."""
    return round(1.0 / (speed_m_per_s * 60.0), 4)


def build_agents(layout: SectionLayout) -> list[dict[str, Any]]:
    """Humans, drones and one tractor."""
    agents: list[dict[str, Any]] = []
    for h in range(layout.n_humans):
        profile = layout.human_profiles[h % len(layout.human_profiles)]
        agents.append({
            "id": f"human{h + 1}", "type": "human",
            "description": "Worker: harvests rows and carries all boxes of a row in one trip",
            "initial_location": "collection_point", "available_at": 0,
            "travel_speed_m_per_s": profile["speed"], "climb_penalty_s_per_m": 6.0,
            "init_fatigue": 0, "init_steps": 0,
            "tasks": [
                {"id": "harvest", "duration_per_meter": profile["harvest_per_m"],
                 "fatigue_per_meter": 0.03, "probability_of_success": profile["p"], "number_of_retries": 3},
                {"id": "deliver_to_collection_point", "duration_per_meter": per_meter(profile["speed"] * CARRYING_SLOWDOWN),
                 "fatigue_per_meter": 0.02,
                 "probability_of_success": 0.99, "number_of_retries": 3},
                {"id": "deliver_to_handover_point", "duration_per_meter": per_meter(profile["speed"] * CARRYING_SLOWDOWN),
                 "fatigue_per_meter": 0.02,
                 "probability_of_success": 0.99, "number_of_retries": 3},
            ],
        })
    for d in range(layout.n_drones):
        agents.append({
            "id": f"drone{d + 1}", "type": "drone",
            "description": "Drone: relays boxes from the handover point to the collection point",
            "initial_location": "handover_point", "available_at": 0,
            "travel_speed_m_per_s": DRONE_SPEED, "battery_level": 100, "capacity": {"box": layout.load_box},
            "tasks": [
                {"id": "drone_pick_n_deliver", "duration_per_meter": per_meter(DRONE_SPEED * CARRYING_SLOWDOWN),
                 "probability_of_success": 0.95, "number_of_retries": 2},
            ],
        })
    agents.append({
        "id": "tractor1", "type": "tractor",
        "description": "Tractor: final delivery from the collection point to the winery",
        "initial_location": "collection_point", "available_at": 0, "travel_speed_m_per_s": TRACTOR_SPEED,
        "tasks": [
            {"id": "final_delivery", "duration_per_meter": per_meter(TRACTOR_SPEED * CARRYING_SLOWDOWN),
             "probability_of_success": 0.99, "number_of_retries": 1},
        ],
    })
    return agents


def build_mission(layout: SectionLayout, geo_locations: list[dict[str, Any]]) -> dict[str, Any]:
    """Full planning problem for ``layout``, with locations in x, y, z meters."""
    return {
        "_comment": "Generated by data/generate_vineyard_sections.py. Times in minutes, distances in meters. "
                    "Coordinates: x east, y north, z height, origin at the final destination.",
        "metadata": {"name": layout.name, "description": layout.description,
                     "time_unit": "minute", "steps_per_km": 1600},
        "locations": build_xyz_locations(geo_locations),
        "_comment_paths": "Paths are bidirectional. agent_types lists who may use each path.",
        "paths": build_paths(layout),
        "agent_types": ["human", "drone", "tractor"],
        "item_types": ["box"],
        "task_types": build_task_types(),
        "_comment_tasks": "Item flow: 'consumes' takes items from the start location (the task needs at least "
                          "that many there to start); 'produces' adds items at the end location. The drone task "
                          "can run up to max_repetitions times: the planner chooses how many runs. required: 'hard' "
                          "tasks must be done, 'soft' tasks may be left out (only the final delivery is hard).",
        "tasks": build_tasks(layout),
        "_comment_task_graph": "depends_on with AND / XOR (exactly one). Ids that are not tasks are virtual tasks. Tasks without "
                               "an entry depend on nothing (the drone runs are driven by boxes at the handover point).",
        "task_graph": build_task_graph(layout),
        "_comment_agents": "Task time = duration_per_meter x length of the task route; task fatigue = fatigue_per_meter x the same "
                           "length. travel_speed_m_per_s is only "
                           "used when moving between tasks. climb_penalty_s_per_m: extra seconds per meter climbed "
                           "when moving between tasks (only uphill; not applied to task time). Travel time of a path = "
                           "length / travel_speed_m_per_s + max(rise, 0) * climb_penalty_s_per_m. 6.0 s/m follows "
                           "Naismith's rule (+1 min per 10 m of ascent); agents without it climb at no extra cost.",
        "agents": build_agents(layout),
        "functions": {
            "fatigue_function_per_agent": "fatigue + steps + altitude_travelled",
            "objective_deterministic_planning": "100*timespan + 1*total_timespan + 5*avr_fatigue + 6*avr_steps + 100*lateness",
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


DEFAULT_USER: dict[str, str] = {
    "role": "domain-expert",
    "tone": "formal",
    "format": "bullets",
    "level_of_detail": "medium",
}
"""User preferences of the explanations, written in every planning_problem.json."""


BACKGROUND_IMAGE: str = "../background/qdc.jpg"
"""Photo of the vineyard shown by the editor, relative to each planning_problem.json."""

WINERY: tuple[float, float, float] = (41.16264, -7.62716, 135.0)
"""(latitude, longitude, altitude) of the winery shared by all sections: near the collection
points (about 80 m west and 218 m south of the winery position used before)."""

HUMAN_PROFILES: tuple[dict[str, float], ...] = (
    {"speed": 1.1, "harvest_per_m": 0.25, "p": 0.98},
    {"speed": 1.0, "harvest_per_m": 0.28, "p": 0.97},
    {"speed": 0.9, "harvest_per_m": 0.32, "p": 0.95},
)

SECTIONS: tuple[SectionLayout, ...] = (
    SectionLayout(
        name="section3",
        description="10 terraced rows following the contour lines; collection point at the bottom, "
                    "handover point above the middle terrace.",
        origin_lat=41.16250, origin_lon=-7.62700, origin_alt=140.0,
        n_rows=10, row_bearing_deg=20.0, row_spacing_m=3.0,
        row_length_m=60.0, row_length_variation_m=5.0,
        altitude_gain_per_row_m=1.2, altitude_gain_along_row_m=0.5,
        boxes_per_row=3, n_humans=2, n_drones=2, load_box=1,
        collection_point_offset=(-8.0, -5.0, -2.0),
        handover_point_offset=(6.0, 1.5, 0.5),
        final_destination=WINERY,
        collection_access_rows=((1, "start"), (1, "end")),
        handover_access_rows=((5, "end"), (6, "end"), (10, "end")),
        human_profiles=HUMAN_PROFILES,
    ),
)


TEST_SECTION: SectionLayout = SectionLayout(
    name="section3",
    description="Small plot of 3 diagonal rows near the winery; collection point at the bottom, "
                "handover point beyond the end of the middle row.",
    origin_lat=41.16300, origin_lon=-7.62580, origin_alt=150.0,
    n_rows=3, row_bearing_deg=45.0, row_spacing_m=2.5,
    row_length_m=40.0, row_length_variation_m=3.0,
    altitude_gain_per_row_m=1.0, altitude_gain_along_row_m=3.0,
    boxes_per_row=3, n_humans=2, n_drones=2, load_box=1,
    collection_point_offset=(-6.0, -4.0, -1.0),
    handover_point_offset=(5.0, 1.0, 0.5),
    final_destination=WINERY,
    collection_access_rows=((1, "start"), (3, "start")),
    handover_access_rows=((1, "end"), (3, "end")),
    human_profiles=HUMAN_PROFILES,
)
"""Small harvest section that the tests solve to optimality in a few seconds."""

TEST_OUTPUT_DIR: Path = Path(__file__).parents[1] / "tests" / "data"


def folder_name(layout: SectionLayout) -> str:
    """Folder name such as ``section3_rows10_drones2_humans2``."""
    return f"{layout.name}_rows{layout.n_rows}_drones{layout.n_drones}_humans{layout.n_humans}"


def write_json(target: Path, content: dict[str, Any]) -> None:
    """Write ``content`` as indented JSON to ``target``."""
    target.write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {target}")


def write_section(layout: SectionLayout, output_dir: Path, geo_reference: bool = True) -> None:
    """Write the planning problem of ``layout`` in its folder of ``output_dir``, and its geo reference
    if ``geo_reference`` (the tests only read the planning problem)."""
    folder = output_dir / folder_name(layout)
    folder.mkdir(parents=True, exist_ok=True)
    geo_locations = build_locations(layout)
    write_json(folder / "planning_problem.json", build_mission(layout, geo_locations))
    if geo_reference:
        write_json(folder / "locations_geo.json", build_geo_file(layout, geo_locations))


def main() -> None:
    """Write every section in ``OUTPUT_DIR`` and the small test section in ``TEST_OUTPUT_DIR``."""
    for layout in SECTIONS:
        write_section(layout, OUTPUT_DIR)
    write_section(TEST_SECTION, TEST_OUTPUT_DIR, geo_reference=False)


if __name__ == "__main__":
    main()
