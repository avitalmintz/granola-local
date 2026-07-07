# Granola Local

**Local, privacy-first AI meeting notes for macOS.** A rebuild of
[Granola](https://www.granola.ai/)'s core experience that runs **100% on your
Mac** — no meeting bot, no cloud, no account, and no audio ever leaving the
machine.

You take rough notes during the meeting; Granola Local quietly transcribes both
sides of the call in the background, then merges your bullets with the
transcript into polished, structured notes.

## How it works

- **No bot joins your call.** Your mic is one audio source ("Me"); a loopback
  device captures what you hear ("Them"). That topology *is* the speaker
  diarization — no ML needed to know who said what.
- **Real-time local transcription** with
  [faster-whisper](https://github.com/SYSTRAN/faster-whisper): audio is chunked
  every ~15 s (cut at the quietest instant so words survive), transcribed
  immediately, and **discarded** — like Granola, only text is kept.
- **The live notepad.** During the meeting you jot skeleton bullets
  ("dashboard perf issue", "pricing pushback"). That's it.
- **Enhance.** Afterwards, your bullets become the backbone of full notes —
  expanded with context from the transcript, plus decisions, action items, and
  key quotes. Two tiers:
  - **Local LLM** via [Ollama](https://ollama.com) (e.g. `llama3.2:3b`) — best prose.
  - **Deterministic fallback** — no LLM at all: bullets matched to transcript
    segments by word overlap, decisions/actions surfaced by phrase heuristics.
    Same structure, works on a desert island.
- **Meeting history** in `~/GranolaLocal/meetings/<stamp>/` as plain
  `transcript.jsonl` / `notes.md` / `enhanced.md` — your data, greppable forever.

## MacBook setup

```bash
# Requires Python 3.10+ (Apple's /usr/bin/python3 is often 3.9 — brew install python@3.12)
git clone https://github.com/avitalmintz/granola-local.git
cd granola-local
python3 -m venv .venv && source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e ".[mac]"

# Capture the OTHER side of calls too (one-time):
brew install blackhole-2ch
# then in Audio MIDI Setup: create a Multi-Output Device (speakers + BlackHole)
# and select it as your Mac's output during meetings. Add to config:
granola-local init-config
#   "sources": {"Me": null, "Them": "BlackHole 2ch"}

# Optional but recommended — local LLM for the best note quality:
brew install ollama && ollama pull llama3.2:3b

granola-local doctor   # health check (downloads the Whisper model on first run)
granola-local run      # menu bar app (GL → GL REC → GL ...)
```

Without BlackHole it still works — you get your side of the conversation plus
your notes (great for in-person meetings where one mic hears everyone).

## Terminal workflow (no menu bar needed)

```bash
granola-local start          # recording begins; type bullets, Enter after each
# ... meeting happens ...
# Ctrl+D to finish → transcribes, enhances, saves
granola-local show           # print the enhanced notes
granola-local list           # all meetings
granola-local enhance last   # re-run enhancement (e.g. after starting Ollama)
```

Or replay any recording: `granola-local from-files Me=me.wav Them=them.wav --notes bullets.md`

## Development & tests

```bash
pip install -e ".[dev]"
pytest -m "not integration"   # fast unit suite (chunker, session, enhancer, store)
pytest                        # + real-audio two-speaker meeting through Whisper
```

If Hugging Face isn't reachable, point tests at a local CTranslate2 model:
`GRANOLA_TEST_MODEL=/path/to/faster-whisper-tiny pytest`.

## Architecture

See [PLAN.md](PLAN.md) for the Granola research and design decisions. Short
version: `audio.py` (chunked capture per source) → `transcribe.py`
(faster-whisper) → `session.py` (speaker-labeled timeline) + `notes.py` (your
bullets) → `enhance.py` (LLM or fallback) → `store.py`, with `menubar.py`/
`cli.py` as the shell.

## Sibling project

[Flow Local](https://github.com/avitalmintz/premier-league-referee-analysis/tree/claude/wispr-flow-local-app-guxxxm/wispr-flow-local)
— Wispr Flow's push-to-talk dictation rebuilt local-first. Same philosophy:
your voice is yours.
