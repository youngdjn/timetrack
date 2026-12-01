"""Summary window: today / this-week breakdowns and a two-week stacked bar chart."""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Callable

import gi

gi.require_version("Gtk", "3.0")
gi.require_foreign("cairo")  # needs python3-gi-cairo
from gi.repository import GLib, Gtk, Pango  # noqa: E402

from .report import daily_totals, format_breakdown, totals, period_range  # noqa: E402

# Categorical slots in fixed order (validated for adjacent-pair colour-blind separation),
# light and dark steps. More than 8 projects: the smallest fold into "Other".
SERIES_LIGHT = ["#257de0", "#f47230", "#00b894", "#f2a600",
                "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
SERIES_DARK = ["#338ced", "#e76624", "#00a888", "#d28e05",
               "#e24d8b", "#0aac23", "#9887ef", "#eb6263"]
OTHER_LIGHT, OTHER_DARK = "#9c9c9c", "#6b6b6b"
OTHER = "Other"

DAYS = 14
GAP = 2          # px of surface between stacked segments
RADIUS = 4       # rounded data-end of each bar
LEFT, RIGHT, TOP, BOTTOM = 44, 12, 22, 52


def _rgb(hex_color: str):
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _nice_step(max_hours: float) -> float:
    for step in (0.5, 1, 2, 4, 5, 10, 20):
        if max_hours / step <= 6:
            return step
    return 50


def assign_series(days: list[tuple[date, dict[str, float]]]):
    """Order projects by two-week total (largest first); fold the tail into Other.
    Returns (ordered names, mapping project -> series name)."""
    grand: dict[str, float] = {}
    for _d, t in days:
        for p, s in t.items():
            grand[p] = grand.get(p, 0) + s
    order = sorted(grand, key=lambda p: grand[p], reverse=True)
    if len(order) <= len(SERIES_LIGHT):
        return order, {p: p for p in order}
    keep = order[:len(SERIES_LIGHT) - 1]
    mapping = {p: (p if p in keep else OTHER) for p in order}
    return keep + [OTHER], mapping


class StackedDays(Gtk.DrawingArea):
    def __init__(self):
        super().__init__()
        self.set_size_request(720, 300)
        self.days: list[tuple[date, dict[str, float]]] = []
        self.series: list[str] = []
        self.colors: dict[str, str] = {}
        self.mapping: dict[str, str] = {}
        self.today = date.today()
        self._bars = []  # (x0, x1, day, {series: secs}) for tooltips
        self.connect("draw", self._draw)
        self.set_has_tooltip(True)
        self.connect("query-tooltip", self._tooltip)

    def set_data(self, days, series, mapping, colors, today):
        self.days, self.series, self.mapping = days, series, mapping
        self.colors, self.today = colors, today
        self.queue_draw()

    def _ink(self):
        c = self.get_style_context().get_color(Gtk.StateFlags.NORMAL)
        return c.red, c.green, c.blue

    def _draw(self, _w, cr):
        w, h = self.get_allocated_width(), self.get_allocated_height()
        ink = self._ink()
        sc = self.get_style_context()
        bg = sc.lookup_color("theme_base_color")
        surface = (bg[1].red, bg[1].green, bg[1].blue) if bg[0] else (1, 1, 1)
        cr.set_source_rgb(*surface)
        cr.paint()

        plot_w, plot_h = w - LEFT - RIGHT, h - TOP - BOTTOM
        day_totals = [sum(t.values()) / 3600 for _d, t in self.days]
        max_h = max(day_totals + [1.0])
        step = _nice_step(max_h)
        y_max = math.ceil(max_h / step) * step

        def y_of(hours):
            return TOP + plot_h * (1 - hours / y_max)

        # Grid and y labels (recessive).
        cr.select_font_face("Sans", 0, 0)
        cr.set_font_size(11)
        cr.set_line_width(1)
        v = 0.0
        while v <= y_max + 1e-9:
            y = round(y_of(v)) + 0.5
            cr.set_source_rgba(*ink, 0.12 if v else 0.35)
            cr.move_to(LEFT, y)
            cr.line_to(w - RIGHT, y)
            cr.stroke()
            label = f"{v:g} h"
            ext = cr.text_extents(label)
            cr.set_source_rgba(*ink, 0.6)
            cr.move_to(LEFT - 6 - ext.width, y + ext.height / 2 - 1)
            cr.show_text(label)
            v += step

        # Two weeks with a wider gap between them.
        week_gap = 18
        slot = (plot_w - week_gap) / DAYS
        bar_w = max(6.0, min(40.0, slot * 0.62))
        self._bars = []
        for i, ((d, t), total_h) in enumerate(zip(self.days, day_totals)):
            cx = LEFT + slot * (i + 0.5) + (week_gap if i >= 7 else 0)
            x0, x1 = cx - bar_w / 2, cx + bar_w / 2
            grouped: dict[str, float] = {}
            for p, secs in t.items():
                key = self.mapping.get(p, OTHER)
                grouped[key] = grouped.get(key, 0) + secs
            self._bars.append((cx - slot / 2, cx + slot / 2, d, t))

            segs = [(s, grouped[s] / 3600) for s in self.series if grouped.get(s, 0) > 0]
            base = 0.0
            for k, (s, hours) in enumerate(segs):
                y_bottom = y_of(base) - (GAP if k else 0)
                y_top = y_of(base + hours)
                base += hours
                if y_bottom - y_top < 0.5:
                    continue
                cr.set_source_rgb(*_rgb(self.colors[s]))
                if k == len(segs) - 1:  # top segment: rounded data-end
                    r = min(RADIUS, bar_w / 2, y_bottom - y_top)
                    cr.new_path()
                    cr.move_to(x0, y_bottom)
                    cr.line_to(x0, y_top + r)
                    cr.arc(x0 + r, y_top + r, r, math.pi, 1.5 * math.pi)
                    cr.arc(x1 - r, y_top + r, r, 1.5 * math.pi, 2 * math.pi)
                    cr.line_to(x1, y_bottom)
                    cr.close_path()
                else:
                    cr.rectangle(x0, y_top, bar_w, y_bottom - y_top)
                cr.fill()

            # Daily total above the bar.
            if total_h > 0:
                label = f"{total_h:.1f}"
                ext = cr.text_extents(label)
                cr.set_source_rgba(*ink, 0.75)
                cr.move_to(cx - ext.width / 2, y_of(total_h) - 5)
                cr.show_text(label)

            # Day labels; today in bold.
            is_today = d == self.today
            cr.select_font_face("Sans", 0, 1 if is_today else 0)
            for line, dy in ((d.strftime("%a"), 16), (str(d.day), 30)):
                ext = cr.text_extents(line)
                cr.set_source_rgba(*ink, 0.9 if is_today else 0.6)
                cr.move_to(cx - ext.width / 2, TOP + plot_h + dy)
                cr.show_text(line)
            cr.select_font_face("Sans", 0, 0)

        # Dashed divider between the two weeks, through the plot and the day labels.
        x_div = round(LEFT + slot * 7 + week_gap / 2) + 0.5
        cr.save()
        cr.set_source_rgba(*ink, 0.35)
        cr.set_line_width(1)
        cr.set_dash([4, 4])
        cr.move_to(x_div, TOP - 6)
        cr.line_to(x_div, h - 4)
        cr.stroke()
        cr.restore()

        # Week captions.
        for k, caption in enumerate(("Last week", "This week")):
            x_mid = LEFT + slot * (3.5 + 7 * k) + slot * 0.5 + (week_gap if k else 0)
            ext = cr.text_extents(caption)
            cr.set_source_rgba(*ink, 0.75)
            cr.move_to(x_mid - ext.width / 2, h - 6)
            cr.show_text(caption)

    def _tooltip(self, _w, x, _y, _kb, tip):
        for x0, x1, d, t in self._bars:
            if x0 <= x < x1:
                total = sum(t.values())
                head = f"<b>{d:%a %d %b}</b> — {total / 3600:.1f} h"
                rows = [f"{GLib.markup_escape_text(p)}: {s / 3600:.1f} h ({100 * s / total:.0f}%)"
                        for p, s in sorted(t.items(), key=lambda kv: kv[1], reverse=True)]
                tip.set_markup("\n".join([head] + (rows or ["No time recorded"])))
                return True
        return False


class Legend(Gtk.FlowBox):
    def __init__(self):
        super().__init__(selection_mode=Gtk.SelectionMode.NONE, column_spacing=14,
                         row_spacing=4, max_children_per_line=8)

    def set_items(self, items: list[tuple[str, str]]):
        for c in self.get_children():
            self.remove(c)
        for name, color in items:
            box = Gtk.Box(spacing=6)
            sw = Gtk.DrawingArea()
            sw.set_size_request(12, 12)
            sw.set_valign(Gtk.Align.CENTER)
            rgb = _rgb(color)

            def draw(_w, cr, rgb=rgb):
                cr.set_source_rgb(*rgb)
                cr.rectangle(0, 0, 12, 12)
                cr.fill()
            sw.connect("draw", draw)
            lab = Gtk.Label(label=name)
            lab.set_ellipsize(Pango.EllipsizeMode.END)
            lab.set_max_width_chars(24)
            box.pack_start(sw, False, False, 0)
            box.pack_start(lab, False, False, 0)
            self.add(box)
        self.show_all()


class SummaryWindow(Gtk.Window):
    def __init__(self, app, get_data: Callable[[], tuple]):
        """get_data() -> (TimeLog, StateStore)"""
        super().__init__(application=app, title="Timetrack summary")
        self.get_data = get_data
        self.set_icon_name("preferences-system-time-symbolic")
        self.set_default_size(780, 680)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        outer.set_border_width(12)
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.add(outer)
        self.add(scroller)

        title = Gtk.Label(xalign=0)
        title.set_markup("<b>Hours per day — last week and this week</b>")
        outer.pack_start(title, False, False, 0)
        self.chart = StackedDays()
        outer.pack_start(self.chart, False, False, 0)
        self.legend = Legend()
        outer.pack_start(self.legend, False, False, 0)
        outer.pack_start(Gtk.Separator(), False, False, 6)

        cols = Gtk.Box(spacing=24, homogeneous=True)
        self.today_view = self._text_view()
        self.week_view = self._text_view()
        cols.pack_start(self.today_view, True, True, 0)
        cols.pack_start(self.week_view, True, True, 0)
        outer.pack_start(cols, False, False, 0)

        self.refresh()
        self._timer = GLib.timeout_add_seconds(60, self._tick)
        self.connect("destroy", lambda *_: GLib.source_remove(self._timer))
        self.show_all()
        self.present()

    @staticmethod
    def _text_view():
        v = Gtk.TextView(editable=False, cursor_visible=False, monospace=True)
        v.set_left_margin(4)
        v.set_wrap_mode(Gtk.WrapMode.NONE)
        return v

    def _tick(self):
        self.refresh()
        return True

    def _dark(self) -> bool:
        c = self.get_style_context().get_color(Gtk.StateFlags.NORMAL)
        return (0.2126 * c.red + 0.7152 * c.green + 0.0722 * c.blue) > 0.5

    def refresh(self):
        log, state = self.get_data()
        today = date.today()
        first = today - timedelta(days=today.weekday() + 7)
        days = daily_totals(log, first, DAYS, state)
        series, mapping = assign_series(days)
        dark = self._dark()
        pal = SERIES_DARK if dark else SERIES_LIGHT
        colors = {}
        for i, s in enumerate(series):
            colors[s] = (OTHER_DARK if dark else OTHER_LIGHT) if s == OTHER else pal[i]
        self.chart.set_data(days, series, mapping, colors, today)
        self.legend.set_items([(s, colors[s]) for s in series])

        for view, period in ((self.today_view, "today"), (self.week_view, "week")):
            start, end, label = period_range(period)
            view.get_buffer().set_text(format_breakdown(totals(log, start, end, state), label))

