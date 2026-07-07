"""Local speech-to-text via faster-whisper (CTranslate2)."""

from __future__ import annotations

from typing import Any

import numpy as np


class Segment:
    __slots__ = ("start", "end", "text")

    def __init__(self, start: float, end: float, text: str) -> None:
        self.start = start
        self.end = end
        self.text = text


class Transcriber:
    """Lazy-loading wrapper around faster-whisper returning timed segments."""

    def __init__(self, cfg: dict[str, Any]) -> None:
        self.cfg = cfg
        self._model = None

    @property
    def model(self):  # noqa: ANN201
        if self._model is None:
            from faster_whisper import WhisperModel

            self._model = WhisperModel(
                self.cfg.get("model", "base"),
                device="cpu",
                compute_type=self.cfg.get("compute_type", "int8"),
            )
        return self._model

    def transcribe(self, audio: "np.ndarray | str") -> list[Segment]:
        if isinstance(audio, np.ndarray) and audio.size == 0:
            return []
        segments, _info = self.model.transcribe(
            audio,
            language=self.cfg.get("language"),
            beam_size=self.cfg.get("beam_size", 5),
            vad_filter=True,
        )
        return [
            Segment(seg.start, seg.end, seg.text.strip())
            for seg in segments
            if seg.text.strip()
        ]
