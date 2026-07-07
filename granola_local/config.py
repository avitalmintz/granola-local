"""Configuration: defaults merged with ~/.config/granola-local/config.json."""

from __future__ import annotations

import json
import os
from copy import deepcopy
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    # Transcription
    "model": "base",             # tiny | base | small | medium | large-v3, or a CT2 dir
    "language": None,             # None = auto-detect
    "compute_type": "int8",
    "beam_size": 5,
    "sample_rate": 16000,
    # Capture: named sources -> sounddevice device (None = default input).
    # On a Mac with BlackHole installed, set "Them" to the BlackHole device
    # name so the other side of the call is captured and labeled.
    "sources": {
        "Me": None,
        # "Them": "BlackHole 2ch",
    },
    "chunk_seconds": 15,          # target chunk length for live transcription
    "keep_audio": False,          # Granola-style: drop audio after transcription
    # Enhancement via a local LLM (Ollama). Falls back to the deterministic
    # extractive enhancer when disabled or unreachable.
    "llm": {
        "enabled": True,
        "url": "http://localhost:11434",
        "model": "llama3.2:3b",
        "timeout": 120,
    },
}


def config_path() -> Path:
    override = os.environ.get("GRANOLA_LOCAL_CONFIG")
    if override:
        return Path(override)
    return Path.home() / ".config" / "granola-local" / "config.json"


def meetings_dir() -> Path:
    override = os.environ.get("GRANOLA_LOCAL_DATA_DIR")
    if override:
        return Path(override) / "meetings"
    return Path.home() / "GranolaLocal" / "meetings"


def load_config() -> dict[str, Any]:
    cfg = deepcopy(DEFAULTS)
    path = config_path()
    if path.exists():
        try:
            user = json.loads(path.read_text())
        except (json.JSONDecodeError, OSError) as exc:
            raise SystemExit(f"Could not read config {path}: {exc}") from exc
        for key, value in user.items():
            if isinstance(value, dict) and isinstance(cfg.get(key), dict):
                cfg[key].update(value)
            else:
                cfg[key] = value
    return cfg


def write_default_config(force: bool = False) -> Path:
    path = config_path()
    if path.exists() and not force:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(DEFAULTS, indent=2) + "\n")
    return path
