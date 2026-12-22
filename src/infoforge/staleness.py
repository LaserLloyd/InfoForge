"""An archive is a snapshot: say so, and say it louder when the question is about now."""

from __future__ import annotations

import re
from collections.abc import Iterable

# Wording that asks about the present.  Kept narrow on purpose: "current" also
# means electricity, so it counts only where it reads as "present-day".
_NOW = re.compile(
    r"\b(?:currently|right\s+now|nowadays|today(?:['’]s)?|tonight|yesterday|tomorrow|"
    r"these\s+days|at\s+the\s+moment|at\s+present|as\s+of\s+(?:now|today)|up\s+to\s+date|"
    r"this\s+(?:year|month|week|season|morning)|last\s+(?:year|month|week)|so\s+far|"
    r"latest|newest|most\s+recent(?:ly)?|recently|still\s+(?:alive|living|in\s+office)|"
    r"live\s+(?:score|price|result)s?|breaking\s+news|stock\s+price|share\s+price|"
    r"exchange\s+rate|weather\s+(?:in|for)|"
    r"current\s+(?!(?:density|divider|mirror|transformer|source|loop|flow|through|in\s+a)\b)"
    r"[a-z]+)\b"
    r"|\bnow\s*\??\s*$"
    r"|\bwho(?:\s+is|\s+are|['’]s)\s+(?:the\s+)?(?:\w+\s+){0,3}(?:president|prime\s+minister|chancellor|"
    r"king|queen|monarch|emperor|pope|ceo|chief\s+executive|chairman|chairwoman|chair|governor|"
    r"mayor|minister|secretary|speaker|champion|coach|manager|captain|leader|owner|head\s+of)\b"
    r"|\bhow\s+old\s+is\s+(?!the\b)"
    # The same few words in other languages the archives come in.
    r"|\b(?:aktuell\w*|derzeit|heute|actuellement|aujourd['’]hui|actualmente|hoy|attualmente|oggi|"
    r"atualmente|hoje)\b"
    r"|(?:現在|今日|最新|今年|目前|当前|今天)",
    re.IGNORECASE)


def is_time_sensitive(question: str) -> bool:
    """Whether the question asks about the present, which a snapshot cannot know."""
    return bool(_NOW.search(question))


def snapshot_text(dates: Iterable[str | None]) -> str:
    """``2024-03-15``, ``2023-01 to 2024-03`` or ``of unknown date``."""
    listed = list(dates)
    known = sorted({d for d in listed if d})
    text = known[0] if len(known) == 1 else f"{known[0]} to {known[-1]}" if known else ""
    if not text:
        return "of unknown date"
    return text + (" (and one of unknown date)" if None in listed else "")


def as_of(answer: str, dates: Iterable[str | None]) -> str:
    """The answer to a question about "now", dated in its own text.

    An agent often passes on only the ``answer`` string, so the date has to be
    in it, not just beside it.
    """
    return f"[Offline snapshot {snapshot_text(dates)}, not live information] {answer}"
