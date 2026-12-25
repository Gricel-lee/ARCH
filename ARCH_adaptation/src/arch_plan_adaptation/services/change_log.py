"""Log of every change and of the adaptation chosen, one line each, in a text file.

By default the file is ``logs/adaptation.log`` next to the data folder (``ARCH/logs`` for
``ARCH/data``): the file where the notebook also writes the server's output. Lines are
appended, so the log is kept across restarts. Each line starts with the time and the problem
ID, so the lines of one problem can be read back (``lines_of``)::

    2026-12-21 10:42:07 problem=172313311057 run=172313311057_3 change=C4 adaptation=A2 {"agent": ...}
    2026-12-21 10:44:51 problem=172313311057 run=172313311057_3 outcome=done {"timespan": ...}
"""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path as FilePath
from typing import Any

from arch_plan_adaptation.schemas import RunEntry
from arch_plan_adaptation.services.ids import problem_of

LOG_FILE_NAME: str = "adaptation.log"


def default_log_file(data_dir: str | FilePath) -> FilePath:
    """``logs/adaptation.log`` in the folder that holds the data folder."""
    return FilePath(data_dir).resolve().parent / "logs" / LOG_FILE_NAME


class ChangeLog:
    """Appends change and outcome lines to a log file, and reads back the lines of a problem."""

    def __init__(self, log_file: str | FilePath) -> None:
        """Log to ``log_file`` (its folder is created if missing)."""
        self.log_file: FilePath = FilePath(log_file)
        self.log_file.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def change(self, run: RunEntry, details: dict[str, Any]) -> None:
        """Log a change and the adaptation chosen for it (``run`` is the new run)."""
        change = run.change_type.code if run.change_type else "-"
        self._write(run.run_id, f"change={change} adaptation={run.adaptation}", details)

    def outcome(self, run: RunEntry) -> None:
        """Log how a run ended."""
        details = {
            "adaptation": run.adaptation,
            "message": run.message,
            "timespan": run.plan.timespan if run.plan else None,
            "pareto": run.pareto_message,
            "retries": run.retries_message,
            "agents_with_new_plan": run.agents_with_new_plan,
        }
        self._write(run.run_id, f"outcome={run.status}", {k: v for k, v in details.items() if v not in (None, "", [])})

    def lines_of(self, problem_id: str) -> list[str]:
        """Every line of a problem, oldest first."""
        if not self.log_file.is_file():
            return []
        tag = f" problem={problem_id} "
        with self.log_file.open(encoding="utf-8", errors="replace") as log:
            return [line.rstrip("\n") for line in log if tag in line]

    def _write(self, run_id: str, summary: str, details: dict[str, Any]) -> None:
        """Append one line: time, problem, run, summary, details as JSON."""
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = f"{stamp} problem={problem_of(run_id)} run={run_id} {summary} {json.dumps(details, ensure_ascii=False)}\n"
        with self._lock, self.log_file.open("a", encoding="utf-8") as log:
            log.write(line)
