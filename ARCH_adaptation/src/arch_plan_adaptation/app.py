"""Build the FastAPI application: problem and adaptation routes.

The app shares its data folder with the planner (``arch_plan``), and calls the planner
only through its REST API.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from arch_plan_adaptation.deps import AdaptationSettings
from arch_plan_adaptation.routes import adapt, problems
from arch_plan_adaptation.services.adaptation import Adapter
from arch_plan_adaptation.services.change_log import ChangeLog, default_log_file
from arch_plan_adaptation.services.planner_client import PlannerApi, PlannerClient
from arch_plan_adaptation.services.solver import RunSolver
from arch_plan_adaptation.storage.problems import ProblemStore


def create_app(settings: AdaptationSettings | None = None, planner: PlannerApi | None = None) -> FastAPI:
    """Create the app.

    Args:
        settings: API settings; data folder and planner URL default to ``ARCH_DATA_DIR`` and
            ``ARCH_PLANNER_URL`` (or ``./data`` and ``http://127.0.0.1:8000``).
        planner: Planner to use instead of a ``PlannerClient`` on ``settings.planner_url`` (for tests).
    """
    settings = settings or AdaptationSettings()
    planner = planner or PlannerClient(settings.planner_url, poll_seconds=settings.pareto_poll_seconds)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        """Stop the run solver when the server stops."""
        yield
        app.state.solver.shutdown()

    app = FastAPI(
        title="arch_plan_adaptation",
        description="Track planning problems by ID, adapt them after a change, and solve them with arch_plan.",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.store = ProblemStore(settings.data_dir)
    app.state.solver = RunSolver(app.state.store, planner)
    app.state.change_log = ChangeLog(settings.log_file or default_log_file(settings.data_dir))
    app.state.adapter = Adapter(app.state.store, app.state.solver, app.state.change_log)
    app.include_router(problems.router)
    app.include_router(adapt.router)

    @app.get("/api/health", tags=["health"])
    def health() -> dict[str, str]:
        """Liveness check, with the data folder and the planner URL in use."""
        return {
            "status": "ok",
            "data_dir": str(app.state.store.data_dir),
            "planner_url": settings.planner_url,
            "log_file": str(app.state.change_log.log_file),
        }

    return app
