"""Generate the vine monitoring planning problems in ``data/vineyard_sections/``.

Monitoring of steep-slope old vineyards: human workers and drones carry out vineyard
inspection activities, monitoring weather conditions and assessing vine health along every
row. Rows on the low land can be monitored by human workers or drones
(``monitor_lowAltitude_rowXX``); rows on the far high land are only reachable by drones
(``monitor_highAltitude_rowXX``). There is no task hierarchy and no items are moved: the
planner allocates every row to an agent able to monitor it and schedules it, complying with
the constraints of the planning problem.

Each section gets its own folder with ``planning_problem.json`` (x, y, z in meters, origin
at the base station) and ``locations_geo.json`` (the same locations in latitude, longitude
and altitude).

Run from the repository root::

    python data/generate_vine_monitoring_sections.py
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from generate_leaf_imagery_sections import (
    BASE_STATION,
    DRONE_SPEED,
    OUTPUT_DIR,
    MissionParts,
    assemble_mission,
    build_geo_file,
)
from generate_vineyard_sections import (
    HUMAN_PROFILES,
    SectionLayout,
    folder_name,
    location,
    path,
    per_meter,
    row_geometry,
    row_name,
    to_lat_lon,
    write_json,
)

LOW_TASK_TYPE: str = "monitor_low_altitude"
"""Task type of the rows on the low land (human workers or drones)."""
HIGH_TASK_TYPE: str = "monitor_high_altitude"
"""Task type of the rows on the far high land (drones only)."""
DRONE_LOW_MONITORING_SPEED: float = 0.15
"""Drone speed in m/s while inspecting a low land row."""
DRONE_HIGH_MONITORING_SPEED: float = 0.12
"""Drone speed in m/s while inspecting a high land row (slower: stronger wind)."""


@dataclass(frozen=True)
class MonitoringSection:
    """A steep-slope vineyard section split into low land rows and far high land rows."""

    layout: SectionLayout
    first_high_row: int
    """First row (1-based) of the far high land; rows from it onwards are drone only."""
    high_land_offset: tuple[float, float]
    """(across, altitude) meters added to every high land row: the gap up to the high land."""
    base_station_offset: tuple[float, float, float]
    """(along, across, altitude) offset of the base station from the start of row 1."""
    base_access_rows: tuple[tuple[int, str], ...]
    """Low land row ends reached on foot or by drone from the base station."""
    drone_access_rows: tuple[tuple[int, str], ...]
    """Row ends reached only by drone (direct flight) from the base station."""
    human_monitoring_per_m: tuple[float, ...] = (0.15, 0.18, 0.21)
    """Minutes per meter of row of each human worker while inspecting the vines."""

    def is_high(self, i: int) -> bool:
        """Whether row ``i`` (1-based) is on the far high land."""
        return i >= self.first_high_row


def high_row_geometry(section: MonitoringSection, i: int) -> tuple[float, float, float, float]:
    """(across, length, start altitude, end altitude) of row ``i``, shifted if it is on the high land."""
    across, length, alt_start, alt_end = row_geometry(section.layout, i)
    if not section.is_high(i):
        return across, length, alt_start, alt_end
    gap_across, gap_alt = section.high_land_offset
    return across + gap_across, length, alt_start + gap_alt, alt_end + gap_alt


def build_locations(section: MonitoringSection) -> list[dict[str, Any]]:
    """Row ends and the base station, in latitude, longitude and altitude."""
    layout = section.layout
    locations: list[dict[str, Any]] = []
    for i in range(1, layout.n_rows + 1):
        across, length, alt_start, alt_end = high_row_geometry(section, i)
        name = row_name(i)
        land = "high land" if section.is_high(i) else "low land"
        locations.append(location(f"{name}_start", "row_end", f"Row {i} start ({land})",
                                  *to_lat_lon(layout, 0.0, across), alt_start))
        locations.append(location(f"{name}_end", "row_end", f"Row {i} end ({land})",
                                  *to_lat_lon(layout, length, across), alt_end))
    _, _, alt1, _ = row_geometry(layout, 1)
    a, c, h = section.base_station_offset
    locations.append(location(BASE_STATION, BASE_STATION, "Base station (workers and drones start here)",
                              *to_lat_lon(layout, a, c), alt1 + h))
    return locations


def row_agent_types(section: MonitoringSection, *rows: int) -> list[str]:
    """Agent types allowed on a path touching ``rows``: drones only if any of them is on the high land."""
    return ["drone"] if any(section.is_high(i) for i in rows) else ["human", "drone"]


def build_paths(section: MonitoringSection) -> list[dict[str, Any]]:
    """Paths along and between rows, base station access and direct drone flights."""
    n_rows = section.layout.n_rows
    paths = [path(f"{row_name(i)}_start", f"{row_name(i)}_end", row_agent_types(section, i))
             for i in range(1, n_rows + 1)]
    for i in range(1, n_rows):
        for end in ("start", "end"):
            paths.append(path(f"{row_name(i)}_{end}", f"{row_name(i + 1)}_{end}",
                              row_agent_types(section, i, i + 1)))
    for i, end in section.base_access_rows:
        paths.append(path(BASE_STATION, f"{row_name(i)}_{end}", row_agent_types(section, i)))
    for i, end in section.drone_access_rows:
        paths.append(path(BASE_STATION, f"{row_name(i)}_{end}", ["drone"]))
    return paths


def build_task_types() -> list[dict[str, Any]]:
    """Inspection of a low land row and of a high land row."""
    return [
        {"id": LOW_TASK_TYPE,
         "description": "Inspect a low land row: monitor weather conditions and assess vine health"},
        {"id": HIGH_TASK_TYPE,
         "description": "Inspect a far high land row (drones only): monitor weather conditions and assess vine health"},
    ]


def task_id(section: MonitoringSection, i: int) -> str:
    """Task id of row ``i``, e.g. ``monitor_lowAltitude_row01`` or ``monitor_highAltitude_row07``."""
    altitude = "highAltitude" if section.is_high(i) else "lowAltitude"
    return f"monitor_{altitude}_{row_name(i)}"


def build_tasks(section: MonitoringSection) -> list[dict[str, Any]]:
    """One hard inspection task per row, in either direction, with no items."""
    return [
        {"id": task_id(section, i),
         "task_type": HIGH_TASK_TYPE if section.is_high(i) else LOW_TASK_TYPE,
         "start_location": f"{row_name(i)}_start", "end_location": f"{row_name(i)}_end",
         "start_end_location_interchangeable": True, "required": "hard"}
        for i in range(1, section.layout.n_rows + 1)
    ]


def build_agents(section: MonitoringSection) -> list[dict[str, Any]]:
    """Human workers (low land rows only) and drones (every row)."""
    layout = section.layout
    agents: list[dict[str, Any]] = []
    for h in range(layout.n_humans):
        profile = layout.human_profiles[h % len(layout.human_profiles)]
        agents.append({
            "id": f"human{h + 1}", "type": "human",
            "description": "Worker: walks a low land row checking weather readings and vine health",
            "initial_location": BASE_STATION,
            "travel_speed_m_per_s": profile["speed"], "climb_penalty_s_per_m": 6.0,
            "init_fatigue": 0, "init_steps": 0,
            "tasks": [
                {"id": LOW_TASK_TYPE,
                 "duration_per_meter": section.human_monitoring_per_m[h % len(section.human_monitoring_per_m)],
                 "fatigue_per_meter": 0.015, "probability_of_success": profile["p"], "number_of_retries": 3},
            ],
        })
    for d in range(layout.n_drones):
        agents.append({
            "id": f"drone{d + 1}", "type": "drone",
            "description": "Drone: flies along a row with weather and multispectral sensors",
            "initial_location": BASE_STATION,
            "travel_speed_m_per_s": DRONE_SPEED, "battery_level": 100,
            "tasks": [
                {"id": LOW_TASK_TYPE, "duration_per_meter": per_meter(DRONE_LOW_MONITORING_SPEED),
                 "probability_of_success": 0.93, "number_of_retries": 2},
                {"id": HIGH_TASK_TYPE, "duration_per_meter": per_meter(DRONE_HIGH_MONITORING_SPEED),
                 "probability_of_success": 0.9, "number_of_retries": 2},
            ],
        })
    return agents


def build_mission(section: MonitoringSection, geo_locations: list[dict[str, Any]]) -> dict[str, Any]:
    """Full vine monitoring planning problem for ``section``."""
    return assemble_mission(MissionParts(
        generator="data/generate_vine_monitoring_sections.py",
        layout=section.layout,
        geo_locations=geo_locations,
        paths=build_paths(section),
        task_types=build_task_types(),
        tasks=build_tasks(section),
        tasks_comment="One inspection task per row, done in either direction. Every task is 'hard': all rows "
                      "must be inspected. Low land rows (monitor_lowAltitude_*) can be done by human workers or "
                      "drones; far high land rows (monitor_highAltitude_*) only by drones. No items are consumed "
                      "or produced.",
        agents=build_agents(section),
    ))


SECTIONS: tuple[MonitoringSection, ...] = (
    MonitoringSection(
        layout=SectionLayout(
            name="section2",
            description="Monitoring of a steep-slope old vineyard: 6 terraced rows on the low land (human "
                        "workers or drones) and 4 rows on the far high land (drones only); workers and drones "
                        "start at the base station at the bottom.",
            origin_lat=41.16420, origin_lon=-7.62650, origin_alt=150.0,
            n_rows=10, row_bearing_deg=10.0, row_spacing_m=2.5,
            row_length_m=45.0, row_length_variation_m=4.0,
            altitude_gain_per_row_m=2.5, altitude_gain_along_row_m=1.0,
            boxes_per_row=0, n_humans=3, n_drones=2, load_box=0,
            collection_point_offset=(0.0, 0.0, 0.0), handover_point_offset=(0.0, 0.0, 0.0),
            final_destination=(0.0, 0.0, 0.0),
            collection_access_rows=(), handover_access_rows=(),
            human_profiles=HUMAN_PROFILES,
        ),
        first_high_row=7,
        high_land_offset=(40.0, 25.0),
        base_station_offset=(-8.0, -5.0, -2.0),
        base_access_rows=((1, "start"), (1, "end")),
        drone_access_rows=((7, "start"), (10, "end")),
    ),
)


def main() -> None:
    """Write the planning problem and the geo reference of every vine monitoring section."""
    for section in SECTIONS:
        folder = OUTPUT_DIR / folder_name(section.layout)
        folder.mkdir(parents=True, exist_ok=True)
        geo_locations = build_locations(section)
        write_json(folder / "planning_problem.json", build_mission(section, geo_locations))
        write_json(folder / "locations_geo.json", build_geo_file(section.layout, geo_locations))


if __name__ == "__main__":
    main()
