# talkback-win-codex

**Windows TTS for Codex CLI without API keys, using a local wrapper that speaks short replies.**

This is a Codex-focused fork of `talkback-win`, adapted to work around Codex CLI’s current TUI limitations. The wrapper runs Codex in `exec` mode and pipes the final assistant message into `speak.py` for TTS.

Upstream project: https://github.com/ZhijingEu/talkback-win

## Why a wrapper (and not native hooks)

In practice, the default hook approach from upstream does not work reliably with Codex TUI:

- Codex uses **TOML config**, not JSON. The JSON hook examples from upstream are ignored.
- The **experimental hooks engine** exists in Codex CLI (v0.114+), but the TUI hook surface is not exposed in the public config schema.
- The legacy `notify` hook fires, but the process it spawns can be **blocked from audio output** in some environments.
- `codex --json` is only available in **`codex exec`**, not the interactive TUI.

Because of this, a wrapper around `codex exec` is the most reliable way to get per‑reply TTS without API keys.

When a wrapper is a good fit:
- You want consistent TTS on Windows without relying on experimental hooks.
- You are fine with a lightweight “TUI‑like” experience in a standard terminal.
- You want simple session switching and resume commands.

When a wrapper is not ideal:
- You need the **native** Codex TUI commands and layout.
- You rely on interactive features that only exist in the official TUI.
- You want streaming UI/UX parity with the built‑in interface.

## Requirements

- Windows 10 / 11
- Python 3.8+ (tested on 3.13)
- Internet connection for the `edge` engine

## Quick start

1. Create a repo-local venv and install deps:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

2. Run the Codex TTS wrapper:

```powershell
.venv\Scripts\python.exe .\codex-tts-json.py
```

On launch, the wrapper shows a session picker (Up/Down to choose, Enter to select).  
If you pick an existing session, it prints the **last 5 exchanges** at the top for quick context.  

3. Talk to Codex as usual. Short replies are spoken automatically.

## Optional: Global setup

If you want a single setup that works across multiple repos, you can keep a **global venv** and point hooks to it.

Example (PowerShell):

```powershell
python -m venv C:\Users\%USERNAME%\.codex-tts-venv
C:\Users\%USERNAME%\.codex-tts-venv\Scripts\python.exe -m pip install -r requirements.txt
```

Then update your hook command (or wrapper script) to use the global venv:

```powershell
C:\Users\%USERNAME%\.codex-tts-venv\Scripts\python.exe .codex\tts\speak.py
```

Notes:
- This repo still ships a **repo-local** venv flow; global setup is optional.
- If you use a global venv, keep `requirements.txt` in sync when you pull updates.

## Wrapper commands

The wrapper supports a small set of **TUI‑like** commands.  
These are **not** the native Codex TUI commands, but wrapper-only shortcuts:

- `/help` — wrapper help
- `/context` — show current state
- `/model <name>` — set model for future runs
- `/compact` — toggle concise mode
- `/plan` — toggle plan-first mode
- `/sessions` — list sessions
- `/session use <id>` — switch sessions
- `/session name <label>` — label a session
- `/new` — start a fresh session
- `/reset` — clear session state
- `/exit` — quit

On exit, the wrapper prints a resume command:

```
To continue this session, run .venv\Scripts\python.exe .\codex-tts-json.py --session <id>
```

## Voice configuration

All configuration stays in environment variables (same as upstream):

- `TTS_ENGINE` = `edge` (default) or `local`
- `TTS_VOICE` = voice name override
- `TTS_RATE` = rate override
- `TTS_MUTE=1` to silence

Example:

```powershell
set TTS_VOICE=en-US-GuyNeural
```

## TTS skip rules

The speech filter from upstream still applies:

- > 800 chars
- 3+ bullet points
- >40% code fences
- tool output / paths / diffs / JSON
- <10 chars after cleaning

## Notes

- This wrapper uses `codex exec`, not the interactive TUI.
- It logs full transcripts under `.codex/tts/` for your own review (you should gitignore these).

## Acknowledgements

- Upstream: https://github.com/ZhijingEu/talkback-win
- `edge-tts`: https://github.com/rany2/edge-tts
