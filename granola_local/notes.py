"""Live notepad: the rough bullets you type during the meeting."""

from __future__ import annotations

from typing import Any

Note = dict[str, Any]  # {"t": float, "text": str}


class Notepad:
    def __init__(self) -> None:
        self.notes: list[Note] = []

    def add(self, text: str, t: float) -> None:
        text = text.strip()
        if text:
            self.notes.append({"t": round(t, 2), "text": text})

    def as_markdown(self) -> str:
        if not self.notes:
            return ""
        return "\n".join(f"- {note['text']}" for note in self.notes) + "\n"


def parse_notes_file(content: str) -> list[Note]:
    """Read bullets from a plain-text/markdown file the user edited."""
    notes: list[Note] = []
    for line in content.splitlines():
        text = line.strip().lstrip("-*").strip()
        if text:
            notes.append({"t": 0.0, "text": text})
    return notes
