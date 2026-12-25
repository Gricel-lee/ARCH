"""Deterministic stage of the pipeline: integer planning problem, CP model, solve and plan.

Modules, in pipeline order:

- ``problem``: ``PlanningProblem`` built from a ``Mission`` (integer times, visits, task runs).
- ``cp_model``: ``DeterministicCPModel``, the CPMpy constraints and objective.
- ``solver``: ``solve_deterministic`` and ``solve_mission_file``.
- ``solution``: ``PlanSolution`` and ``PlanAction`` read from the solved model.
"""
