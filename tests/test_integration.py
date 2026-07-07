"""Integration: a synthetic two-speaker meeting through the real Whisper model.

The WAVs are committed (generated with espeak-ng): "Me" discusses caching,
"Them" reports the dashboard being slow. GRANOLA_TEST_MODEL may point at a
local CTranslate2 model directory when Hugging Face is unreachable.
"""

import copy
import os
import wave
from pathlib import Path

import numpy as np
import pytest

from granola_local.config import DEFAULTS
from granola_local.enhance import enhance
from granola_local.session import MeetingSession
from granola_local.transcribe import Transcriber

DATA = Path(__file__).parent / "data"


def _load(name):
    with wave.open(str(DATA / name), "rb") as wav:
        assert wav.getframerate() == 16000 and wav.getnchannels() == 1
        frames = wav.readframes(wav.getnframes())
    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0


@pytest.fixture()
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("GRANOLA_LOCAL_DATA_DIR", str(tmp_path))
    config = copy.deepcopy(DEFAULTS)
    config["model"] = os.environ.get("GRANOLA_TEST_MODEL", "tiny")
    config["llm"]["enabled"] = False
    config["sources"] = {"Me": None, "Them": None}
    return config


@pytest.mark.integration
class TestTwoSpeakerMeeting:
    def test_full_meeting_flow(self, cfg):
        session = MeetingSession(cfg, transcriber=Transcriber(cfg))
        session.feed_source("Them", _load("them.wav"))
        session.feed_source("Me", _load("me.wav"))
        timeline = session.finish_offline()

        assert {e["speaker"] for e in timeline} == {"Me", "Them"}
        full = " ".join(e["text"] for e in timeline).lower()
        # Robust anchor phrases (the tiny model garbles homophones like
        # "cache"/"cash" on synthetic voices; that's model quality, not a bug).
        assert "dashboard" in full
        assert "friday" in full
        me_text = " ".join(e["text"] for e in timeline if e["speaker"] == "Me").lower()
        them_text = " ".join(e["text"] for e in timeline if e["speaker"] == "Them").lower()
        assert "pricing" in me_text          # said only by "Me"
        assert "profiling" in them_text       # said only by "Them"

        notes = [{"t": 1.0, "text": "dashboard slow for big accounts"}]
        enhanced, tier = enhance(notes, timeline, cfg)
        assert tier == "fallback"
        assert "**dashboard slow for big accounts**" in enhanced
        assert "## Transcript" in enhanced

    def test_from_files_cli(self, cfg, tmp_path, monkeypatch, capsys):
        from granola_local import cli

        monkeypatch.setenv("GRANOLA_LOCAL_CONFIG", str(tmp_path / "nonexistent.json"))
        monkeypatch.setattr(
            "granola_local.cli.load_config", lambda: cfg
        )
        notes_file = tmp_path / "bullets.md"
        notes_file.write_text("- dashboard slow\n")
        rc = cli.main(
            [
                "from-files",
                f"Them={DATA / 'them.wav'}",
                f"Me={DATA / 'me.wav'}",
                "--notes",
                str(notes_file),
            ]
        )
        assert rc == 0
        out = capsys.readouterr().out
        assert "Meeting saved" in out and "dashboard slow" in out
