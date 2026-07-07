# Plan: Rebuilding Granola's Core as a Local macOS App ("Granola Local")

## 1. What Granola is and how it works

[Granola](https://www.granola.ai/) is "the AI notepad for back-to-back meetings":

1. **No bot joins your call.** Granola quietly captures **device audio** (what you
   hear) and your **microphone** in the background — it works with Zoom, Meet,
   Teams, Slack huddles, or in-person conversations.
2. It **transcribes in real time** and, by design, **keeps no audio** — only text
   survives the meeting.
3. Its signature feature is the **live notepad**: during the meeting you jot rough
   bullets ("pricing pushback", "ship Friday?"). Afterwards you hit **Enhance
   notes** and the AI rewrites your skeleton into full structured notes — your
   points fleshed out with context from the transcript, plus decisions, action
   items, and key quotes. Your material stays visually distinct from the AI's.
4. Extras: note templates per meeting type, chat-with-your-meeting, calendar
   integration to auto-detect meetings.

**Key architectural fact:** Granola's transcription and note generation run in the
**cloud** (speech-to-text provider + frontier LLMs). The rebuild's twist: everything
runs **on-device** — transcription via local Whisper, enhancement via a local LLM
(Ollama), with a deterministic no-LLM fallback. Nothing about your meetings ever
leaves your Mac.

## 2. Core features to rebuild (v1 scope)

| Granola feature | Our implementation |
|---|---|
| Botless capture of both sides | Two named audio sources: your mic + a system-audio loopback device (BlackHole), each its own stream |
| "You" vs "them" attribution | Channel-based speaker labels — mic stream = **Me**, loopback stream = **Them** (no ML diarization needed) |
| Real-time transcription | faster-whisper locally, chunked every ~15 s at silence boundaries, timestamped segments |
| Keeps no audio | Audio chunks are transcribed and dropped; only text is stored (config flag to keep audio if wanted) |
| Live notepad | Type bullets in the terminal while recording — each line timestamped; or point at any text file you edit during the meeting |
| Enhance notes | Local LLM (Ollama) merges your bullets + transcript into structured notes; deterministic extractive fallback when no LLM is available |
| Meeting history | `~/GranolaLocal/meetings/<stamp>/` with `transcript.jsonl`, `notes.md`, `enhanced.md`; `list`/`show`/`export` commands |
| Menu bar presence | rumps status item: start/stop meeting, enhance on stop |

Out of scope for v1: calendar auto-detection, chat-with-transcript, templates
gallery, ML speaker diarization within a stream, mobile.

## 3. Architecture

```
                ┌─────────────────────────────────────────────┐
                │  macOS layer                                 │
                │  menubar.py – rumps start/stop/enhance       │
                │  (system audio: BlackHole loopback device,   │
                │   setup guide in README + doctor checks)     │
                └───────────────┬─────────────────────────────┘
                                │
                ┌───────────────▼─────────────────────────────┐
                │  Core engine (any OS — tested headless)      │
                │  audio.py      – ChunkedRecorder per source  │
                │  transcribe.py – faster-whisper wrapper      │
                │  session.py    – MeetingSession: merges      │
                │                  chunked transcripts from    │
                │                  all sources into one        │
                │                  speaker-labeled timeline    │
                │  notes.py      – timestamped live bullets    │
                │  enhance.py    – Ollama merge + extractive   │
                │                  fallback                    │
                │  store.py      – meeting folders, history    │
                │  config.py     – ~/.config/granola-local/    │
                └─────────────────────────────────────────────┘
```

Design decisions:

- **Channel-based diarization.** Instead of heavyweight ML speaker models, exploit
  the capture topology: the mic stream is you, the loopback stream is everyone
  else. Cheap, deterministic, and exactly the split that matters for "who said
  what" in notes.
- **Chunked, not batch.** Each source buffers audio and emits a chunk roughly every
  15 s, cut at the quietest moment near the boundary so words aren't split.
  Chunks are transcribed immediately on a worker thread and appended to a live
  timeline — so the transcript exists the moment the meeting ends, like Granola.
- **Audio is disposable.** Chunks are dropped after transcription (Granola's
  privacy posture), unless `keep_audio` is set.
- **Enhance is two-tier.** Ollama (any local model) gets a strict prompt: *your
  bullets are the skeleton; the transcript is context; expand, then add
  decisions/actions/quotes.* Without Ollama, a deterministic enhancer matches each
  bullet to transcript segments by word overlap and emits the same structure —
  worse prose, same shape, fully offline.

## 4. Build & test phases

1. Core: config, chunked recorder, transcriber, session, notes, store, enhance.
2. CLI: `start` (record + live notepad), `enhance`, `list`, `show`, `doctor`.
3. macOS: menu bar app, BlackHole setup guide.
4. Tests on Linux: unit suite (chunker, session merge, notes, fallback enhancer,
   store) + integration: a **synthetic two-speaker meeting** (espeak-generated
   WAVs fed through the real Whisper model as two sources) -> speaker-labeled
   transcript -> bullets -> enhanced notes; fake-Ollama HTTP server to test the LLM
   path hermetically.

## 5. Later (v2+)

- ScreenCaptureKit/CoreAudio process taps to capture system audio without BlackHole.
- Calendar (EventKit) auto-start and meeting titles.
- Chat with a meeting (local LLM over transcript).
- Note templates per meeting type; export to Markdown/Notion/email drafts.
- Whisper streaming for a live on-screen transcript.
