"""MeetingSession: chunked audio from all sources -> one speaker-labeled timeline.

Chunks are transcribed on a single worker thread (Whisper is CPU-bound; one at
a time keeps latency predictable). Each resulting segment carries the source's
speaker label ("Me"/"Them") and meeting-relative timestamps. The timeline is
sorted by time when the meeting is finalized — this is the channel-based
diarization described in PLAN.md.
"""

from __future__ import annotations

import queue
import threading
from typing import Any, Callable

import numpy as np

from .audio import Chunk, ChunkedRecorder
from .transcribe import Transcriber

Entry = dict[str, Any]  # {"t0": float, "t1": float, "speaker": str, "text": str}


class MeetingSession:
    def __init__(
        self,
        cfg: dict[str, Any],
        transcriber: Transcriber | None = None,
        on_entry: Callable[[Entry], None] | None = None,
    ) -> None:
        self.cfg = cfg
        self.transcriber = transcriber or Transcriber(cfg)
        self.on_entry = on_entry
        self.entries: list[Entry] = []
        self.recorders: dict[str, ChunkedRecorder] = {}
        self._queue: "queue.Queue[tuple[str, Chunk] | None]" = queue.Queue()
        self._worker: threading.Thread | None = None
        self._entries_lock = threading.Lock()

        for name, device in cfg.get("sources", {"Me": None}).items():
            self.recorders[name] = ChunkedRecorder(
                name,
                self._enqueue,
                sample_rate=cfg.get("sample_rate", 16000),
                chunk_seconds=cfg.get("chunk_seconds", 15),
                device=device,
            )

    # -- capture side ---------------------------------------------------------

    def _enqueue(self, source: str, chunk: Chunk) -> None:
        self._queue.put((source, chunk))

    def start(self) -> None:
        self._worker = threading.Thread(target=self._drain, daemon=True)
        self._worker.start()
        for recorder in self.recorders.values():
            recorder.start()

    def stop(self) -> list[Entry]:
        """Stop capture, flush and transcribe everything, return the timeline."""
        for recorder in self.recorders.values():
            recorder.stop()
        self._queue.put(None)  # sentinel: everything before it is already queued
        if self._worker is not None:
            self._worker.join()
            self._worker = None
        return self.timeline()

    # -- test/file seam -------------------------------------------------------

    def feed_source(self, source: str, samples: np.ndarray) -> None:
        """Feed raw samples to a named source (used by tests and file mode)."""
        self.recorders[source].feed(samples)

    def finish_offline(self) -> list[Entry]:
        """Flush + transcribe without ever having started audio streams."""
        if self._worker is None:
            self._worker = threading.Thread(target=self._drain, daemon=True)
            self._worker.start()
        for recorder in self.recorders.values():
            recorder.stop()
        self._queue.put(None)
        self._worker.join()
        self._worker = None
        return self.timeline()

    # -- transcription side ---------------------------------------------------

    def _drain(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:
                return
            source, (samples, t0) = item
            try:
                segments = self.transcriber.transcribe(samples)
            except Exception:
                continue  # a bad chunk must not kill the meeting
            for seg in segments:
                entry: Entry = {
                    "t0": round(t0 + seg.start, 2),
                    "t1": round(t0 + seg.end, 2),
                    "speaker": source,
                    "text": seg.text,
                }
                with self._entries_lock:
                    self.entries.append(entry)
                if self.on_entry is not None:
                    self.on_entry(entry)

    def timeline(self) -> list[Entry]:
        with self._entries_lock:
            return sorted(self.entries, key=lambda e: (e["t0"], e["speaker"]))
