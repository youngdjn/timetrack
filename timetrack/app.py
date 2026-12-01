"""Entry point: the background app (Gtk.Application) and the command-line interface."""

from __future__ import annotations

import signal
import subprocess
import sys

from . import __version__
from .config import CONFIG_FILE, STATE_DIR, ConfigWatcher, ensure_config_file
from .report import PERIOD_HELP, format_report, format_summary
from .storage import StateStore, TimeLog

APP_ID = "io.github.youngdjn.Timetrack"
POLL_SECONDS = 5
STATE_FILE = STATE_DIR / "state.json"

USAGE = f"""\
usage: timetrack [command]

Commands:
  (none) | run     start the background tracker (normally started at login)
  on               turn prompting/recording on
  off              turn prompting/recording off (stays off across reboots)
  toggle           switch between on and off
  ask              show the "what are you working on?" prompt now
  status           show whether tracking is on and the current project
  add              open the "Add time block" form
  add PROJECT START END [DATE]
                   log a block of time by hand, e.g. add Meeting 14:00 15:30
                   (END may be a duration like 45m; DATE defaults to today)
  summary          hours and percent per project for today and this week
  summary --window open the summary window with the two-week bar chart
  report [PERIOD]  hours and percent per project; PERIOD = {PERIOD_HELP}
                   (default: today)
  quit             stop the background tracker (it restarts at next login)
  version          print the version
"""


def _report(args) -> int:
    cfg = ConfigWatcher(CONFIG_FILE).get()
    try:
        print(format_report(TimeLog(cfg.log_path), args[0] if args else "today",
                            StateStore(STATE_FILE)))
    except ValueError as e:
        print(f"timetrack: {e}", file=sys.stderr)
        return 2
    return 0


def _add(args) -> int:
    from .manual import ADD_HELP, describe, describe_overlaps, overlaps, parse_block
    if args[:1] in (["-h"], ["--help"]):
        print(ADD_HELP, end="")
        return 0
    if len(args) not in (3, 4):
        print(ADD_HELP, end="", file=sys.stderr)
        return 2
    project = args[0].strip()
    if not project:
        print("timetrack: project name can't be empty", file=sys.stderr)
        return 2
    try:
        start, end = parse_block(args[1], args[2], args[3] if len(args) == 4 else "today")
    except ValueError as e:
        print(f"timetrack: {e}", file=sys.stderr)
        return 2
    log = TimeLog(ConfigWatcher(CONFIG_FILE).get().log_path)
    clash = overlaps(log, start, end, StateStore(STATE_FILE))
    log.append(start, end, project)
    print(f"Added {project}: {describe(start, end)}")
    if clash:
        print(f"Warning: this {describe_overlaps(clash)}. "
              "Edit the log file if that's not what you want.")
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv if argv is None else argv)
    args = argv[1:]
    cmd = args[0] if args else "run"
    if cmd in ("-h", "--help", "help"):
        print(USAGE, end="")
        return 0
    if cmd in ("version", "--version"):
        print(__version__)
        return 0
    if cmd == "summary" and len(args) == 1:
        cfg = ConfigWatcher(CONFIG_FILE).get()
        print(format_summary(TimeLog(cfg.log_path), StateStore(STATE_FILE)))
        return 0
    if cmd == "summary":
        if args[1] not in ("--window", "-w"):
            print("usage: timetrack summary [--window]", file=sys.stderr)
            return 2
        cmd = "summary-window"
    if cmd == "report":
        return _report(args[1:])
    if cmd == "add" and len(args) > 1:
        return _add(args[1:])
    if cmd not in ("run", "on", "off", "toggle", "ask", "status", "quit", "add",
                   "summary-window"):
        print(f"timetrack: unknown command '{cmd}'\n\n{USAGE}", file=sys.stderr, end="")
        return 2

    # Everything else goes through the single-instance GTK application, so that
    # commands reach the running tracker.
    from gi.repository import GLib

    from .gtk_app import TimetrackApp
    app = TimetrackApp()
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, app.quit_tracker)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, app.quit_tracker)
    return app.run([argv[0], cmd])


def open_path(path) -> None:
    try:
        subprocess.Popen(["xdg-open", str(path)])
    except OSError as e:
        print(f"timetrack: could not open {path}: {e}")


__all__ = ["main", "APP_ID", "POLL_SECONDS", "STATE_FILE", "open_path", "ensure_config_file"]
