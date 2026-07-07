"""Unit tests: chunker, session merge, notes, store."""

import copy

import numpy as np
import pytest

from granola_local.audio import ChunkedRecorder, quietest_cut
from granola_local.config import DEFAULTS
from granola_local.notes import Notepad, parse_notes_file
from granola_local.session import MeetingSession


@pytest.fixture()
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("GRANOLA_LOCAL_DATA_DIR", str(tmp_path))
    config = copy.deepcopy(DEFAULTS)
    config["llm"]["enabled"] = False
    return config


class FakeTranscriber:
    """Deterministic 'transcription': one segment naming the chunk length."""

    def __init__(self):
        self.calls = []

    def transcribe(self, samples):
        from granola_local.transcribe import Segment

        self.calls.append(len(samples))
        seconds = len(samples) / 16000
        return [Segment(0.0, seconds, f"chunk of {round(seconds)}s")]


class TestChunker:
    def test_quietest_cut_prefers_silence(self):
        rate = 16000
        loud = np.ones(rate, dtype=np.float32)
        quiet = np.zeros(rate // 2, dtype=np.float32)
        samples = np.concatenate([loud, quiet, loud])
        cut = quietest_cut(samples, rate, tail_seconds=2.5)
        assert rate <= cut <= rate + rate // 2  # inside the quiet gap

    def test_emits_chunks_at_target_size(self):
        chunks = []
        rec = ChunkedRecorder(
            "Me", lambda name, c: chunks.append((name, c)), chunk_seconds=1.0
        )
        for _ in range(3):  # 3 x 0.5s
            rec.feed(np.random.default_rng(0).random(8000).astype(np.float32))
        assert len(chunks) >= 1
        name, (samples, t0) = chunks[0]
        assert name == "Me" and t0 == 0.0 and len(samples) > 0

    def test_stop_flushes_remainder(self):
        chunks = []
        rec = ChunkedRecorder("Me", lambda name, c: chunks.append(c), chunk_seconds=60)
        rec.feed(np.ones(1000, dtype=np.float32))
        rec.stop()
        assert len(chunks) == 1
        samples, t0 = chunks[0]
        assert len(samples) == 1000 and t0 == 0.0

    def test_chunk_times_are_contiguous(self):
        chunks = []
        rec = ChunkedRecorder("Me", lambda name, c: chunks.append(c), chunk_seconds=1.0)
        rec.feed(np.random.default_rng(1).random(40000).astype(np.float32))
        rec.stop()
        total = sum(len(s) for s, _ in chunks)
        assert total == 40000
        expected_t0 = 0.0
        for samples, t0 in chunks:
            assert t0 == pytest.approx(expected_t0, abs=1e-6)
            expected_t0 += len(samples) / 16000


class TestSession:
    def test_two_sources_merge_into_sorted_timeline(self, cfg):
        cfg["sources"] = {"Me": None, "Them": None}
        cfg["chunk_seconds"] = 1.0
        session = MeetingSession(cfg, transcriber=FakeTranscriber())
        session.feed_source("Me", np.ones(16000, dtype=np.float32))
        session.feed_source("Them", np.ones(24000, dtype=np.float32))
        timeline = session.finish_offline()
        speakers = {e["speaker"] for e in timeline}
        assert speakers == {"Me", "Them"}
        times = [e["t0"] for e in timeline]
        assert times == sorted(times)

    def test_live_callback_fires(self, cfg):
        seen = []
        session = MeetingSession(cfg, transcriber=FakeTranscriber(), on_entry=seen.append)
        session.feed_source("Me", np.ones(8000, dtype=np.float32))
        session.finish_offline()
        assert len(seen) == 1 and seen[0]["speaker"] == "Me"

    def test_transcriber_error_does_not_kill_meeting(self, cfg):
        class Exploding:
            def __init__(self):
                self.n = 0

            def transcribe(self, samples):
                self.n += 1
                if self.n == 1:
                    raise RuntimeError("boom")
                from granola_local.transcribe import Segment

                return [Segment(0.0, 1.0, "survived")]

        cfg["chunk_seconds"] = 0.5
        session = MeetingSession(cfg, transcriber=Exploding())
        session.feed_source("Me", np.ones(8000, dtype=np.float32))
        session.feed_source("Me", np.ones(8000, dtype=np.float32))
        timeline = session.finish_offline()
        # First chunk exploded and was dropped; every later chunk survived.
        texts = [e["text"] for e in timeline]
        assert texts and set(texts) == {"survived"}


class TestNotes:
    def test_notepad_records_and_renders(self):
        pad = Notepad()
        pad.add("pricing pushback", 12.3)
        pad.add("   ", 13.0)  # blank lines ignored
        pad.add("ship friday?", 40.0)
        assert [n["text"] for n in pad.notes] == ["pricing pushback", "ship friday?"]
        assert pad.as_markdown() == "- pricing pushback\n- ship friday?\n"

    def test_parse_notes_file(self):
        notes = parse_notes_file("- one\n* two\n\nthree\n")
        assert [n["text"] for n in notes] == ["one", "two", "three"]


class TestStore:
    def test_save_and_load_roundtrip(self, cfg, tmp_path):
        from granola_local import store

        path = store.new_meeting_dir("2026-01-01-ололо")
        timeline = [
            {"t0": 0.0, "t1": 2.0, "speaker": "Me", "text": "hello"},
            {"t0": 2.0, "t1": 4.0, "speaker": "Them", "text": "hi"},
        ]
        notes = [{"t": 1.0, "text": "greeting"}]
        store.save_meeting(path, timeline, notes, enhanced="# hi\n")
        assert store.load_timeline(path) == timeline
        assert [n["text"] for n in store.load_notes(path)] == ["greeting"]
        assert store.resolve_meeting("last") == path

    def test_resolve_missing_meeting(self, cfg):
        from granola_local import store

        with pytest.raises(SystemExit):
            store.resolve_meeting("nope")
