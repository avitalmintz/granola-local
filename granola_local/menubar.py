"""macOS menu bar app (rumps): start/stop meetings from the status bar.

Notes typed during the meeting go in ~/GranolaLocal/current-notes.md (opened
in your editor when the meeting starts); they're read when the meeting stops.
"""

from __future__ import annotations

import subprocess
import threading
from pathlib import Path

from . import store
from .config import load_config, meetings_dir
from .enhance import enhance
from .notes import parse_notes_file
from .session import MeetingSession

IDLE = "GL"
RECORDING = "GL REC"
BUSY = "GL ..."


def run() -> None:
    import rumps

    from .transcribe import Transcriber

    cfg = load_config()
    transcriber = Transcriber(cfg)
    state: dict = {"session": None}
    notes_file = meetings_dir().parent / "current-notes.md"

    app = rumps.App("Granola Local", title=IDLE, quit_button="Quit Granola Local")
    toggle_item = rumps.MenuItem("Start meeting")
    model_item = rumps.MenuItem(f"Model: {cfg.get('model')} (local)")
    app.menu = [toggle_item, model_item]

    def start_meeting(_sender) -> None:  # noqa: ANN001
        session = MeetingSession(cfg, transcriber=transcriber)
        try:
            session.start()
        except Exception as exc:
            rumps.notification("Granola Local", "Could not start capture", str(exc))
            return
        state["session"] = session
        notes_file.parent.mkdir(parents=True, exist_ok=True)
        notes_file.write_text("")
        subprocess.run(["open", str(notes_file)], check=False)
        app.title = RECORDING
        toggle_item.title = "Stop meeting & enhance"

    def stop_meeting(_sender) -> None:  # noqa: ANN001
        session = state.pop("session", None)
        if session is None:
            return
        app.title = BUSY
        toggle_item.title = "Start meeting"

        def work() -> None:
            try:
                timeline = session.stop()
                notes = parse_notes_file(notes_file.read_text()) if notes_file.exists() else []
                enhanced, tier = enhance(notes, timeline, cfg)
                path = store.new_meeting_dir()
                store.save_meeting(path, timeline, notes, enhanced)
                subprocess.run(["open", str(path / "enhanced.md")], check=False)
                rumps.notification(
                    "Granola Local", "Meeting notes ready", f"{path.name} (via {tier})"
                )
            except Exception as exc:
                rumps.notification("Granola Local", "Enhance failed", str(exc))
            finally:
                app.title = IDLE

        threading.Thread(target=work, daemon=True).start()

    def toggle(sender) -> None:  # noqa: ANN001
        if state.get("session") is None:
            start_meeting(sender)
        else:
            stop_meeting(sender)

    toggle_item.set_callback(toggle)

    # Warm the Whisper model so the first chunk transcribes quickly.
    threading.Thread(target=lambda: transcriber.model, daemon=True).start()

    app.run()
