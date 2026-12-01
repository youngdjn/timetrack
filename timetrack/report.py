"""Summaries of the time log."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import Optional

from .storage import StateStore, TimeLog

PERIOD_HELP = ("today | yesterday | week | lastweek | month | all | "
               "YYYY-MM-DD | YYYY-MM-DD..YYYY-MM-DD")


def period_range(period: str, today: Optional[date] = None):
    """Return (start_ts, end_ts, label) for a period name."""
    today = today or date.today()

    def ts(d: date) -> float:
        return datetime.combine(d, time.min).timestamp()

    p = period.strip().lower()
    if p == "today":
        return ts(today), ts(today + timedelta(1)), f"Today ({today})"
    if p == "yesterday":
        y = today - timedelta(1)
        return ts(y), ts(today), f"Yesterday ({y})"
    if p == "week":
        start = today - timedelta(today.weekday())
        return ts(start), ts(today + timedelta(1)), f"This week (since {start})"
    if p == "lastweek":
        start = today - timedelta(today.weekday() + 7)
        return ts(start), ts(start + timedelta(7)), f"Last week ({start} .. {start + timedelta(6)})"
    if p == "month":
        start = today.replace(day=1)
        return ts(start), ts(today + timedelta(1)), f"This month (since {start})"
    if p == "all":
        return float("-inf"), float("inf"), "All time"
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})(?:\.\.(\d{4}-\d{2}-\d{2}))?", p)
    if m:
        a = date.fromisoformat(m.group(1))
        b = date.fromisoformat(m.group(2)) if m.group(2) else a
        label = str(a) if a == b else f"{a} .. {b}"
        return ts(a), ts(b + timedelta(1)), label
    raise ValueError(f"unknown period '{period}' (use {PERIOD_HELP})")


def totals(log: TimeLog, start: float, end: float, state: Optional[StateStore] = None):
    out: dict[str, float] = defaultdict(float)
    segments = list(log.rows())
    if state is not None and state["open_segment"]:
        seg = state["open_segment"]
        segments.append((seg["start"], seg.get("last_seen", seg["start"]), seg["project"]))
    for s, e, project in segments:
        overlap = min(e, end) - max(s, start)
        if overlap > 0:
            out[project] += overlap
    return dict(out)


def fmt_duration(seconds: float) -> str:
    minutes = int(round(seconds / 60))
    return f"{minutes // 60}:{minutes % 60:02d}"


def format_breakdown(t: dict[str, float], label: str) -> str:
    """One row per project: hours (nearest tenth) and percent of the period's total."""
    lines = [label]
    total = sum(t.values())
    if total <= 0:
        lines.append("  (no time recorded)")
        return "\n".join(lines)
    width = max([len(p) for p in t] + [len("Total")])
    lines.append(f"  {'Project':<{width}}  {'Hours':>6}  {'%':>4}")
    for project, secs in sorted(t.items(), key=lambda kv: kv[1], reverse=True):
        lines.append(f"  {project:<{width}}  {secs / 3600:>6.1f}  {100 * secs / total:>3.0f}%")
    lines.append(f"  {'-' * width}  {'-' * 6}  {'-' * 4}")
    lines.append(f"  {'Total':<{width}}  {total / 3600:>6.1f}  100%")
    return "\n".join(lines)


def format_report(log: TimeLog, period: str = "today", state: Optional[StateStore] = None) -> str:
    start, end, label = period_range(period)
    return format_breakdown(totals(log, start, end, state), label)


def format_summary(log: TimeLog, state: Optional[StateStore] = None) -> str:
    """Today and this week, one after the other."""
    return "\n\n".join(format_report(log, p, state) for p in ("today", "week"))


def daily_totals(log: TimeLog, first_day: date, days: int,
                 state: Optional[StateStore] = None) -> list[tuple[date, dict[str, float]]]:
    """Per-day project totals (seconds) for `days` days starting at `first_day`."""
    segments = list(log.rows())
    if state is not None and state["open_segment"]:
        seg = state["open_segment"]
        segments.append((seg["start"], seg.get("last_seen", seg["start"]), seg["project"]))
    out = []
    for i in range(days):
        d = first_day + timedelta(i)
        start = datetime.combine(d, time.min).timestamp()
        end = datetime.combine(d + timedelta(1), time.min).timestamp()
        day: dict[str, float] = defaultdict(float)
        for s, e, project in segments:
            overlap = min(e, end) - max(s, start)
            if overlap > 0:
                day[project] += overlap
        out.append((d, dict(day)))
    return out
