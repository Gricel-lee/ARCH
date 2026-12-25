"""Find numbers of an explanation that are not in the facts given to the model.

A number of the text is accepted if some number of the context, rounded to the decimals
shown in the text, is equal to it, or if it is a probability of the context written as a
percent. Small integers (``SMALL_INTEGERS``, e.g. "two agents", "3 tasks") are accepted,
since they are mostly counts. Numbers that are part of a name (``row05``, ``human1``) are
not read.

The result is a list of warnings for the reader, not a proof: a number may also be correct
and still be listed (e.g. minutes converted to hours by the model).
"""

from __future__ import annotations

import re
from collections.abc import Iterable

NUMBER = re.compile(r"(?<![\w.#])\d+(?:\.\d+)?(?![\w])")
"""A number not attached to a name, e.g. ``12``, ``0.95``, ``99.6`` (in ``99.6%``)."""
SMALL_INTEGERS: frozenset[int] = frozenset(range(11))


def numbers_in(text: str) -> list[str]:
    """Numbers written in ``text``, as written, in order of appearance."""
    return [match.group(0).rstrip(".") for match in NUMBER.finditer(text)]


def decimals(written: str) -> int:
    """Decimals shown in a written number (``"12.50"`` -> 2)."""
    return len(written.split(".", 1)[1]) if "." in written else 0


def matches(written: str, known: Iterable[float]) -> bool:
    """True if ``written`` is one of ``known`` (or a probability of ``known`` as a percent), once rounded."""
    value, digits = float(written), decimals(written)
    tolerance = 0.5 * 10**-digits + 1e-9
    return any(abs(v - value) <= tolerance or (0 <= v <= 1 and abs(100 * v - value) <= tolerance) for v in known)


def unverified_numbers(text: str, context_text: str) -> list[str]:
    """Numbers of ``text`` that are not in ``context_text`` (the JSON given to the model), without repeats."""
    known = [float(n) for n in numbers_in(context_text)]
    unverified: list[str] = []
    for written in numbers_in(text):
        if decimals(written) == 0 and int(written) in SMALL_INTEGERS:
            continue
        if not matches(written, known) and written not in unverified:
            unverified.append(written)
    return unverified
