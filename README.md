# Granola Local

A free, open-source, local reimplementation of [Granola](https://www.granola.ai/)
inspired by how it works. AI meeting notes that run 100% on your Mac: no bot
joins your call, no audio or text ever leaves your machine, no account, no
subscription.

You take rough notes during a meeting. Granola Local records and transcribes
the conversation in the background, then rewrites your rough notes into clean,
structured meeting notes with decisions, action items, and quotes.

> **Inspired by Granola.** This is an independent, from-scratch project built so
> the workflow can be used for free and fully offline. It is not affiliated with
> or endorsed by Granola, and it uses none of Granola's code. Where Granola runs
> in the cloud, this runs entirely on your own machine using local open-source
> models (Whisper for transcription, an optional local LLM for note writing).

---

## What you need

- A Mac (Apple Silicon or Intel)
- Python 3.10 or newer (check with `python3 --version`; if it says 3.9.x, run
  `brew install python@3.12` first and use `python3.12` wherever this guide
  says `python3`)
- 10 minutes for setup

## Step 1 — Install

Open Terminal and paste these commands one block at a time:

```bash
git clone https://github.com/avitalmintz/granola-local.git
cd granola-local
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e ".[mac]"
```

Now check that everything works:

```bash
granola-local doctor
```

Every line should say `[ok]`. Two exceptions are fine for now:

- `[FAIL] system-audio loopback (BlackHole)` — fix in Step 3
- `[FAIL] Ollama reachable` — optional, see Step 4

The first run downloads the speech-recognition model (about 150 MB, one time).
When macOS asks for Microphone permission, click Allow.

## Step 2 — Your first meeting (2 minutes, try it now)

In Terminal:

```bash
granola-local start
```

1. Recording starts immediately. Talk out loud, pretend it is a meeting.
2. While talking, type short notes and press Enter after each one, like:

   ```
   > dashboard is slow
   > pricing question
   ```

3. Press Ctrl+D to end the meeting.
4. Wait a few seconds. It prints where the meeting was saved, then run:

   ```bash
   granola-local show
   ```

You get structured notes: your bullets expanded with what was actually said,
plus Decisions, Action items, and the full transcript with timestamps.

That is the whole workflow. Everything below just makes it better.

## Step 3 — Hear the other side of video calls (recommended)

Right now only your microphone is captured. To also capture what OTHER people
say in Zoom/Meet/Teams calls, install a free virtual audio device:

```bash
brew install blackhole-2ch
```

Then (one-time setup):

1. Open the built-in macOS app "Audio MIDI Setup" (Cmd+Space, type it).
2. Click "+" (bottom-left) -> "Create Multi-Output Device".
3. In the new device, tick BOTH your normal output (speakers/headphones) AND
   "BlackHole 2ch".
4. During meetings, click the volume icon in the menu bar and select that
   Multi-Output Device as your sound output. You still hear everything
   normally; BlackHole gets a copy that Granola Local can record.

Finally, tell Granola Local about it:

```bash
granola-local init-config
open ~/.config/granola-local/config.json
```

Change the `sources` section to:

```json
"sources": {
  "Me": null,
  "Them": "BlackHole 2ch"
}
```

From now on transcripts label who said what: "Me:" is you, "Them:" is
everyone else on the call.

## Step 4 — Better-written notes with a local AI (optional)

Without this, notes are built by deterministic matching (works fine, reads a
bit mechanical). With a local LLM, the notes read like a human wrote them.
Still 100% on your machine:

```bash
brew install ollama
ollama pull llama3.2:3b
```

That is it. If Ollama is running, Granola Local uses it automatically; if not,
it falls back silently. Re-generate any old meeting's notes after installing:

```bash
granola-local enhance last
```

## Step 5 — Use the menu bar app instead of the terminal

```bash
granola-local run
```

- "GL" appears in your menu bar.
- Click it -> "Start meeting". The title changes to "GL REC" and a notes file
  opens; type your bullets there during the meeting.
- Click -> "Stop meeting & enhance". Title shows "GL ..." while it works, then
  your finished notes open automatically.

## Everyday commands

| Command | What it does |
|---|---|
| `granola-local start` | Record a meeting in the terminal (type notes, Ctrl+D to end) |
| `granola-local run` | Menu bar app (start/stop meetings by clicking) |
| `granola-local show` | Print the latest meeting's finished notes |
| `granola-local list` | All meetings (`*` = has finished notes) |
| `granola-local enhance last` | Re-generate notes for the latest meeting |
| `granola-local doctor` | Check that everything is installed and working |

Remember to `source .venv/bin/activate` (inside the granola-local folder) when
you open a new terminal, or the `granola-local` command will not be found.

## Where your data lives

Everything is plain text on your disk, nowhere else:

```
~/GranolaLocal/meetings/2026-07-07-153000/
  transcript.jsonl   # who said what, with timestamps
  notes.md           # the bullets you typed
  enhanced.md        # the finished notes
```

Audio is deleted the moment it is transcribed (there is a `keep_audio` config
switch if you ever want the recordings).

## Troubleshooting

- **`command not found: granola-local`** — activate the environment:
  `cd granola-local && source .venv/bin/activate`
- **`pip install` errors about setup.py or editable mode** — your pip is too
  old; run `python -m pip install --upgrade pip` inside the venv and retry.
- **Nothing transcribed / empty meeting** — check macOS Settings -> Privacy &
  Security -> Microphone: your terminal app must be allowed. `granola-local
  doctor` shows which microphone it sees.
- **Other side of the call missing from transcript** — your Mac's sound output
  must be the Multi-Output Device from Step 3 during the call.
- **Notes read robotic** — install Ollama (Step 4), then
  `granola-local enhance last`.

## For developers

```bash
pip install -e ".[dev]"
pytest -m "not integration"   # fast unit suite
pytest                        # + real-audio two-speaker meeting through Whisper
```

If Hugging Face is unreachable, point tests at a local CTranslate2 model:
`GRANOLA_TEST_MODEL=/path/to/faster-whisper-tiny pytest`.

Architecture and design decisions: see [PLAN.md](PLAN.md). Pipeline in one
line: `audio.py` (chunked capture per source) -> `transcribe.py`
(faster-whisper) -> `session.py` (speaker-labeled timeline) + `notes.py` (your
bullets) -> `enhance.py` (local LLM or deterministic fallback) -> `store.py`.
