"""Manually added time blocks: parsing and validation (shared by the CLI and the GUI)."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Optional

from .report import fmt_duration
from .storage import StateStore, TimeLog

ADD_HELP = """\
usage: timetrack add PROJECT START END [DATE]

  START   time the block began, HH:MM (24-hour)
  END     time it ended, HH:MM, or a duration such as 90m, 1h, 1h30m
  DATE    YYYY-MM-DD, "today" (default) or "yesterday"

examples:
  timetrack add "Budget review" 09:00 10:30
  timetrack add Meeting 14:00 45m yesterday
"""


def parse_date(text: str, today: Optional[date] = None) -> date:
    today = today or date.today()
    t = text.strip().lower()
    if t in ("", "today"):
        return today
    if t == "yesterday":
        return today - timedelta(1)
    try:
        return date.fromisoformat(t)
    except ValueError:
        raise ValueError(f"invalid date '{text}' (use YYYY-MM-DD, today or yesterday)") from None


def parse_clock(text: str) -> tuple[int, int]:
    m = re.fullmatch(r"\s*(\d{1,2})(?::?(\d{2}))?\s*", text)
    if m:
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        if 0 <= h <= 23 and 0 <= mi <= 59:
            return h, mi
    raise ValueError(f"invalid time '{text}' (use HH:MM, e.g. 09:30)")


def parse_duration(text: str) -> Optional[timedelta]:
    m = re.fullmatch(r"\s*(?:(\d+(?:\.\d+)?)\s*h)?\s*(?:(\d+)\s*m(?:in)?)?\s*", text.lower())
    if m and (m.group(1) or m.group(2)):
        return timedelta(hours=float(m.group(1) or 0), minutes=int(m.group(2) or 0))
    return None


def parse_block(start: str, end: str, day: str = "today",
                today: Optional[date] = None) -> tuple[float, float]:
    """Return (start_ts, end_ts). An END earlier than START is taken to be after midnight."""
    d = parse_date(day, today)
    sh, sm = parse_clock(start)
    s = datetime(d.year, d.month, d.day, sh, sm)
    dur = parse_duration(end)
    if dur is not None:
        e = s + dur
    else:
        eh, em = parse_clock(end)
        e = datetime(d.year, d.month, d.day, eh, em)
        if e <= s:
            e += timedelta(days=1)
    if e <= s:
        raise ValueError("the block must be longer than zero minutes")
    if e - s > timedelta(hours=24):
        raise ValueError("the block can't be longer than 24 hours")
    return s.timestamp(), e.timestamp()


def overlaps(log: TimeLog, start: float, end: float,
             state: Optional[StateStore] = None) -> list[tuple[float, float, str]]:
    rows = list(log.rows())
    if state is not None and state["open_segment"]:
        seg = state["open_segment"]
        rows.append((seg["start"], max(seg.get("last_seen", seg["start"]), seg["start"]),
                     seg["project"] + " (in progress)"))
    return [(s, e, p) for s, e, p in rows if s < end and e > start]


def describe(start: float, end: float) -> str:
    s, e = datetime.fromtimestamp(start), datetime.fromtimestamp(end)
    end_txt = f"{e:%H:%M}" if e.date() == s.date() else f"{e:%Y-%m-%d %H:%M}"
    return f"{s:%a %Y-%m-%d %H:%M}–{end_txt} ({fmt_duration(end - start)} h)"


def describe_overlaps(rows) -> str:
    parts = []
    for s, e, p in rows[:3]:
        parts.append(f"{p} {datetime.fromtimestamp(s):%H:%M}–{datetime.fromtimestamp(e):%H:%M}")
    more = f" and {len(rows) - 3} more" if len(rows) > 3 else ""
    return "overlaps already-logged time: " + "; ".join(parts) + more

