"""Mission definition: JSON format (pydantic classes) and loader.

Typical use::

    from arch_plan.core.mission_loader import load_mission

    mission = load_mission("data/vineyard_sections/section3_rows10_drones2_humans2/planning_problem.json")
"""

from arch_plan.core.mission_loader.constants import (
    FATIGUE_VARIABLES,
    OBJECTIVE_VARIABLES,
    DependencyType,
    RequiredType,
)
from arch_plan.core.mission_loader.expressions import Expression
from arch_plan.core.mission_loader.loader import (
    LocationGraph,
    Mission,
    build_task_graph,
    distance_m,
    load_mission,
    parse_mission,
    strip_comments,
)
from arch_plan.core.mission_loader.mission_classes import (
    Agent,
    Background,
    Constraints,
    Coordinates,
    Functions,
    Location,
    Metadata,
    MissionSpec,
    MissionValidationError,
    Path,
    Route,
    Task,
    TaskCapability,
    TaskGraphEntry,
    TaskGraphNode,
    TaskType,
)

__all__ = [
    "FATIGUE_VARIABLES",
    "OBJECTIVE_VARIABLES",
    "Agent",
    "Background",
    "Constraints",
    "Coordinates",
    "DependencyType",
    "RequiredType",
    "Expression",
    "Functions",
    "Location",
    "LocationGraph",
    "Metadata",
    "Mission",
    "MissionSpec",
    "MissionValidationError",
    "Path",
    "Route",
    "Task",
    "TaskCapability",
    "TaskGraphEntry",
    "TaskGraphNode",
    "TaskType",
    "build_task_graph",
    "distance_m",
    "load_mission",
    "parse_mission",
    "strip_comments",
]
