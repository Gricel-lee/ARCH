"""Run the planner UI server, from a terminal or in the background from a notebook.

Terminal::

    python -m arch_plan.api --data-dir data --port 8000

Notebook::

    from arch_plan.api.server import start_server
    server = start_server(data_dir="data")   # open http://127.0.0.1:8000
    server.stop()
"""

from __future__ import annotations

import argparse
import threading
import time
import webbrowser
from collections.abc import Sequence
from pathlib import Path as FilePath

import uvicorn

from arch_plan.api.app import create_app
from arch_plan.api.deps import ApiSettings, default_data_dir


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


def _server(data_dir: str | FilePath | None, host: str, port: int) -> uvicorn.Server:
    """A uvicorn server for the app on ``data_dir``."""
    settings = ApiSettings(data_dir=FilePath(data_dir) if data_dir is not None else default_data_dir())
    config = uvicorn.Config(create_app(settings), host=host, port=port, log_level="warning")
    return uvicorn.Server(config)


def start_server(
    data_dir: str | FilePath | None = None,
    host: str = "127.0.0.1",
    port: int = 8000,
    open_browser: bool = False,
    startup_timeout: float = 10.0,
) -> BackgroundServer:
    """Start the server in a background thread and return once it accepts requests.

    Raises:
        RuntimeError: if the server did not start within ``startup_timeout`` seconds
            (e.g. the port is in use).
    """
    server = _server(data_dir, host, port)
    thread = threading.Thread(target=server.run, daemon=True, name="arch_plan-ui")
    thread.start()
    deadline = time.monotonic() + startup_timeout
    while not server.started:
        if not thread.is_alive() or time.monotonic() > deadline:
            raise RuntimeError(f"The UI server did not start on {host}:{port} (port in use?)")
        time.sleep(0.05)
    url = f"http://{host}:{port}/"
    if open_browser:
        webbrowser.open(url)
    return BackgroundServer(server, thread, url)


def main(argv: Sequence[str] | None = None) -> None:
    """Command line entry point: serve the UI until interrupted."""
    parser = argparse.ArgumentParser(description="Planner UI: edit planning problems and plan them.")
    parser.add_argument(
        "--data-dir", default=None, help="Folder with the mission JSON files (default: ./data)."
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--open", action="store_true", help="Open the UI in the browser.")
    args = parser.parse_args(argv)
    server = _server(args.data_dir, args.host, args.port)
    print(f"Planner UI on http://{args.host}:{args.port}/  (Ctrl+C to stop)")
    if args.open:
        threading.Timer(1.0, webbrowser.open, (f"http://{args.host}:{args.port}/",)).start()
    server.run()
