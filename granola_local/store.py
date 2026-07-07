"""Meeting storage: ~/GranolaLocal/meetings/<stamp>/ (text only, no audio)."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from .config import meetings_dir
from .notes import Note
from .session import Entry


def new_meeting_dir(stamp: str | None = None) -> Path:
    stamp = stamp or time.strftime("%Y-%m-%d-%H%M%S")
    path = meetings_dir() / stamp
    path.mkdir(parents=True, exist_ok=True)
    return path


def save_meeting(
    path: Path,
    timeline: list[Entry],
    notes: list[Note],
    enhanced: str | None = None,
    title: str | None = None,
) -> None:
    meta: dict[str, Any] = {
        "title": title or path.name,
        "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "n_segments": len(timeline),
        "n_notes": len(notes),
    }
    (path / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    with (path / "transcript.jsonl").open("w") as fh:
        for entry in timeline:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    notes_md = "\n".join(f"- {n['text']}" for n in notes)
    (path / "notes.md").write_text(notes_md + ("\n" if notes_md else ""))
    if enhanced is not None:
        (path / "enhanced.md").write_text(enhanced + "\n")


def load_timeline(path: Path) -> list[Entry]:
    timeline: list[Entry] = []
    transcript = path / "transcript.jsonl"
    if transcript.exists():
        for line in transcript.read_text().splitlines():
            if line.strip():
                timeline.append(json.loads(line))
    return timeline


def load_notes(path: Path) -> list[Note]:
    from .notes import parse_notes_file

    notes_file = path / "notes.md"
    if not notes_file.exists():
        return []
    return parse_notes_file(notes_file.read_text())


def list_meetings() -> list[Path]:
    root = meetings_dir()
    if not root.exists():
        return []
    return sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name)


def resolve_meeting(ref: str | None) -> Path:
    """None or "last" -> most recent meeting; otherwise a stamp/dir name."""
    meetings = list_meetings()
    if ref in (None, "last", "latest"):
        if not meetings:
            raise SystemExit("No meetings recorded yet.")
        return meetings[-1]
    path = meetings_dir() / ref
    if not path.is_dir():
        raise SystemExit(f"No meeting named '{ref}'. Try `granola-local list`.")
    return path
