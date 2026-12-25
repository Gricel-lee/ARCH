"""Runtime adaptation of planning problems.

Each planning problem gets a problem ID. The initial JSON and every adapted JSON are
stored under ``<data dir>/<problem_id>/``, with a ``manifest.json`` that tracks all
runs. Plans are made by the ``arch_plan`` planner, called only through its REST API.
"""
