"""Build the FastAPI application: mission, plan, Pareto front and explanation routes, and the planner UI page.

The UI is one static page (``static/planner_ui.html``) served at ``/``; it talks to
the routes under ``/api``.
"""

from __future__ import annotations

from pathlib import Path as FilePath

from fastapi import FastAPI
from fastapi.responses import FileResponse

from arch_plan.api.deps import ApiSettings
from arch_plan.api.routes import explanation, mission_info, pareto, plans
from arch_plan.services.pareto import ParetoRunner
from arch_plan.storage.store import MissionStore

STATIC_DIR: FilePath = FilePath(__file__).resolve().parent / "static"
UI_PAGE: FilePath = STATIC_DIR / "planner_ui.html"


def create_app(settings: ApiSettings | None = None) -> FastAPI:
    """Create the app.

    Args:
        settings: API settings; the data folder defaults to ``ARCH_PLANNER_DATA_DIR`` or ``./data``.
    """
    settings = settings or ApiSettings()
    app = FastAPI(title="arch_plan", description="Create and edit planning problems, and plan them.")
    app.state.store = MissionStore(settings.data_dir)
    app.state.config_file = FilePath(settings.config_file).resolve()
    app.state.pareto = ParetoRunner(app.state.store, app.state.config_file)
    app.include_router(mission_info.router)
    app.include_router(plans.router)
    app.include_router(pareto.router)
    app.include_router(explanation.router)

    @app.get("/", include_in_schema=False)
    def planner_ui() -> FileResponse:
        """The planner UI page."""
        return FileResponse(UI_PAGE, media_type="text/html")

    @app.get("/api/health", tags=["health"])
    def health() -> dict[str, str]:
        """Liveness check, with the data folder in use."""
        return {"status": "ok", "data_dir": str(app.state.store.data_dir)}

    return app
