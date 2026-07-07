"""Command-line interface.

  granola-local start            # record a meeting + live notepad in the terminal
  granola-local enhance [ID]     # (re)enhance a meeting's notes (default: last)
  granola-local list             # list recorded meetings
  granola-local show [ID]        # print a meeting's enhanced notes / transcript
  granola-local from-files ...   # build a meeting from audio files (demo/testing)
  granola-local run              # macOS menu bar app
  granola-local doctor           # check installation health
  granola-local init-config      # write the default config file
"""

from __future__ import annotations

import argparse
import sys
import time

from . import __version__, store
from .config import config_path, load_config, write_default_config
from .enhance import enhance, transcript_markdown
from .notes import Notepad
from .session import MeetingSession


def cmd_start(args) -> int:  # noqa: ANN001
    cfg = load_config()
    notepad = Notepad()
    t_start = time.monotonic()

    def live(entry) -> None:  # noqa: ANN001
        if args.verbose:
            print(f"\r  [live] {entry['speaker']}: {entry['text']}", file=sys.stderr)

    session = MeetingSession(cfg, on_entry=live)
    print(f"Granola Local {__version__} — meeting started (model: {cfg.get('model')})")
    print("Type a note and press Enter (as many as you like).")
    print("Finish the meeting with Ctrl+D (or type /end).\n")
    session.start()
    try:
        while True:
            line = input("> ")
            if line.strip() == "/end":
                break
            notepad.add(line, time.monotonic() - t_start)
    except (EOFError, KeyboardInterrupt):
        pass

    print("\nFinishing transcription...")
    timeline = session.stop()
    path = store.new_meeting_dir()
    enhanced, tier = enhance(notepad.notes, timeline, cfg)
    store.save_meeting(path, timeline, notepad.notes, enhanced)
    print(f"Meeting saved to {path} (enhanced via {tier})")
    print(f"   {len(timeline)} transcript segments, {len(notepad.notes)} notes.")
    return 0


def cmd_enhance(args) -> int:  # noqa: ANN001
    cfg = load_config()
    path = store.resolve_meeting(args.meeting)
    timeline = store.load_timeline(path)
    notes = store.load_notes(path)
    if not timeline:
        raise SystemExit(f"{path} has no transcript.")
    enhanced, tier = enhance(notes, timeline, cfg)
    (path / "enhanced.md").write_text(enhanced + "\n")
    print(f"Enhanced ({tier}) -> {path / 'enhanced.md'}\n")
    print(enhanced)
    return 0


def cmd_list(_args) -> int:  # noqa: ANN001
    meetings = store.list_meetings()
    if not meetings:
        print("No meetings recorded yet.")
        return 0
    for path in meetings:
        enhanced = "*" if (path / "enhanced.md").exists() else " "
        print(f"{enhanced} {path.name}")
    return 0


def cmd_show(args) -> int:  # noqa: ANN001
    path = store.resolve_meeting(args.meeting)
    enhanced = path / "enhanced.md"
    if args.transcript or not enhanced.exists():
        print(transcript_markdown(store.load_timeline(path)))
    else:
        print(enhanced.read_text())
    return 0


def cmd_from_files(args) -> int:  # noqa: ANN001
    """Build a meeting from audio files: Me=call1.wav Them=call2.wav …"""
    import numpy as np

    cfg = load_config()
    sources: dict[str, str] = {}
    for spec in args.files:
        if "=" in spec:
            name, filename = spec.split("=", 1)
        else:
            name, filename = "Me", spec
        sources[name] = filename

    cfg["sources"] = {name: None for name in sources}
    session = MeetingSession(cfg)
    for name, filename in sources.items():
        samples = _load_wav_mono16k(filename, cfg.get("sample_rate", 16000))
        session.feed_source(name, samples)
    timeline = session.finish_offline()

    notes = []
    if args.notes:
        from pathlib import Path

        from .notes import parse_notes_file

        notes = parse_notes_file(Path(args.notes).read_text())

    enhanced, tier = enhance(notes, timeline, cfg)
    path = store.new_meeting_dir()
    store.save_meeting(path, timeline, notes, enhanced)
    print(f"Meeting saved to {path} (enhanced via {tier})\n")
    print(enhanced)
    return 0


def _load_wav_mono16k(filename: str, sample_rate: int):  # noqa: ANN202
    import wave

    import numpy as np

    with wave.open(filename, "rb") as wav:
        if wav.getframerate() != sample_rate or wav.getnchannels() != 1:
            raise SystemExit(
                f"{filename}: expected {sample_rate} Hz mono WAV "
                f"(got {wav.getframerate()} Hz, {wav.getnchannels()} ch). "
                f"Convert with: ffmpeg -i in.wav -ar {sample_rate} -ac 1 out.wav"
            )
        frames = wav.readframes(wav.getnframes())
    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0


def cmd_run(_args) -> int:  # noqa: ANN001
    if sys.platform != "darwin":
        print("`granola-local run` is the macOS menu bar app; use `start` here.")
        return 1
    from .menubar import run

    run()
    return 0


def cmd_doctor(_args) -> int:  # noqa: ANN001
    cfg = load_config()
    ok = True

    def check(label: str, fn) -> None:  # noqa: ANN001
        nonlocal ok
        try:
            detail = fn()
            print(f"  [ok]   {label}" + (f" — {detail}" if detail else ""))
        except Exception as exc:
            ok = False
            print(f"  [FAIL] {label} — {exc}")

    print(f"Granola Local {__version__} doctor\n")
    print(f"  config: {config_path()}")
    check("faster-whisper installed", lambda: __import__("faster_whisper").__version__)
    check("sounddevice installed", lambda: __import__("sounddevice").__version__)

    def mic() -> str:
        import sounddevice as sd

        return sd.query_devices(kind="input")["name"]

    check("microphone available", mic)

    def loopback() -> str:
        import sounddevice as sd

        names = [d["name"] for d in sd.query_devices() if d["max_input_channels"] > 0]
        hits = [n for n in names if "blackhole" in n.lower()]
        if not hits:
            raise RuntimeError(
                "no BlackHole device — only your mic will be captured. "
                "Install with: brew install blackhole-2ch (see README)"
            )
        return hits[0]

    if sys.platform == "darwin":
        check("system-audio loopback (BlackHole)", loopback)

    def ollama() -> str:
        import json as _json
        import urllib.request

        url = cfg["llm"]["url"].rstrip("/") + "/api/tags"
        with urllib.request.urlopen(url, timeout=3) as resp:
            models = [m["name"] for m in _json.loads(resp.read()).get("models", [])]
        if not models:
            raise RuntimeError("Ollama is running but has no models (ollama pull llama3.2:3b)")
        return ", ".join(models[:5])

    check("Ollama reachable (optional — fallback enhancer works without it)", ollama)

    def model() -> str:
        from .transcribe import Transcriber

        _ = Transcriber(cfg).model
        return f"{cfg.get('model')} loaded"

    check("whisper model loads", model)
    return 0 if ok else 1


def cmd_init_config(args) -> int:  # noqa: ANN001
    path = write_default_config(force=args.force)
    print(f"Config at {path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="granola-local", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("start", help="record a meeting with a live terminal notepad")
    p.add_argument("--verbose", action="store_true", help="print segments as they arrive")
    p.set_defaults(fn=cmd_start)

    p = sub.add_parser("enhance", help="(re)enhance a meeting (default: most recent)")
    p.add_argument("meeting", nargs="?", default=None)
    p.set_defaults(fn=cmd_enhance)

    p = sub.add_parser("list", help="list recorded meetings")
    p.set_defaults(fn=cmd_list)

    p = sub.add_parser("show", help="print enhanced notes (or transcript)")
    p.add_argument("meeting", nargs="?", default=None)
    p.add_argument("--transcript", action="store_true")
    p.set_defaults(fn=cmd_show)

    p = sub.add_parser(
        "from-files", help="build a meeting from WAV files, e.g. Me=a.wav Them=b.wav"
    )
    p.add_argument("files", nargs="+")
    p.add_argument("--notes", help="markdown file with your bullets")
    p.set_defaults(fn=cmd_from_files)

    p = sub.add_parser("run", help="macOS menu bar app")
    p.set_defaults(fn=cmd_run)

    p = sub.add_parser("doctor", help="check installation health")
    p.set_defaults(fn=cmd_doctor)

    p = sub.add_parser("init-config", help="write default config file")
    p.add_argument("--force", action="store_true")
    p.set_defaults(fn=cmd_init_config)

    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
