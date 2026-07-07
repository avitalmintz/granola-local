"""Tests for the two-tier enhancer: deterministic fallback + fake-Ollama LLM path."""

import copy
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from granola_local.config import DEFAULTS
from granola_local.enhance import enhance, enhance_fallback, transcript_markdown

TIMELINE = [
    {"t0": 0.0, "t1": 4.0, "speaker": "Them", "text": "The dashboard felt slow for big accounts."},
    {"t0": 5.0, "t1": 9.0, "speaker": "Me", "text": "We agreed to cache the summary queries."},
    {"t0": 10.0, "t1": 14.0, "speaker": "Them", "text": "I'll send the profiling traces by Friday."},
    {"t0": 15.0, "t1": 18.0, "speaker": "Me", "text": "Pricing came up, they want annual billing."},
]
NOTES = [
    {"t": 3.0, "text": "dashboard performance issue"},
    {"t": 16.0, "text": "pricing pushback"},
]


@pytest.fixture()
def cfg():
    return copy.deepcopy(DEFAULTS)


class TestFallback:
    def test_bullets_matched_to_transcript(self, cfg):
        md = enhance_fallback(NOTES, TIMELINE)
        assert "**dashboard performance issue**" in md
        assert "dashboard felt slow" in md            # matched supporting quote
        assert "**pricing pushback**" in md
        assert "annual billing" in md

    def test_decisions_and_actions_detected(self, cfg):
        md = enhance_fallback(NOTES, TIMELINE)
        assert "## Decisions" in md and "cache the summary queries" in md
        assert "## Action items" in md and "profiling traces by Friday" in md

    def test_transcript_always_included(self, cfg):
        md = enhance_fallback([], TIMELINE)
        assert "## Transcript" in md
        assert "[00:10] Them:" in md

    def test_used_when_llm_disabled(self, cfg):
        cfg["llm"]["enabled"] = False
        md, tier = enhance(NOTES, TIMELINE, cfg)
        assert tier == "fallback" and "# Meeting notes" in md

    def test_used_when_llm_unreachable(self, cfg):
        cfg["llm"]["url"] = "http://localhost:1"  # nothing listens here
        cfg["llm"]["timeout"] = 2
        md, tier = enhance(NOTES, TIMELINE, cfg)
        assert tier == "fallback"


class _FakeOllama(BaseHTTPRequestHandler):
    last_request: dict = {}

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _FakeOllama.last_request = body
        response = json.dumps({"response": "# Summary\nLLM notes here."}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(response)))
        self.end_headers()
        self.wfile.write(response)

    def log_message(self, *args):  # silence
        pass


class TestLLMPath:
    def test_llm_tier_via_fake_ollama(self, cfg):
        server = HTTPServer(("127.0.0.1", 0), _FakeOllama)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            cfg["llm"]["url"] = f"http://127.0.0.1:{server.server_port}"
            md, tier = enhance(NOTES, TIMELINE, cfg)
            assert tier == "llm"
            assert md == "# Summary\nLLM notes here."
            prompt = _FakeOllama.last_request["prompt"]
            # The prompt must carry both the user's bullets and the transcript.
            assert "dashboard performance issue" in prompt
            assert "cache the summary queries" in prompt
            assert _FakeOllama.last_request["stream"] is False
        finally:
            server.shutdown()

    def test_empty_llm_response_falls_back(self, cfg):
        class Empty(_FakeOllama):
            def do_POST(self):  # noqa: N802
                response = json.dumps({"response": ""}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(response)))
                self.end_headers()
                self.wfile.write(response)

        server = HTTPServer(("127.0.0.1", 0), Empty)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            cfg["llm"]["url"] = f"http://127.0.0.1:{server.server_port}"
            _md, tier = enhance(NOTES, TIMELINE, cfg)
            assert tier == "fallback"
        finally:
            server.shutdown()


class TestTranscriptMarkdown:
    def test_timestamps_formatted(self):
        md = transcript_markdown(TIMELINE)
        assert md.splitlines()[0] == "[00:00] Them: The dashboard felt slow for big accounts."
