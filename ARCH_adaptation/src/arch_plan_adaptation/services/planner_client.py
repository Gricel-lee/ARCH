"""Client of the ``arch_plan`` planner REST API: the only way this app talks to the planner.

Routes used:

* ``GET  /api/health``              data folder of the planner
* ``POST /api/plans``               solve a mission and save its plan
* ``POST /api/pareto/runs``         start the Pareto front of a saved plan (asynchronous)
* ``GET  /api/pareto/runs/current`` progress of the Pareto front run
* ``POST /api/pareto/retries/check`` check the Pareto solutions with their retries
"""

from __future__ import annotations

import time
from typing import Any, Protocol

import httpx


class PlannerError(RuntimeError):
    """Raised when the planner refuses a request or cannot be reached."""


class PlannerApi(Protocol):
    """What this app needs from the planner (implemented by ``PlannerClient``; replaced in tests)."""

    def data_dir(self) -> str:
        """Absolute data folder of the planner."""
        ...

    def plan(self, mission: dict[str, Any], mission_path: str, options: dict[str, Any]) -> dict[str, Any]:
        """Solve and save the plan of a mission; return the planner's ``PlanResult``."""
        ...

    def pareto(self, mission_path: str, evolution_params: dict[str, Any] | None) -> dict[str, Any]:
        """Generate the Pareto front of a mission's saved plan and wait for it; return the last run state."""
        ...

    def check_retries(self, mission_path: str) -> dict[str, Any]:
        """Check the Pareto solutions of a mission with all their retries; return ``SavedRetries``."""
        ...


class PlannerClient:
    """``PlannerApi`` over HTTP."""

    def __init__(
        self,
        base_url: str,
        request_timeout: float = 3600.0,
        poll_seconds: float = 2.0,
        pareto_timeout: float = 36000.0,
    ) -> None:
        """Talk to the planner at ``base_url``.

        Args:
            base_url: e.g. ``http://127.0.0.1:8000``.
            request_timeout: Seconds to wait for one response (solving can take minutes).
            poll_seconds: Seconds between two reads of the Pareto front progress.
            pareto_timeout: Seconds after which waiting for a Pareto front is given up.
        """
        self.base_url: str = base_url.rstrip("/")
        self.poll_seconds: float = poll_seconds
        self.pareto_timeout: float = pareto_timeout
        self._client = httpx.Client(base_url=self.base_url, timeout=httpx.Timeout(10.0, read=request_timeout))

    def close(self) -> None:
        """Close the HTTP connections."""
        self._client.close()

    def _request(self, method: str, url: str, **kwargs: Any) -> Any:
        """Send a request and return its JSON body.

        Raises:
            PlannerError: if the planner cannot be reached or answers with an error status.
        """
        try:
            response = self._client.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            raise PlannerError(f"Planner at {self.base_url} cannot be reached: {exc}") from exc
        if response.is_error:
            try:
                detail = response.json().get("detail", response.text)
            except ValueError:
                detail = response.text
            raise PlannerError(f"Planner {method} {url} answered {response.status_code}: {detail}")
        return response.json()

    def data_dir(self) -> str:
        """Absolute data folder of the planner."""
        return str(self._request("GET", "/api/health")["data_dir"])

    def plan(self, mission: dict[str, Any], mission_path: str, options: dict[str, Any]) -> dict[str, Any]:
        """Solve and save the plan of a mission; return the planner's ``PlanResult``."""
        body = {"mission": mission, "mission_path": mission_path, "save_plan": True, "options": options}
        return self._request("POST", "/api/plans", json=body)

    def pareto(self, mission_path: str, evolution_params: dict[str, Any] | None) -> dict[str, Any]:
        """Start the Pareto front of a mission's saved plan and poll until it ends; return the last run state.

        Raises:
            PlannerError: if the run cannot start, or does not end within ``pareto_timeout``.
        """
        body = {"mission_path": mission_path, "evolution_params": evolution_params}
        state = self._request("POST", "/api/pareto/runs", json=body)
        deadline = time.monotonic() + self.pareto_timeout
        while state["state"] == "running":
            if time.monotonic() > deadline:
                raise PlannerError(f"The Pareto front of '{mission_path}' did not end in {self.pareto_timeout:g} s")
            time.sleep(self.poll_seconds)
            state = self._request("GET", "/api/pareto/runs/current")
        return state

    def check_retries(self, mission_path: str) -> dict[str, Any]:
        """Check the Pareto solutions of a mission with all their retries; return ``SavedRetries``."""
        return self._request("POST", "/api/pareto/retries/check", json={"mission_path": mission_path})
