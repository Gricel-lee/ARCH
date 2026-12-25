"""Test data shared by the adaptation tests: a small mission and hand-made plans of it.

The mission is the small two-row mission of the planner's tests: one human harvests and
delivers the rows, one drone relays boxes from the handover point (hp) to the collection
point (cp), one tractor takes the boxes to the winery. ``SMALL_PLAN`` is a hand-made plan of it
(times in seconds).
"""

from __future__ import annotations

from typing import Any

SMALL_MISSION: dict[str, Any] = {
    "_comment": "Two rows, one human, one drone, one tractor.",
    "metadata": {"name": "small", "steps_per_km": 1600},
    "locations": [
        {"id": "r1_start", "type": "row_end",
         "coordinates": {"x": 0.0, "y": 0.0, "z": 100.0}},
        {"id": "r1_end", "type": "row_end",
         "coordinates": {"x": 100.0, "y": 0.0, "z": 100.0}},
        {"id": "r2_start", "type": "row_end",
         "coordinates": {"x": 0.0, "y": 3.0, "z": 101.0}},
        {"id": "r2_end", "type": "row_end",
         "coordinates": {"x": 100.0, "y": 3.0, "z": 101.0}},
        {"id": "cp", "type": "collection_point",
         "coordinates": {"x": -8.0, "y": -11.0, "z": 99.0}},
        {"id": "hp", "type": "handover_point",
         "coordinates": {"x": 108.0, "y": 11.0, "z": 111.0}},
        {"id": "winery", "type": "final_destination",
         "coordinates": {"x": 180.0, "y": 200.0, "z": 180.0}},
    ],
    "paths": [
        {"id": "r1", "start_location": "r1_start", "end_location": "r1_end", "agent_types": ["human"]},
        {"id": "r2", "start_location": "r2_start", "end_location": "r2_end", "agent_types": ["human"]},
        {"id": "s12", "start_location": "r1_start", "end_location": "r2_start", "agent_types": ["human"]},
        {"id": "e12", "start_location": "r1_end", "end_location": "r2_end", "agent_types": ["human"]},
        {"id": "cp_r1", "start_location": "cp", "end_location": "r1_start", "agent_types": ["human"]},
        {"id": "hp_r2", "start_location": "hp", "end_location": "r2_end", "agent_types": ["human"]},
        {"id": "air", "start_location": "hp", "end_location": "cp", "agent_types": ["drone"]},
        {"id": "road", "start_location": "cp", "end_location": "winery", "agent_types": ["tractor"]},
    ],
    "agent_types": ["human", "drone", "tractor"],
    "item_types": ["box"],
    "task_types": [
        {"id": "harvest"},
        {"id": "deliver_to_collection_point"},
        {"id": "deliver_to_handover_point"},
        {"id": "drone_pick_n_deliver"},
        {"id": "final_delivery"},
    ],
    "tasks": [
        {"id": "harvest_r1", "task_type": "harvest", "start_location": "r1_start",
         "end_location": "r1_end", "start_end_location_interchangeable": True, "produces": {"box": 3}, "required": "soft"},
        {"id": "deliver_cp_r1", "task_type": "deliver_to_collection_point", "start_location": "r1_end",
         "end_location": "cp", "starts_at_predecessor_end": True,
         "consumes": {"box": 3}, "produces": {"box": 3}, "required": "soft"},
        {"id": "deliver_hp_r1", "task_type": "deliver_to_handover_point", "start_location": "r1_end",
         "end_location": "hp", "starts_at_predecessor_end": True,
         "consumes": {"box": 3}, "produces": {"box": 3}, "required": "soft"},
        {"id": "harvest_r2", "task_type": "harvest", "start_location": "r2_start",
         "end_location": "r2_end", "start_end_location_interchangeable": True, "produces": {"box": 3}, "required": "soft"},
        {"id": "deliver_cp_r2", "task_type": "deliver_to_collection_point", "start_location": "r2_end",
         "end_location": "cp", "starts_at_predecessor_end": True,
         "consumes": {"box": 3}, "produces": {"box": 3}, "required": "soft"},
        {"id": "deliver_hp_r2", "task_type": "deliver_to_handover_point", "start_location": "r2_end",
         "end_location": "hp", "starts_at_predecessor_end": True,
         "consumes": {"box": 3}, "produces": {"box": 3}, "required": "soft"},
        {"id": "drone_run", "task_type": "drone_pick_n_deliver", "start_location": "hp", "end_location": "cp",
         "consumes": {"box": 1}, "produces": {"box": 1}, "max_repetitions": 6,
         "required": "soft"},
        {"id": "final_delivery", "task_type": "final_delivery", "start_location": "cp",
         "end_location": "winery", "consumes": {"box": 6}, "required": "hard"},
    ],
    "task_graph": {
        "deliver_cp_r1": {"depends_on": ["harvest_r1"]},
        "deliver_hp_r1": {"depends_on": ["harvest_r1"]},
        "r1_delivered": {"depends_on": ["deliver_cp_r1", "deliver_hp_r1"], "dependency_type": "XOR"},
        "deliver_cp_r2": {"depends_on": ["harvest_r2"]},
        "deliver_hp_r2": {"depends_on": ["harvest_r2"]},
        "r2_delivered": {"depends_on": ["deliver_cp_r2", "deliver_hp_r2"], "dependency_type": "XOR"},
        "all_rows_delivered": {"depends_on": ["r1_delivered", "r2_delivered"], "dependency_type": "AND"},
        "final_delivery": {"depends_on": ["all_rows_delivered"]},
    },
    "agents": [
        {"id": "human1", "type": "human", "initial_location": "cp", "travel_speed_m_per_s": 1.0,
         "climb_penalty_s_per_m": 6.0, "init_fatigue": 0, "init_steps": 0,
         "tasks": [
             {"id": "harvest", "duration_per_meter": 0.25, "fatigue_per_meter": 0.03,
              "probability_of_success": 0.98, "number_of_retries": 3},
             {"id": "deliver_to_collection_point", "duration_per_meter": 0.02, "fatigue_per_meter": 0.02,
              "probability_of_success": 0.99},
             {"id": "deliver_to_handover_point", "duration_per_meter": 0.02, "fatigue_per_meter": 0.02,
              "probability_of_success": 0.99},
         ]},
        {"id": "drone1", "type": "drone", "initial_location": "hp", "travel_speed_m_per_s": 5.0,
         "battery_level": 100, "capacity": {"box": 1},
         "tasks": [{"id": "drone_pick_n_deliver", "duration_per_meter": 0.004, "probability_of_success": 0.95}]},
        {"id": "tractor1", "type": "tractor", "initial_location": "cp", "travel_speed_m_per_s": 4.0,
         "tasks": [{"id": "final_delivery", "duration_per_meter": 0.005, "probability_of_success": 0.99}]},
    ],
    "functions": {
        "fatigue_function_per_agent": "fatigue + steps + altitude_travelled",
        "objective_deterministic_planning": "4*timespan + 1*total_timespan + 5*avr_fatigue + 6*avr_steps",
    },
    "constraints": {
        "mission_probability_of_success": 0.9,
        "min_assignment_probability": 0.5,
        "max_duration": 480,
        "no_shared_paths": True,
    },
}


SMALL_PLAN: str = """SequentialPlan:
    move(human1, cp, r1_start) [00, 60]
    dotask(human1, harvest_r1, r1_start, r1_end) [60, 1560]
    dotask(human1, deliver_hp_r1, r1_end, hp) [1560, 1700]
    dotask(drone1, drone_run#1, hp, cp) [1700, 1760]
    move(human1, hp, r2_end) [1700, 1760]
    move(drone1, cp, hp) [1760, 1800]
    dotask(human1, harvest_r2, r2_end, r2_start) [1760, 3260]
    dotask(drone1, drone_run#2, hp, cp) [1800, 1860]
    move(drone1, cp, hp) [1860, 1900]
    dotask(drone1, drone_run#3, hp, cp) [1900, 1960]
    dotask(human1, deliver_cp_r2, r2_start, cp) [3260, 3400]
    dotask(tractor1, final_delivery, cp, winery) [3400, 3700]
"""
"""Row 1 goes to the handover point and the drone relays it; row 2 goes to the collection point."""

ROOMY_PLAN: str = SMALL_PLAN.replace("[3400, 3700]", "[9000, 9300]")
"""``SMALL_PLAN`` with a late final delivery: human1 can lose up to 5600 s."""

FAILURE_MINUTE: float = 40.0
"""harvest_r2 is in progress at minute 40 (plan time 2400)."""
