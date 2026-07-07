"""Chunked microphone/loopback capture.

Each named source (e.g. "Me" = mic, "Them" = BlackHole loopback) runs its own
ChunkedRecorder. Audio accumulates in the stream callback and a chunk is
emitted roughly every `chunk_seconds` — cut at the quietest 200 ms window near
the boundary so words aren't split mid-syllable. Chunks go to a callback with
their meeting-relative start time and are then forgotten (no audio retention).
"""

from __future__ import annotations

import threading
import time
from typing import Callable

import numpy as np

Chunk = tuple[np.ndarray, float]  # (samples, meeting-relative start time in s)


def quietest_cut(samples: np.ndarray, sample_rate: int, tail_seconds: float = 2.0) -> int:
    """Index of the quietest 200 ms window within the trailing tail_seconds."""
    window = max(1, int(0.2 * sample_rate))
    tail = min(len(samples), int(tail_seconds * sample_rate))
    if tail <= window:
        return len(samples)
    start = len(samples) - tail
    seg = samples[start:]
    # Energy per window, pick the minimum.
    n_windows = len(seg) // window
    if n_windows < 1:
        return len(samples)
    energies = [
        float(np.abs(seg[i * window:(i + 1) * window]).mean()) for i in range(n_windows)
    ]
    best = int(np.argmin(energies))
    return start + best * window + window // 2


class ChunkedRecorder:
    def __init__(
        self,
        name: str,
        on_chunk: Callable[[str, Chunk], None],
        sample_rate: int = 16000,
        chunk_seconds: float = 15.0,
        device: str | int | None = None,
    ) -> None:
        self.name = name
        self.on_chunk = on_chunk
        self.sample_rate = sample_rate
        self.chunk_seconds = chunk_seconds
        self.device = device
        self._buffer: list[np.ndarray] = []
        self._buffered = 0
        self._emitted_time = 0.0     # meeting-relative start of current buffer
        self._lock = threading.Lock()
        self._stream = None
        self._t0: float | None = None

    def start(self, t0: float | None = None) -> None:
        import sounddevice as sd

        self._t0 = t0 if t0 is not None else time.monotonic()

        def callback(indata, frames, time_info, status) -> None:  # noqa: ANN001
            self.feed(indata.copy().reshape(-1))

        self._stream = sd.InputStream(
            samplerate=self.sample_rate,
            channels=1,
            dtype="float32",
            device=self.device,
            callback=callback,
        )
        self._stream.start()

    def feed(self, samples: np.ndarray) -> None:
        """Append samples (also the test seam — no sound card required)."""
        emit: Chunk | None = None
        with self._lock:
            self._buffer.append(samples)
            self._buffered += len(samples)
            if self._buffered >= self.chunk_seconds * self.sample_rate:
                emit = self._cut_locked()
        if emit is not None:
            self.on_chunk(self.name, emit)

    def _cut_locked(self) -> Chunk | None:
        if not self._buffer:
            return None
        samples = np.concatenate(self._buffer)
        cut = quietest_cut(samples, self.sample_rate)
        chunk, rest = samples[:cut], samples[cut:]
        start = self._emitted_time
        self._emitted_time += len(chunk) / self.sample_rate
        self._buffer = [rest] if len(rest) else []
        self._buffered = len(rest)
        if not len(chunk):
            return None
        return (chunk, start)

    def stop(self) -> None:
        """Stop the stream and flush whatever is buffered as a final chunk."""
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        emit: Chunk | None
        with self._lock:
            cut_all = np.concatenate(self._buffer) if self._buffer else None
            if cut_all is not None and len(cut_all):
                emit = (cut_all, self._emitted_time)
                self._emitted_time += len(cut_all) / self.sample_rate
            else:
                emit = None
            self._buffer = []
            self._buffered = 0
        if emit is not None:
            self.on_chunk(self.name, emit)
