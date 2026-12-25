"""Run the adaptation server, from a terminal or in the background from a notebook.

Terminal::

    python -m arch_plan_adaptation --data-dir ../data --planner-url http://127.0.0.1:8000 --port 8001 \\
        --log-file ../logs/adaptation.log

Notebook::

    from arch_plan_adaptation.uvicorn_server import start_server
    server = start_server(data_dir="../data", port=8001)
    server.stop()
"""

from __future__ import annotations

import argparse
import threading
import time
from collections.abc import Sequence
from pathlib import Path as FilePath

import uvicorn

from arch_plan_adaptation.app import create_app
from arch_plan_adaptation.deps import AdaptationSettings, default_data_dir, default_planner_url


class BackgroundServer:
    """A uvicorn server running in a daemon thread."""

    def __init__(self, server: uvicorn.Server, thread: threading.Thread, url: str) -> None:
        """Keep the server, its thread and its URL."""
        self.server: uvicorn.Server = server
        self.thread: threading.Thread = thread
        self.url: str = url

    def stop(self, timeout: float = 5.0) -> None:
        """Ask the server to exit and wait up to ``timeout`` seconds for it."""
        self.server.should_exit = True
        self.thread.join(timeout)

    def __repr__(self) -> str:
        """Short description with the URL."""
        state = "running" if self.thread.is_alive() else "stopped"
        return f"BackgroundServer({self.url}, {state})"


def _server(
    data_dir: str | FilePath | None,
    planner_url: str | None,
    host: str,
    port: int,
    log_file: str | FilePath | None = None,
) -> uvicorn.Server:
    """A uvicorn server for the app on ``data_dir``, talking to the planner at ``planner_url``."""
    settings = AdaptationSettings(
        data_dir=FilePath(data_dir) if data_dir is not None else default_data_dir(),
        planner_url=planner_url or default_planner_url(),
        log_file=FilePath(log_file) if log_file is not None else None,
    )
    config = uvicorn.Config(create_app(settings), host=host, port=port, log_level="warning")
    return uvicorn.Server(config)


def start_server(
    data_dir: str | FilePath | None = None,
    planner_url: str | None = None,
    host: str = "127.0.0.1",
    port: int = 8001,
    startup_timeout: float = 10.0,
) -> BackgroundServer:
    """Start the server in a background thread and return once it accepts requests.

    Raises:
        RuntimeError: if the server did not start within ``startup_timeout`` seconds (e.g. the port is in use).
    """
    server = _server(data_dir, planner_url, host, port)
    thread = threading.Thread(target=server.run, daemon=True, name="arch_plan_adaptation")
    thread.start()
    deadline = time.monotonic() + startup_timeout
    while not server.started:
        if not thread.is_alive() or time.monotonic() > deadline:
            raise RuntimeError(f"The adaptation server did not start on {host}:{port} (port in use?)")
        time.sleep(0.05)
    return BackgroundServer(server, thread, f"http://{host}:{port}/")


def main(argv: Sequence[str] | None = None) -> None:
    """Command line entry point: serve the API until interrupted."""
    parser = argparse.ArgumentParser(description="Adaptation of planning problems at runtime.")
    parser.add_argument(
        "--data-dir", default=None, help="Folder of the problems, shared with the planner (default: ./data)."
    )
    parser.add_argument("--planner-url", default=None, help="Planner REST API (default: http://127.0.0.1:8000).")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument(
        "--log-file",
        default=None,
        help="Change log, appended to (default: logs/adaptation.log next to the data folder).",
    )
    args = parser.parse_args(argv)
    server = _server(args.data_dir, args.planner_url, args.host, args.port, args.log_file)
    print(f"Adaptation API on http://{args.host}:{args.port}/docs  (Ctrl+C to stop)")
    server.run()
