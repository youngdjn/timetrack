"""The single-instance GTK application that runs the tracker."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from .app import APP_ID, POLL_SECONDS, STATE_FILE, open_path  # noqa: E402
from .config import CONFIG_FILE, ConfigWatcher, ensure_config_file  # noqa: E402
from .manual import overlaps  # noqa: E402
from .storage import StateStore  # noqa: E402
from .tracker import Tracker  # noqa: E402
from .summary_ui import SummaryWindow  # noqa: E402
from .ui import AddBlockWindow, PromptWindow, Tray  # noqa: E402


class TimetrackApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID,
                         flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.tracker = None
        self.tray = None
        self.prompt_window = None
        self.summary_window = None
        self.config = None

    # ---- command line (runs in the primary instance) -----------------------------
    def do_command_line(self, cmdline):
        args = cmdline.get_arguments()
        cmd = args[1] if len(args) > 1 else "run"
        out = cmdline.print_literal if hasattr(cmdline, "print_literal") else cmdline.print_

        if cmd == "run":
            if self.tracker is None:
                self._start_tracker()
            else:
                out("timetrack is already running.\n")
            return 0

        running = self.tracker is not None
        if cmd == "quit":
            if running:
                self.quit_tracker()
                out("timetrack stopped.\n")
            else:
                out("timetrack is not running.\n")
            return 0

        if cmd in ("on", "off", "toggle"):
            if running:
                target = (not self.tracker.enabled) if cmd == "toggle" else (cmd == "on")
                self.tracker.set_enabled(target)
                out(self.tracker.status_text() + "\n")
            else:
                state = StateStore(STATE_FILE)
                target = (not state["enabled"]) if cmd == "toggle" else (cmd == "on")
                state["enabled"] = target
                state.save()
                out(f"Tracking will be {'on' if target else 'off'} when timetrack starts "
                    "(it is not running now; start it with `timetrack`).\n")
            return 0

        if cmd == "ask":
            if not running:
                out("timetrack is not running.\n")
                return 1
            if not self.tracker.enabled:
                out("Tracking is off; turn it on with `timetrack on`.\n")
                return 1
            self.tracker.ask_now()
            return 0

        if cmd == "summary-window":
            if not running:
                out("timetrack is not running; use `timetrack summary` for the text version.\n")
                return 1
            self._show_summary()
            return 0

        if cmd == "add":
            if not running:
                out("timetrack is not running; use `timetrack add PROJECT START END [DATE]`.\n")
                return 1
            self._show_add_block()
            return 0

        if cmd == "status":
            if running:
                t = self.tracker
                text = t.status_text()
                if t.mode == "active":
                    import time
                    mins = max(0, int((t.next_prompt_at - time.time()) / 60 + 0.5))
                    text += f" (next prompt in ~{mins} min)"
                out(text + "\n")
            else:
                state = StateStore(STATE_FILE)
                out(f"timetrack is not running (tracking is set to "
                    f"{'on' if state['enabled'] else 'off'}).\n")
            return 0
        return 2

    # ---- tracker ------------------------------------------------------------------------
    def _start_tracker(self):
        ensure_config_file()
        self.config = ConfigWatcher(CONFIG_FILE)
        self.tracker = Tracker(StateStore(STATE_FILE), self.config.get)
        self.tracker.on_show_prompt = self._show_prompt
        self.tracker.on_hide_prompt = self._hide_prompt
        self.tracker.on_change = self._update_tray
        self.tray = Tray({
            "ask": self.tracker.ask_now,
            "toggle": lambda: self.tracker.set_enabled(not self.tracker.enabled),
            "add_block": self._show_add_block,
            "summary": self._show_summary,
            "open_log": lambda: open_path(self.config.get().log_path),
            "open_config": lambda: open_path(CONFIG_FILE),
            "quit": self.quit_tracker,
        })
        self.hold()
        self.tracker.start()
        self._update_tray()
        GLib.timeout_add_seconds(POLL_SECONDS, self._tick)

    def _tick(self):
        if self.tracker is None:
            return False
        self.tracker.tick()
        self._update_tray()
        return True

    def _update_tray(self):
        if self.tray and self.tracker:
            self.tray.update(self.tracker.mode, self.tracker.status_text(),
                             self.tracker.current_project, self.config.get().show_project_in_panel)

    def _show_prompt(self, prompt):
        self._hide_prompt()
        self.prompt_window = PromptWindow(
            self, prompt, self.tracker.projects(),
            on_answer=self._on_answer, on_stop=self._on_stop)

    def _hide_prompt(self):
        if self.prompt_window is not None:
            w, self.prompt_window = self.prompt_window, None
            w.close_silently()

    def _on_answer(self, project, away):
        self.prompt_window = None
        self.tracker.answer(project, away)

    def _on_stop(self):
        self.prompt_window = None
        self.tracker.stop_from_prompt()

    def _show_add_block(self):
        t = self.tracker
        AddBlockWindow(self, t.projects(), t.last_project,
                       check=lambda s, e: overlaps(t.log, s, e, t.state),
                       on_add=lambda project, s, e: t.log.append(s, e, project))

    def _show_summary(self):
        if self.summary_window is not None:
            self.summary_window.refresh()
            self.summary_window.present()
            return

        def closed(*_):
            self.summary_window = None
        self.summary_window = SummaryWindow(self, lambda: (self.tracker.log, self.tracker.state))
        self.summary_window.connect("destroy", closed)

    def quit_tracker(self, *_):
        if self.tracker is not None:
            self.tracker.shutdown()
            self.tracker = None
            self._hide_prompt()
            self.release()
        self.quit()
        return GLib.SOURCE_REMOVE
