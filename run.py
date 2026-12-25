"""ARCH: planning and runtime adaptation, as a script (similar steps to run_arch.ipynb).

Both servers run in this process, in background threads, so breakpoints in the
planner (``arch_plan``) and in the adaptation app (``arch_plan_adaptation``) are hit
when debugging this file. Run it with the Python environment where ARCH is installed (see README.md):

    python run.py
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ARCH = Path(__file__).resolve().parent
PLANNER_DIR = ARCH / "ARCH_planner"
ADAPTATION_DIR = ARCH / "ARCH_adaptation"
DATA_DIR = ARCH / "data"  # shared by both apps

# Import both apps from their sources
sys.path[:0] = [str(PLANNER_DIR / "src"), str(ADAPTATION_DIR / "src")]
os.chdir(PLANNER_DIR)  # the planner's working folder

import httpx  # noqa: E402
from arch_plan.api.server import start_server as start_planner  # noqa: E402
from arch_plan_adaptation.uvicorn_server import start_server as start_adaptation  # noqa: E402

PLANNER_PORT = 8000
ADAPTATION_PORT = 8001
PLANNER_URL = f"http://127.0.0.1:{PLANNER_PORT}"
ADAPTATION_URL = f"http://127.0.0.1:{ADAPTATION_PORT}"

SOURCE_JSON = PLANNER_DIR / "data/vineyard_sections/section3_rows10_drones2_humans2/planning_problem.json"

# How every run is solved. plan_options are those of the planner's POST /api/plans: time_limit is in
# seconds (without it, constraints.solver_time_limit_minutes of the JSON is used).
# evolution_params = None uses EVOLUTION_PARAMS of ARCH_planner/config.json.
SOLVE = {"plan_options": {"time_limit": 300}, "run_pareto": True, "evolution_params": None, "check_retries": False}


def health(url: str) -> dict | None:
    """The /api/health answer of a server, or None if it does not answer."""
    try:
        response = httpx.get(f"{url}/api/health", timeout=1.0)
        return response.json() if response.status_code == 200 else None
    except httpx.HTTPError:
        return None


def call(client: httpx.Client, method: str, url: str, **kwargs) -> dict:
    """Send a request and return its JSON; raise with the server's detail on an error status."""
    response = client.request(method, url, **kwargs)
    if response.is_error:
        raise RuntimeError(f"{method} {url} -> {response.status_code}: {response.text}")
    return response.json()


def wait_run(adaptation: httpx.Client, problem_id: str, run_id: str, poll: float = 3.0) -> dict:
    """Poll a run until it is solved (done, no_plan or failed); print each change of step."""
    started, last = time.monotonic(), None
    while True:
        run = call(adaptation, "GET", f"/api/problems/{problem_id}/runs/{run_id}")
        if (run["status"], run["step"]) != last:
            last = (run["status"], run["step"])
            print(f"  {time.monotonic() - started:6.0f} s  {run_id}: {run['status']:8s} {run['step'] or ''}")
        if run["status"] not in ("queued", "running"):
            break
        time.sleep(poll)
    for key in ("message", "pareto_message", "retries_message"):
        if run.get(key):
            print(f"  {key}: {run[key]}")
    return run


def own_plan(run: dict) -> list[dict]:
    """Task runs of the plan of a run's own mission (plan_remaining.txt after a change, else plan.txt)."""
    output = DATA_DIR / run["output_dir"]
    plan_file = output / "plan_remaining.txt" if (output / "plan_remaining.txt").is_file() else output / "plan.txt"
    actions = []
    for line in plan_file.read_text().splitlines():
        line = line.strip()
        if line.startswith("dotask("):
            agent, task, _, _ = (v.strip() for v in line[7 : line.index(")")].split(","))
            start, end = (int(v) for v in line[line.index("[") + 1 : -1].split(","))
            actions.append({"agent": agent, "task": task, "start": start, "end": end})
    return actions


def adapt(
    adaptation: httpx.Client, parent: dict, change_type: str, minute: float, description: str, **values: str | float
) -> dict:
    """Report a change to ``parent`` (a run), print the adaptation chosen, and return the new run once solved."""
    problem_id = parent["run_id"].split("_")[0]
    answer = call(
        adaptation,
        "POST",
        "/api/adapt",
        json={
            "problem_id": problem_id,
            "parent_run_id": parent["run_id"],
            "change_type": change_type,
            "time_of_change": round(minute, 2),
            "change_description": description,
            "solve": SOLVE,
            **values,
        },
    )
    print(f"{answer['change']} -> run {answer['run_id']}: {answer['adaptation']} ({answer['adaptation_reason']})")
    return wait_run(adaptation, problem_id, answer["run_id"])


def main() -> None:
    """Start both servers, solve a problem, report changes C1 to C4, print its history."""
    for name, url in (("planner", PLANNER_URL), ("adaptation", ADAPTATION_URL)):
        if health(url) is not None:
            sys.exit(f"A {name} server already runs on {url}: stop it (e.g. the notebook's) so this one can be debugged")

    # 1-2. Start the servers
    planner_server = start_planner(data_dir=DATA_DIR, port=PLANNER_PORT, startup_timeout=60.0)
    adaptation_server = start_adaptation(
        data_dir=DATA_DIR, planner_url=PLANNER_URL, port=ADAPTATION_PORT, startup_timeout=60.0
    )
    print("planner:", health(PLANNER_URL))
    print("adaptation:", health(ADAPTATION_URL))

    planner = httpx.Client(base_url=PLANNER_URL, timeout=60.0)
    adaptation = httpx.Client(base_url=ADAPTATION_URL, timeout=60.0)
    try:
        # 3. Start a problem: new ID, plan and Pareto front
        started = call(adaptation, "POST", "/api/problems", json={"source_json_path": str(SOURCE_JSON), "solve": SOLVE})
        problem_id = started["problem_id"]
        print(json.dumps(started, indent=2))
        run = wait_run(adaptation, problem_id, started["run_id"])
        assert run["status"] != "no_plan", "No plan: give a longer time limit in SOLVE['plan_options']"

        saved_plan = call(planner, "GET", "/api/plans/saved", params={"mission_path": run["json_path"]})
        print(saved_plan["plan_file"])
        print(saved_plan["plan_text"][:600])
        if run["status"] == "done" and SOLVE["run_pareto"]:
            pareto = call(planner, "GET", "/api/pareto/saved", params={"mission_path": run["json_path"]})
            print(pareto["alternatives_file"], "-", len(pareto["alternatives"]["pareto"]), "Pareto solutions")

        # 4. Changes C2 to C4: new probabilities
        first_run = run
        run = adapt(
            adaptation, first_run, "min_success_probability", 1, "lower target", new_mission_probability_of_success=0.8
        )
        last_harvest = max(
            (a for a in own_plan(first_run) if a["task"].startswith("harvest")), key=lambda a: a["start"]
        )
        run = adapt(
            adaptation,
            run,
            "agent_task_probability",
            1,
            "tired worker",
            agent=last_harvest["agent"],
            task=last_harvest["task"],
            new_probability_of_success=0.9,
        )
        adapt(
            adaptation, run, "min_assignment_probability", 1, "lower threshold", new_min_assignment_probability=0.4
        )

        # 5. Change C1: the last delivery fails halfway through, in the initial plan
        delivery = next(a for a in own_plan(first_run) if a["task"] == "final_delivery")
        minute = (delivery["start"] + delivery["end"]) / 2 / 60  # plan times are seconds
        adapt(adaptation, first_run, "task_failure", minute, "final_delivery failed", failed_task="final_delivery")

        # Track the problem
        manifest = call(adaptation, "GET", f"/api/problems/{problem_id}")
        print(f"\nproblem {manifest['problem_id']} from {manifest['source_json']}\n")
        print(f"{'run':16s} {'parent':16s} {'t (min)':>8s}  {'status':8s} {'adapt':6s}  change")
        for r in manifest["runs"]:
            t = "" if r["time_of_change"] is None else f"{r['time_of_change']:g}"
            print(
                f"{r['run_id']:16s} {r['parent_run_id'] or '':16s} {t:>8s}  {r['status']:8s} "
                f"{r['adaptation'] or '':6s}  {r['change_description'] or ''}"
            )
        print()
        for path in sorted((DATA_DIR / problem_id).iterdir()):
            print(path.relative_to(DATA_DIR), "/" if path.is_dir() else "")

        # The change log
        print()
        for line in call(adaptation, "GET", f"/api/problems/{problem_id}/log"):
            print(line)
    finally:
        adaptation.close()
        planner.close()
        adaptation_server.stop()
        planner_server.stop()


if __name__ == "__main__":
    main()
