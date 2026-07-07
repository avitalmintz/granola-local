"""Enhance notes: merge your rough bullets with the transcript.

Two tiers, same output shape:

1. LLM tier (Ollama, fully local): your bullets are the skeleton, the
   transcript is context; the model expands each bullet, then adds decisions,
   action items, and key quotes.
2. Deterministic tier (no LLM anywhere): each bullet is matched to transcript
   segments by word overlap and shown with its supporting quotes; decision- and
   action-flavored sentences are surfaced by phrase heuristics.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any

from .notes import Note
from .session import Entry

_STOPWORDS = frozenset(
    "a an and are as at be but by for from had has have i if in is it its me my "
    "of on or our so that the their them they this to was we were what when who "
    "will with you your".split()
)

_ACTION_MARKERS = (
    "i'll", "i will", "we'll", "we will", "you'll", "you will", "let's",
    "action item", "follow up", "to do", "need to", "needs to", "should",
    "by monday", "by tuesday", "by wednesday", "by thursday", "by friday",
    "next week", "tomorrow",
)
_DECISION_MARKERS = (
    "decided", "decision", "we agreed", "agreed to", "let's go with",
    "we're going with", "going to go with", "final call", "settled on",
)

_LLM_PROMPT = """You are an expert note-taker. A meeting just ended.

The participant typed these rough notes during the meeting (their skeleton — \
every bullet matters and must appear, expanded, in your output):

{notes}

Full transcript (speaker-labeled):

{transcript}

Write the final meeting notes in Markdown with exactly these sections:
# Summary — 2-3 sentences.
## Your notes, expanded — each of the participant's bullets as a bold line, \
followed by 1-3 sentences of context from the transcript.
## Decisions — bullet list (omit section if none).
## Action items — bullet list with owner when identifiable (omit if none).
## Key quotes — up to 3 short verbatim quotes with speaker (omit if none).

Use only information from the notes and transcript. No invented facts. \
Reply with the Markdown only."""


def transcript_markdown(timeline: list[Entry]) -> str:
    lines = []
    for entry in timeline:
        minutes, seconds = divmod(int(entry["t0"]), 60)
        lines.append(f"[{minutes:02d}:{seconds:02d}] {entry['speaker']}: {entry['text']}")
    return "\n".join(lines)


def _words(text: str) -> set[str]:
    return {
        w for w in re.findall(r"[a-z0-9']+", text.lower()) if w not in _STOPWORDS
    }


def _match_segments(note: Note, timeline: list[Entry], top_n: int = 2) -> list[Entry]:
    note_words = _words(note["text"])
    if not note_words:
        return []
    scored = []
    for entry in timeline:
        overlap = len(note_words & _words(entry["text"]))
        if overlap:
            scored.append((overlap, entry["t0"], entry))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [entry for _, _, entry in scored[:top_n]]


def _flagged(timeline: list[Entry], markers: tuple[str, ...]) -> list[Entry]:
    hits = []
    for entry in timeline:
        lowered = " " + entry["text"].lower() + " "
        if any(marker in lowered for marker in markers):
            hits.append(entry)
    return hits


def enhance_fallback(notes: list[Note], timeline: list[Entry]) -> str:
    """Deterministic, fully-offline enhancement."""
    out = ["# Meeting notes", ""]

    if notes:
        out += ["## Your notes, expanded", ""]
        for note in notes:
            out.append(f"- **{note['text']}**")
            for entry in _match_segments(note, timeline):
                out.append(f"  - {entry['speaker']}: “{entry['text']}”")
        out.append("")

    decisions = _flagged(timeline, _DECISION_MARKERS)
    if decisions:
        out += ["## Decisions", ""]
        out += [f"- {e['speaker']}: {e['text']}" for e in decisions[:5]]
        out.append("")

    actions = _flagged(timeline, _ACTION_MARKERS)
    if actions:
        out += ["## Action items", ""]
        out += [f"- {e['speaker']}: {e['text']}" for e in actions[:8]]
        out.append("")

    out += ["## Transcript", "", transcript_markdown(timeline), ""]
    return "\n".join(out)


def enhance_llm(notes: list[Note], timeline: list[Entry], cfg: dict[str, Any]) -> str | None:
    """Enhance via local Ollama. Returns None on any failure (caller falls back)."""
    settings = cfg.get("llm", {})
    if not settings.get("enabled", True):
        return None
    notes_md = "\n".join(f"- {n['text']}" for n in notes) or "(no typed notes)"
    prompt = _LLM_PROMPT.format(notes=notes_md, transcript=transcript_markdown(timeline))
    payload = json.dumps(
        {
            "model": settings.get("model", "llama3.2:3b"),
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0.2},
        }
    ).encode()
    request = urllib.request.Request(
        settings.get("url", "http://localhost:11434").rstrip("/") + "/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=settings.get("timeout", 120)) as resp:
            body = json.loads(resp.read().decode())
        text = (body.get("response") or "").strip()
        return text or None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return None


def enhance(notes: list[Note], timeline: list[Entry], cfg: dict[str, Any]) -> tuple[str, str]:
    """Returns (markdown, tier) where tier is "llm" or "fallback"."""
    result = enhance_llm(notes, timeline, cfg)
    if result is not None:
        return result, "llm"
    return enhance_fallback(notes, timeline), "fallback"
