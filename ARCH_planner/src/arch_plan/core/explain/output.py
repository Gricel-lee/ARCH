"""Explanation files, saved next to the other outputs of a mission::

    <json folder>/output_<json name>/explanation_1.md
    <json folder>/output_<json name>/explanation_2.md
    ...

Each new explanation gets the next number, so earlier explanations are kept.
"""

from __future__ import annotations

import re
from pathlib import Path as FilePath

EXPLANATION_PREFIX = "explanation_"
EXPLANATION_FILE = re.compile(rf"^{EXPLANATION_PREFIX}(\d+)\.md$")


def explanation_number(file_path: str | FilePath) -> int | None:
    """Number of an ``explanation_<n>.md`` file (None for other files)."""
    match = EXPLANATION_FILE.match(FilePath(file_path).name)
    return int(match.group(1)) if match else None


def saved_explanations(folder: str | FilePath) -> list[FilePath]:
    """The ``explanation_<n>.md`` files of ``folder``, by increasing number."""
    target = FilePath(folder)
    if not target.is_dir():
        return []
    files = [f for f in target.iterdir() if f.is_file() and explanation_number(f) is not None]
    return sorted(files, key=lambda f: explanation_number(f) or 0)


def next_explanation_path(folder: str | FilePath) -> FilePath:
    """``explanation_<n>.md`` in ``folder``, with ``n`` one more than the highest saved number."""
    numbers = [explanation_number(f) or 0 for f in saved_explanations(folder)]
    return FilePath(folder) / f"{EXPLANATION_PREFIX}{max(numbers, default=0) + 1}.md"


def write_explanation(markdown: str, folder: str | FilePath) -> FilePath:
    """Save ``markdown`` as the next ``explanation_<n>.md`` of ``folder`` (created if missing)."""
    target = next_explanation_path(folder)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(markdown, encoding="utf-8")
    return target
