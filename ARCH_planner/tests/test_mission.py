"""Unit tests for ``arch_plan.core.mission_loader`` (classes and loader)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import networkx as nx
import pytest
from pydantic import ValidationError

from arch_plan.core.mission_loader import (
    FATIGUE_VARIABLES,
    OBJECTIVE_VARIABLES,
    Coordinates,
    Expression,
    Mission,
    MissionValidationError,
    distance_m,
    load_mission,
    parse_mission,
    strip_comments,
)

# ---------------------------------------------------------------------------
# Shipped data files
# ---------------------------------------------------------------------------


def is_harvest(mission: Mission) -> bool:
    """Whether a section is a harvest mission (the other sections image or monitor the rows)."""
    return any(t.task_type == "harvest" for t in mission.spec.tasks)


class TestSectionFiles:
    """The JSON files in data/vineyard_sections load and match their file names."""

    def test_every_file_loads(self, section_files: list[Path]) -> None:
        """Each shipped file is a valid mission."""
        for file in section_files:
            assert isinstance(load_mission(file), Mission)

    def test_file_name_matches_content(self, section_files: list[Path]) -> None:
        """sectionN_rowsR_dronesD_humansH.json describes R rows, D drones and H humans."""
        pattern = re.compile(r"(section\d+)_rows(\d+)_drones(\d+)_humans(\d+)")
        for file in section_files:
            match = pattern.fullmatch(file.parent.name)
            assert match, file.parent.name
            name, rows, drones, humans = match.group(1), *map(int, match.groups()[1:])
            mission = load_mission(file)
            agents = mission.spec.agents
            assert mission.spec.metadata.name == name
            assert sum(re.fullmatch(r"row\d+_start", loc.id) is not None for loc in mission.spec.locations) == rows
            assert sum(a.type == "drone" for a in agents) == drones
            assert sum(a.type == "human" for a in agents) == humans
            assert sum(a.type == "tractor" for a in agents) == (1 if is_harvest(mission) else 0)

    def test_initial_agent_state(self, section_files: list[Path]) -> None:
        """Humans start rested; drones start fully charged, and carry one box in a harvest."""
        for file in section_files:
            mission = load_mission(file)
            for agent in mission.spec.agents:
                if agent.type == "human":
                    assert agent.init_fatigue == 0
                    assert agent.init_steps == 0
                if agent.type == "drone":
                    assert agent.battery_level == 100
                    if is_harvest(mission):
                        assert agent.capacity == {"box": 1}

    def test_sections_have_different_layouts(self, section_files: list[Path]) -> None:
        """Each section uses its own set of coordinates."""
        layouts = [
            {(loc.coordinates.x, loc.coordinates.y) for loc in load_mission(f).spec.locations
             if loc.type == "row_end"}
            for f in section_files
        ]
        for i, first in enumerate(layouts):
            for second in layouts[i + 1:]:
                assert first.isdisjoint(second)

    def test_origin_at_base(self, section_files: list[Path]) -> None:
        """x, y, z are meters relative to the final destination (harvest) or the base station (others)."""
        for file in section_files:
            mission = load_mission(file)
            locations = mission.spec.location_by_id
            origin = locations["final_destination" if is_harvest(mission) else "base_station"].coordinates
            assert (origin.x, origin.y, origin.z) == (0, 0, 0)
            assert all(abs(loc.coordinates.x) < 500 and abs(loc.coordinates.y) < 500 for loc in locations.values())

    def test_geo_reference_inside_vineyard(self, section_files: list[Path]) -> None:
        """Each folder has a geo reference with the same locations, inside the recorded vineyard."""
        for file in section_files:
            geo = json.loads((file.parent / "locations_geo.json").read_text(encoding="utf-8"))
            assert [loc["id"] for loc in geo["locations"]] == list(load_mission(file).spec.location_by_id)
            for loc in geo["locations"]:
                assert 41.160 <= loc["coordinates"]["latitude"] <= 41.166
                assert -7.630 <= loc["coordinates"]["longitude"] <= -7.624
                assert 90 <= loc["coordinates"]["altitude"] <= 200


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


class TestLoading:
    """Reading files and removing comments."""

    def test_strip_comments_recursive(self) -> None:
        """Keys starting with '_' are removed at every level."""
        data = {"_comment": "x", "a": [{"_c": 1, "b": 2}], "c": {"_d": 3, "e": 4}}
        assert strip_comments(data) == {"a": [{"b": 2}], "c": {"e": 4}}

    def test_load_from_file(self, small_mission_data: dict[str, Any], tmp_path: Path) -> None:
        """load_mission reads a JSON file from disk."""
        file = tmp_path / "mission.json"
        file.write_text(json.dumps(small_mission_data), encoding="utf-8")
        assert load_mission(file).spec.metadata.name == "small"

    def test_missing_file(self, tmp_path: Path) -> None:
        """A missing file raises FileNotFoundError."""
        with pytest.raises(FileNotFoundError):
            load_mission(tmp_path / "missing.json")

    def test_invalid_json(self, tmp_path: Path) -> None:
        """A malformed file raises JSONDecodeError."""
        file = tmp_path / "bad.json"
        file.write_text("{not json", encoding="utf-8")
        with pytest.raises(json.JSONDecodeError):
            load_mission(file)

    def test_spec_is_immutable(self, small_mission_data: dict[str, Any]) -> None:
        """Validated models cannot be changed by accident."""
        mission = parse_mission(small_mission_data)
        with pytest.raises(ValidationError):
            mission.spec.metadata.name = "other"  # type: ignore[misc]


# ---------------------------------------------------------------------------
# Tasks, box flow and dependencies
# ---------------------------------------------------------------------------


class TestTasksAndDependencies:
    """Listed tasks, their item flow, and the dependencies of the task_graph."""

    def test_tasks_are_the_listed_ones(self, small_mission_data: dict[str, Any]) -> None:
        """No task is created or removed: mission.tasks is the JSON task list."""
        mission = parse_mission(small_mission_data)
        assert list(mission.tasks) == [t["id"] for t in small_mission_data["tasks"]]

    def test_item_flow(self, small_mission_data: dict[str, Any]) -> None:
        """Tasks consume items at their start location and produce them at their end location."""
        mission = parse_mission(small_mission_data)
        assert mission.spec.item_types == ("box",)
        assert mission.tasks["harvest_r1"].produces == {"box": 3}
        assert mission.tasks["harvest_r1"].consumes == {}
        assert mission.tasks["deliver_hp_r1"].consumes == mission.tasks["deliver_hp_r1"].produces == {"box": 3}
        drone = mission.tasks["drone_run"]
        assert (drone.consumes, drone.produces, drone.max_repetitions) == ({"box": 1}, {"box": 1}, 6)
        assert mission.tasks["harvest_r1"].max_repetitions == 1
        assert mission.tasks["final_delivery"].consumes == {"box": 6}
        assert mission.agents["drone1"].capacity == {"box": 1}

    def test_total_produced(self, small_mission_data: dict[str, Any]) -> None:
        """total_produced sums 'produces' over all tasks."""
        spec = parse_mission(small_mission_data).spec
        assert spec.total_produced("box") == 2 * 3 + 4 * 3 + 1
        assert spec.total_produced("other") == 0

    def test_dependencies(self, small_mission_data: dict[str, Any]) -> None:
        """Dependencies are read from task_graph (uc_agr3 style depends_on with AND / XOR)."""
        graph = parse_mission(small_mission_data).task_graph
        assert graph["harvest_r1"].depends_on == ()
        assert graph["deliver_cp_r1"].depends_on == ("harvest_r1",)
        assert not graph["deliver_cp_r1"].virtual
        row = graph["r1_delivered"]
        assert row.virtual and row.dependency_type == "XOR"
        assert row.depends_on == ("deliver_cp_r1", "deliver_hp_r1")
        assert graph["all_rows_delivered"].depends_on == ("r1_delivered", "r2_delivered")
        assert graph["final_delivery"].depends_on == ("all_rows_delivered",)

    def test_required(self, small_mission_data: dict[str, Any]) -> None:
        """Only the final delivery is hard; the rest are soft. The default is hard."""
        mission = parse_mission(small_mission_data)
        assert mission.required_tasks == ["final_delivery"]
        assert mission.tasks["harvest_r1"].required == "soft"
        assert not mission.tasks["drone_run"].is_required
        del small_mission_data["tasks"][0]["required"]
        assert parse_mission(small_mission_data).tasks["harvest_r1"].is_required

    def test_task_without_entry(self, small_mission_data: dict[str, Any]) -> None:
        """The drone run has no dependency: it is driven by boxes at the handover point."""
        node = parse_mission(small_mission_data).task_graph["drone_run"]
        assert node.depends_on == () and not node.virtual

    def test_dependency_graph_is_acyclic(self, small_mission_data: dict[str, Any]) -> None:
        """The networkx dependency graph has no cycles."""
        graph = parse_mission(small_mission_data).dependency_graph()
        assert nx.is_directed_acyclic_graph(graph)
        assert set(nx.ancestors(graph, "final_delivery")) >= {"harvest_r1", "harvest_r2"}

    def test_task_locations(self, small_mission_data: dict[str, Any]) -> None:
        """Locations are those of the listed tasks."""
        tasks = parse_mission(small_mission_data).tasks
        deliver = tasks["deliver_hp_r1"]
        assert (deliver.start_location, deliver.end_location) == ("r1_end", "hp")
        assert deliver.starts_at_predecessor_end
        assert (tasks["drone_run"].start_location, tasks["drone_run"].end_location) == ("hp", "cp")
        assert tasks["harvest_r1"].start_end_location_interchangeable
        assert tasks["final_delivery"].end_location == "winery"

    def test_other_domain_items(self, small_mission_data: dict[str, Any]) -> None:
        """Item types are not fixed: any declared name works."""
        small_mission_data["item_types"] = ["parcel"]
        for task in small_mission_data["tasks"]:
            for key in ("produces", "consumes"):
                if key in task:
                    task[key] = {"parcel": task[key]["box"]}
        small_mission_data["agents"][1]["capacity"] = {"parcel": 2}
        assert parse_mission(small_mission_data).tasks["drone_run"].consumes == {"parcel": 1}

    def test_section_tasks(self, section_files: list[Path]) -> None:
        """In a harvest section every row has harvest and two deliveries; one drone task and one final delivery."""
        harvests = [m for m in map(load_mission, section_files) if is_harvest(m)]
        assert harvests, "no harvest section in data/vineyard_sections"
        for mission in harvests:
            tasks = mission.tasks
            rows = sum(t.task_type == "harvest" for t in tasks.values())
            assert len(tasks) == 3 * rows + 2
            boxes = sum(t.produces.get("box", 0) for t in tasks.values() if t.task_type == "harvest")
            assert boxes == 3 * rows
            assert tasks["drone_pick_n_deliver"].max_repetitions == boxes
            assert tasks["drone_pick_n_deliver"].consumes == {"box": 1}
            assert tasks["final_delivery"].consumes == {"box": boxes}
            assert mission.required_tasks == ["final_delivery"]
            assert all(t.required in ("hard", "soft") for t in mission.spec.tasks)
            graph = mission.task_graph
            assert len(graph["all_rows_delivered"].depends_on) == rows
            assert graph["row01_delivered"].dependency_type == "XOR"


# ---------------------------------------------------------------------------
# Location graph and routes
# ---------------------------------------------------------------------------


class TestLocationGraph:
    """networkx graph of locations and paths, routes and their metrics."""

    def test_euclidean_distance(self) -> None:
        """Distances are Euclidean in 3D."""
        assert distance_m(Coordinates(x=0, y=0, z=0), Coordinates(x=3, y=4, z=12)) == pytest.approx(13.0)
        assert distance_m(Coordinates(x=1, y=1), Coordinates(x=1, y=1)) == 0

    def test_location_type_is_free_label(self, small_mission_data: dict[str, Any]) -> None:
        """Location types are not fixed, and may be left out."""
        small_mission_data["locations"][0]["type"] = "loading_dock"
        del small_mission_data["locations"][1]["type"]
        locations = parse_mission(small_mission_data).spec.location_by_id
        assert (locations["r1_start"].type, locations["r1_end"].type) == ("loading_dock", "")

    def test_bidirectional_paths(self, small_mission_data: dict[str, Any]) -> None:
        """Each bidirectional path is stored in both directions."""
        graph = parse_mission(small_mission_data).locations.graph
        assert graph.number_of_edges() == 2 * len(small_mission_data["paths"])
        assert graph["r1_start"]["r1_end"]["path_id"] == graph["r1_end"]["r1_start"]["path_id"] == "r1"

    def test_one_way_path(self, small_mission_data: dict[str, Any]) -> None:
        """A path with bidirectional=False is stored in one direction only."""
        small_mission_data["paths"][-1]["bidirectional"] = False
        graph = parse_mission(small_mission_data).locations.graph
        assert graph.has_edge("cp", "winery") and not graph.has_edge("winery", "cp")

    def test_agent_type_views(self, small_mission_data: dict[str, Any]) -> None:
        """Humans walk, drones fly, tractors drive on separate paths."""
        locations = parse_mission(small_mission_data).locations
        assert not locations.for_agent_type("human").has_edge("hp", "cp")
        assert locations.for_agent_type("drone").has_edge("hp", "cp")
        assert set(locations.for_agent_type("tractor").edges) == {("cp", "winery"), ("winery", "cp")}

    def test_route_metrics(self, small_mission_data: dict[str, Any]) -> None:
        """Route length, height change and steps (1600 steps per km) for a human."""
        mission = parse_mission(small_mission_data)
        route = mission.route("human1", "r1_end", "hp")
        assert route.locations == ("r1_end", "r2_end", "hp")
        assert route.ascent_m == pytest.approx(11.0)
        assert route.descent_m == 0
        assert route.altitude_travelled == pytest.approx(11.0)
        assert route.steps == round(route.length_m / 1000 * 1600)

    def test_climb_penalty_only_uphill(self, small_mission_data: dict[str, Any]) -> None:
        """Going up takes longer than coming down the same path."""
        mission = parse_mission(small_mission_data)
        up = mission.route("human1", "r2_end", "hp").travel_time
        down = mission.route("human1", "hp", "r2_end").travel_time
        assert up - down == pytest.approx(10.0 * 6.0 / 60.0)

    def test_drones_take_no_steps(self, small_mission_data: dict[str, Any]) -> None:
        """Steps are only counted for humans."""
        assert parse_mission(small_mission_data).route("drone1", "hp", "cp").steps == 0

    def test_routes_from(self, small_mission_data: dict[str, Any]) -> None:
        """routes_from gives the same routes as route, for every reachable location."""
        mission = parse_mission(small_mission_data)
        routes = mission.routes_from("human1", "r1_end")
        assert set(routes) == {"r1_start", "r1_end", "r2_start", "r2_end", "cp", "hp"}
        assert routes["hp"] == mission.route("human1", "r1_end", "hp")
        assert routes["r1_end"].length_m == 0

    def test_no_route(self, small_mission_data: dict[str, Any]) -> None:
        """A drone cannot reach a row end."""
        with pytest.raises(nx.NetworkXNoPath):
            parse_mission(small_mission_data).route("drone1", "hp", "r1_end")

    def test_task_duration(self, small_mission_data: dict[str, Any]) -> None:
        """Task time is duration_per_meter * route length (travel speed is not used)."""
        mission = parse_mission(small_mission_data)
        route = mission.task_route("human1", "harvest_r1")
        expected = 0.25 * route.length_m
        assert mission.task_duration("human1", "harvest_r1") == pytest.approx(expected)

    def test_task_and_travel_times(self, small_mission_data: dict[str, Any]) -> None:
        """Moving between tasks uses the travel speed; the task itself its duration_per_meter."""
        mission = parse_mission(small_mission_data)
        route = mission.task_route("drone1", "drone_run")
        assert route.travel_time == pytest.approx(route.length_m / 5.0 / 60)
        assert mission.task_duration("drone1", "drone_run") == pytest.approx(0.004 * route.length_m)

    def test_task_fatigue(self, small_mission_data: dict[str, Any]) -> None:
        """Task fatigue is fatigue_per_meter * route length; 0 when not given."""
        mission = parse_mission(small_mission_data)
        route = mission.task_route("human1", "harvest_r1")
        assert mission.task_fatigue("human1", "harvest_r1") == pytest.approx(0.03 * route.length_m)
        assert mission.task_fatigue("drone1", "drone_run") == 0

    def test_capability_lookup(self, small_mission_data: dict[str, Any]) -> None:
        """Capabilities are found by task, and missing ones raise KeyError."""
        mission = parse_mission(small_mission_data)
        assert mission.agents_for_task("drone_run") == ["drone1"]
        assert mission.capability("human1", "harvest_r2").fatigue_per_meter == 0.03
        with pytest.raises(KeyError):
            mission.capability("drone1", "harvest_r2")


# ---------------------------------------------------------------------------
# Expressions
# ---------------------------------------------------------------------------


class TestExpression:
    """Fatigue function and objective expressions."""

    def test_variables_and_evaluation(self) -> None:
        """Variables are collected and the expression is evaluated."""
        expr = Expression("4*timespan + 5*avr_fatigue + 6*avr_steps", OBJECTIVE_VARIABLES)
        assert expr.variables == {"timespan", "avr_fatigue", "avr_steps"}
        assert expr.evaluate({"timespan": 10, "avr_fatigue": 2, "avr_steps": 1}) == 56

    def test_parentheses_and_unary(self) -> None:
        """Parentheses, division and unary minus are supported."""
        expr = Expression("-(fatigue + steps) / 2", FATIGUE_VARIABLES)
        assert expr.evaluate({"fatigue": 3, "steps": 5}) == -4

    def test_missing_value(self) -> None:
        """Evaluating without every variable raises KeyError."""
        with pytest.raises(KeyError):
            Expression("fatigue + steps", FATIGUE_VARIABLES).evaluate({"fatigue": 1})

    @pytest.mark.parametrize(
        "text",
        ["__import__('os')", "fatigue ** 2", "fatigue.real", "fatigue if steps else 0", "[fatigue]",
         "'a'", "True + fatigue", "fatigue +"],
    )
    def test_rejects_non_arithmetic(self, text: str) -> None:
        """Calls, attributes, powers, strings and syntax errors are rejected."""
        with pytest.raises(ValueError):
            Expression(text, FATIGUE_VARIABLES)

    def test_rejects_unknown_variable(self) -> None:
        """Typos in variable names are caught."""
        with pytest.raises(ValueError, match="unknown variables"):
            Expression("fatige + steps", FATIGUE_VARIABLES)

    def test_loaded_functions(self, small_mission_data: dict[str, Any]) -> None:
        """Functions from the JSON become expressions and serialise back to text."""
        mission = parse_mission(small_mission_data)
        fatigue = mission.functions.fatigue_function_per_agent
        assert fatigue.evaluate({"fatigue": 1, "steps": 2, "altitude_travelled": 3}) == 6
        dumped = mission.spec.model_dump(mode="json")["functions"]
        assert dumped == small_mission_data["functions"]

    def test_invalid_function_in_json(self, small_mission_data: dict[str, Any]) -> None:
        """An objective using fatigue-only variables is rejected."""
        small_mission_data["functions"]["objective_deterministic_planning"] = "fatigue + 1"
        with pytest.raises(ValidationError):
            parse_mission(small_mission_data)


# ---------------------------------------------------------------------------
# Validation errors
# ---------------------------------------------------------------------------


def _set(data: dict[str, Any], keys: list[Any], value: Any) -> None:
    """Set ``value`` at the nested position ``keys`` of ``data``."""
    target: Any = data
    for key in keys[:-1]:
        target = target[key]
    target[keys[-1]] = value


class TestValidation:
    """Invalid missions are rejected with a clear message."""

    @pytest.mark.parametrize(
        ("keys", "value", "message"),
        [
            (["paths", 0, "end_location"], "nowhere", "unknown location 'nowhere'"),
            (["paths", 0, "end_location"], "r1_start", "same location"),
            (["paths", 0, "agent_types"], ["robot"], "undeclared agent types ['robot']"),
            (["paths", 1, "id"], "r1", "Duplicated path ids"),
            (["locations", 1, "id"], "r1_start", "Duplicated location ids"),
            (["locations", 0, "coordinates", "x"], "far", "x"),
            (["locations", 0, "coordinates", "latitude"], 41.16, "Extra inputs"),
            (["tasks", 0, "start_location"], "nowhere", "unknown location 'nowhere'"),
            (["tasks", 0, "produces"], {"box": 0}, "produces"),
            (["tasks", 0, "produces"], {"grape": 3}, "undeclared item types ['grape']"),
            (["tasks", 1, "consumes"], {"box": "all"}, "consumes"),
            (["tasks", 1, "consumes"], {"box": 0}, "consumes"),
            (["tasks", 7, "consumes"], {"box": 100}, "only has 19"),
            (["tasks", 6, "consumes"], {"box": 2}, "more than the capacity"),
            (["tasks", 0, "carries"], {"box": 3}, "Extra inputs"),
            (["tasks", 0, "requires_at_start"], {"box": 3}, "Extra inputs"),
            (["tasks", 6, "max_repetitions"], 0, "max_repetitions"),
            (["tasks", 0, "required"], "maybe", "required"),
            (["tasks", 6, "repeatable"], True, "Extra inputs"),
            (["tasks", 1, "id"], "harvest_r1", "Duplicated task ids"),
            (["tasks", 0, "row"], "r1", "Extra inputs"),
            (["agents", 1, "capacity"], {"grape": 1}, "undeclared item types ['grape']"),
            (["agents", 1, "load_box"], 1, "Extra inputs"),
            (["item_types"], ["box", "box"], "Duplicated item type ids"),
            (["task_graph", "deliver_cp_r1", "depends_on"], ["nothing"], "unknown tasks ['nothing']"),
            (["task_graph", "deliver_cp_r1", "dependency_type"], "NAND", "dependency_type"),
            (["task_graph", "r1_delivered", "dependency_type"], "OR", "dependency_type"),
            (["task_graph", "r1_delivered", "depends_on"], [], "must depend on at least one task"),
            (["task_graph", "r1_delivered", "depends_on"], ["deliver_cp_r1"], "needs at least two options"),
            (["tasks", 0, "task_type"], "prune", "unknown task type 'prune'"),
            (["tasks", 0, "unexpected"], 1, "Extra inputs"),
            (["agents", 0, "init_fatigue"], -1, "init_fatigue"),
            (["agents", 0, "travel_speed_m_per_s"], 0, "travel_speed_m_per_s"),
            (["agents", 0, "speed_m_per_s"], 1.0, "Extra inputs"),
            (["agents", 0, "initial_location"], "nowhere", "unknown location 'nowhere'"),
            (["agents", 0, "tasks", 0, "id"], "prune", "unknown task type 'prune'"),
            (["agents", 0, "tasks", 0, "probability_of_success"], 1.5, "probability_of_success"),
            (["agents", 0, "tasks", 0, "duration"], 5, "Extra inputs"),
            (["agents", 0, "tasks", 0, "duration_per_meter"], -1, "duration_per_meter"),
            (["agents", 0, "tasks", 0, "fatigue_per_meter"], -0.1, "fatigue_per_meter"),
            (["agents", 0, "tasks", 0, "fatigue"], 3, "Extra inputs"),
            (["agents", 1, "battery_level"], 120, "battery_level"),
            (["agents", 1, "capacity"], {"box": 0}, "capacity"),
            (["agents", 1, "type"], "robot", "undeclared agent type 'robot'"),
            (["agents", 0, "init_steps"], -1, "init_steps"),
            (["constraints", "mission_probability_of_success"], -0.1, "mission_probability_of_success"),
            (["constraints", "max_duration"], 0, "max_duration"),
            (["constraints", "deadline_formulation"], "strict", "deadline_formulation"),
            (["constraints", "deadline_formulation"], "soft", "needs 'lateness'"),
            (["metadata", "unexpected"], 1, "Extra inputs"),
            (["agent_types"], [], "agent_types"),
            (["agent_types"], ["human", ""], "agent_types"),
            (["agent_types"], ["human", "human", "drone", "tractor"], "Duplicated agent type ids"),
            (["agent_types"], ["human", "drone"], "undeclared agent types ['tractor']"),
        ],
    )
    def test_schema_errors(
        self, small_mission_data: dict[str, Any], keys: list[Any], value: Any, message: str
    ) -> None:
        """Each broken field produces a ValidationError naming the problem."""
        _set(small_mission_data, keys, value)
        with pytest.raises(ValidationError, match=re.escape(message)):
            parse_mission(small_mission_data)

    def test_duration_per_meter_required(self, small_mission_data: dict[str, Any]) -> None:
        """Every capability must give its duration_per_meter."""
        del small_mission_data["agents"][1]["tasks"][0]["duration_per_meter"]
        with pytest.raises(ValidationError, match="duration_per_meter"):
            parse_mission(small_mission_data)

    def test_agent_of_undeclared_type(self, small_mission_data: dict[str, Any]) -> None:
        """An agent whose type is not in agent_types is rejected."""
        small_mission_data["paths"] = [p for p in small_mission_data["paths"] if p["id"] != "road"]
        small_mission_data["agent_types"] = ["human", "drone"]
        with pytest.raises(ValidationError, match="undeclared agent type 'tractor'"):
            parse_mission(small_mission_data)

    def test_any_declared_agent_types(self, small_mission_data: dict[str, Any]) -> None:
        """Agent types are not fixed: any names declared in agent_types are accepted."""
        renamed = {"human": "picker", "drone": "uav", "tractor": "truck"}
        small_mission_data["agent_types"] = list(renamed.values()) + ["unused_type"]
        for path in small_mission_data["paths"]:
            path["agent_types"] = [renamed[t] for t in path["agent_types"]]
        for agent in small_mission_data["agents"]:
            agent["type"] = renamed[agent["type"]]
        mission = parse_mission(small_mission_data)
        assert mission.agents_for_task("drone_run") == ["drone1"]
        assert mission.locations.for_agent_type("uav").has_edge("hp", "cp")
        assert mission.route("human1", "r1_start", "r1_end").steps > 0

    def test_optional_state_attributes(self, small_mission_data: dict[str, Any]) -> None:
        """State attributes are optional; steps are only counted when init_steps is given."""
        del small_mission_data["agents"][0]["init_steps"]
        del small_mission_data["agents"][0]["init_fatigue"]
        mission = parse_mission(small_mission_data)
        assert mission.agents["human1"].init_fatigue is None
        assert mission.route("human1", "r1_start", "r1_end").steps == 0

    def test_agent_types_loaded(self, small_mission_data: dict[str, Any]) -> None:
        """The declared agent types are available on the spec."""
        assert parse_mission(small_mission_data).spec.agent_types == ("human", "drone", "tractor")

    def test_tasks_to_be_completed_removed(self, small_mission_data: dict[str, Any]) -> None:
        """Required tasks are given by required = "hard"; tasks_to_be_completed is rejected."""
        small_mission_data["constraints"]["tasks_to_be_completed"] = ["final_delivery"]
        with pytest.raises(ValidationError, match="Extra inputs"):
            parse_mission(small_mission_data)

    def test_task_without_agent(self, small_mission_data: dict[str, Any]) -> None:
        """Every task needs a capable agent."""
        del small_mission_data["agents"][2]
        small_mission_data["paths"] = [p for p in small_mission_data["paths"] if p["id"] != "road"]
        small_mission_data["agent_types"] = ["human", "drone"]
        with pytest.raises(ValidationError, match="No agent can perform task 'final_delivery'"):
            parse_mission(small_mission_data)

    def test_agent_without_capacity_is_unlimited(self, small_mission_data: dict[str, Any]) -> None:
        """Agents without a capacity for an item can consume any amount of it."""
        small_mission_data["tasks"][6]["consumes"] = {"box": 2}
        del small_mission_data["agents"][1]["capacity"]
        assert parse_mission(small_mission_data).tasks["drone_run"].consumes == {"box": 2}

    def test_cycle_in_task_graph(self, small_mission_data: dict[str, Any]) -> None:
        """Dependencies must not form a cycle."""
        small_mission_data["task_graph"]["harvest_r1"] = {"depends_on": ["deliver_cp_r1"]}
        with pytest.raises(ValidationError, match="cycle"):
            parse_mission(small_mission_data)

    def test_predecessor_end_needs_dependency(self, small_mission_data: dict[str, Any]) -> None:
        """A task starting at its predecessor's end must depend on a task."""
        del small_mission_data["task_graph"]["deliver_cp_r1"]
        with pytest.raises(ValidationError, match="depends on no task"):
            parse_mission(small_mission_data)

    def test_task_types_have_no_locations(self, small_mission_data: dict[str, Any]) -> None:
        """Task types only name a kind of task."""
        small_mission_data["task_types"][1]["end_location"] = "cp"
        with pytest.raises(ValidationError, match="Extra inputs"):
            parse_mission(small_mission_data)

    def test_duplicated_location_pair(self, small_mission_data: dict[str, Any]) -> None:
        """Only one path between the same pair of locations."""
        small_mission_data["paths"].append(
            {"id": "r1_back", "start_location": "r1_end", "end_location": "r1_start", "agent_types": ["human"]}
        )
        with pytest.raises(ValidationError, match="More than one path"):
            parse_mission(small_mission_data)

    def test_unreachable_task(self, small_mission_data: dict[str, Any]) -> None:
        """A task no agent can reach is reported."""
        small_mission_data["paths"] = [p for p in small_mission_data["paths"] if p["id"] != "air"]
        with pytest.raises(MissionValidationError, match="drone_run"):
            parse_mission(small_mission_data)
