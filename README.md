# Piper Local Assistant

> **Modular Windows Voice Assistant, Real-Time Lip-Sync Desktop Companion & IDE Lifecycle Notifier** | 100% local voice pipeline combining **Faster-Whisper (int8 CPU)** speech recognition, **Piper TTS (ONNX)** neural voice synthesis, an optional **Ollama (`qwen3:8b`)** streaming LLM engine, **FFT audio-driven lip-sync** with head-tracked mouth compositing, a read-only **IMAP SSL Gmail watcher**, and subagent-aware **Antigravity IDE hooks**.

---

## 🛠️ System Architecture & Technologies

*   **Speech-to-Text (STT):** `faster-whisper` (CTranslate2 `int8` on CPU), dual-model `tiny.en` (wake) + `base` (command) with Silero VAD filtering and hysteresis silence detection
*   **Text-to-Speech (TTS):** Piper TTS (`en_GB-cori-medium.onnx` on CPU), in-memory WAV synthesis & sentence-level streaming playback (`winsound`)
*   **Optional Local LLM Brain:** Ollama REST Streaming Client (`qwen3:8b-q4_K_M` on NVIDIA RTX 3050) with sentence chunking, live PC calendar injection, and a **0 GB VRAM mode** for lightweight background operation
*   **Desktop Pet & Rendering Engine:** Python `tkinter` (borderless color-key transparent overlay), `Pillow` (LANCZOS sprite scaling, flood-fill background removal, procedural cel-shaded cloud poof particles), `numpy` (FFT lip-sync + head-shift template tracking)
*   **Email Telemetry:** Python built-in `imaplib` + `email` (SSL Port 993, `readonly=True` batch header fetching, whole-word regex filtering)
*   **IDE Lifecycle Hooks:** Antigravity `Stop` & `PreToolUse` JSON-over-stdin hooks with transcript inspection (subagent vs. main-agent discrimination) and file-backed cooldown locks

---

## 🌟 Key Technical Features

### 1. 🎙️ Dual-Tier Wake & Command Audio Pipeline (`core/ears.py`)
* Runs a lightweight `tiny.en` model with `vad_filter=True` for strict `"Hey Piper"` wake detection, preventing false triggers from ambient room noise.
* Automatically calibrates to the room noise floor and applies **hysteresis thresholds** (`threshold` to start, `0.7×` to continue) with extended silence patience so natural mid-sentence pauses never cut off speech.
* Protected by a **5-second audio stream watchdog** (`queue.Queue.get(timeout=5.0)`) that automatically recovers from Windows sleep or microphone reconnects.

### 2. 👄 Real-Time FFT Audio Lip-Sync & Head-Tracked Mouth Compositing (`core/mouth.py` + `core/pet.py`)
* Analyzes synthesized PCM WAV audio in `75ms` windows via `numpy.fft.rfft`, classifying energy across low (`120–850 Hz`) and mid (`850–3200 Hz`) frequency bands into four mouth states: `closed`, `speak`, `open`, and rounded `o`.
* Tracks the character's per-frame head offset `(dx, dy)` across animated GIF frames and blends **only a feathered oval mouth patch** onto the face—delivering glitch-free body animation with audio-accurate mouth movement.

### 3. ✨ Procedural Cel-Shaded Ghibli Cloud Poof & Thread-Safe UI Queue (`core/pet.py`)
* Pre-renders a 13-frame cel-shaded billowing smoke & 4-point star sparkle animation in `Pillow` for `"Vanish"` (hides window + pauses animation/physics loops for ~0% CPU) and `"Come back"` (reappears right on the taskbar without falling).
* Decouples all background threads (voice loop, Gmail watcher) from `tkinter` via a thread-safe `queue.Queue` drained on the main UI loop, preventing cross-thread Tcl/Tk crashes during multi-hour runs.

### 4. 📬 Read-Only Batch IMAP Gmail Watcher (`core/mail_watch.py`)
* Uses built-in Python `imaplib.IMAP4_SSL` in **strict `readonly=True` mode** (`BODY.PEEK`) so unread messages are never accidentally marked as read.
* Fetches recent headers in a single batch IMAP call (~1–2s), runs whole-word regex matching against configurable `WATCH_KEYWORDS` from `.env`, delivers a spoken **startup briefing**, and polls every 60 seconds for real-time celebration alerts.

### 5. 🔔 Subagent-Aware Antigravity IDE Hooks (`hooks/`)
* **`hooks/ping_notify.py` (`Stop` hook):** Inspects line 1 of `transcriptPath` to distinguish the main conversation (`USER_INPUT`) from background subagents (`SYSTEM_MESSAGE`), ensuring *"Task done."* only fires when the entire response is genuinely complete.
* **`hooks/needs_attention.py` (`PreToolUse` hook):** Detects interactive user prompts (`ask_question`, elevated `BypassSandbox` commands, and plan `RequestFeedback` gates) and plays a cached *"Needs attention."* cue with a 5-second cooldown lock.

### 6. ⚡ Modular Zero-VRAM & Optional Local LLM Architecture (`core/brain.py`)
* Supports both **Zero-VRAM CPU mode** (instant built-in commands, Gmail alerts, animations, and IDE hooks using **0 GB GPU VRAM**) and **Local LLM streaming mode** (`core/brain.py` streaming `qwen3:8b-q4_K_M` sentence-by-sentence from Ollama with live Windows date/time/calendar context).

---

## 🏗️ Architectural Topology

```mermaid
flowchart TD
    Mic["Microphone Stream (sounddevice)"] --> Ears["core/ears.py (Faster-Whisper CPU + VAD)"]
    Ears --> Orchestrator["piper_voice.py (Command Router + Speech Lock)"]

    Orchestrator --> Builtin["Built-in Commands (Date/Time, Vanish, Come Back)"]
    Orchestrator --> Mail["core/mail_watch.py (Read-Only IMAP SSL)"]
    Orchestrator -.->|Optional Local LLM| Brain["core/brain.py (Ollama qwen3:8b Streaming)"]

    Orchestrator --> Mouth["core/mouth.py (Piper ONNX TTS + FFT Lip-Sync)"]
    Mouth --> Audio["Windows Audio (winsound)"]
    Mouth --> UIQueue["Thread-Safe UI Queue"]
    UIQueue --> Pet["core/pet.py (Tkinter Turnip Head + Ghibli Poof)"]

    IDE["Antigravity IDE"] -->|Stop Hook| Ping["hooks/ping_notify.py (Main-Agent Filter)"]
    IDE -->|PreToolUse Hook| Attn["hooks/needs_attention.py (Action Gate Alert)"]
    Ping --> Audio
    Attn --> Audio
```

---

## 📁 Repository Structure

```text
piper-local-assistant/
├── piper_voice.py              # Main voice assistant & desktop companion entry point
├── start_piper_silent.vbs      # Headless Windows startup launcher (pythonw.exe)
├── core/
│   ├── brain.py                # Optional streaming Ollama client + live calendar prompt
│   ├── ears.py                 # Dual-model Faster-Whisper STT + mic calibration & watchdog
│   ├── mouth.py                # Piper ONNX TTS synthesis + FFT lip-sync analyzer
│   ├── pet.py                  # Tkinter desktop pet, head-tracked mouth overlay & poof FX
│   └── mail_watch.py           # Read-only IMAP SSL Gmail watcher & startup briefing
├── hooks/
│   ├── ping_notify.py          # Antigravity Stop hook ("Task done.", subagent-aware)
│   └── needs_attention.py      # Antigravity PreToolUse hook ("Needs attention.")
├── assets/
│   ├── animations/             # Looping character GIFs (idle, listen, think, speak, fall)
│   ├── expressions/            # Gesture poses (poof hat-tip, cheering yay)
│   ├── mouths/                 # Lip-sync mouth shape sprites (open, O)
│   └── voice/                  # Piper .onnx voice model & cached .wav alerts (gitignored)
└── tests/                      # Standalone microphone, wake-word, and Ollama test scripts
```

---

## 🚀 Setup & Local Execution

### Prerequisites
* Windows 11 / Python 3.11+
* `pip install faster-whisper sounddevice numpy pillow piper-tts`
* Download Piper voice model (`en_GB-cori-medium.onnx` + `.onnx.json`) into `assets/voice/`
* *(Optional)* [Ollama](https://ollama.com/) with `ollama pull qwen3:8b-q4_K_M` if enabling `core/brain.py`

### 1. Configure Local Secrets (`.env`)
Create a `.env` file in the project root (automatically ignored by `.gitignore`):

```env
GMAIL_ADDRESS=your.email@gmail.com
GMAIL_APP_PASSWORD=xxxx xxxx xxxx xxxx
WATCH_KEYWORDS=company1,company2,recruiter
```

### 2. Run Piper
```powershell
# Interactive terminal mode (with live logs)
python piper_voice.py

# Silent background mode (no terminal window)
wscript start_piper_silent.vbs
```

### 3. Connect Antigravity Hooks (`~/.gemini/config/hooks.json`)
```json
{
  "task-done-sound": {
    "Stop": [
      { "type": "command", "command": "python \"C:\\Coding\\Local Agent Scripts\\hooks\\ping_notify.py\"", "timeout": 60 }
    ]
  },
  "needs-attention-sound": {
    "PreToolUse": [
      {
        "matcher": "ask_question|run_command|write_file|edit_file",
        "hooks": [
          { "type": "command", "command": "python \"C:\\Coding\\Local Agent Scripts\\hooks\\needs_attention.py\"", "timeout": 60 }
        ]
      }
    ]
  }
}
```

---

## 🎙️ Voice Commands

* `"Hey Piper, check on my emails"` / `"any internship emails?"` — Speaks immediate confirmation while fetching Gmail in parallel.
* `"Hey Piper, what's the date?"` / `"what time is it?"` — Instant local system date & time response.
* `"Hey Piper, vanish"` — Hat-tip wink + Ghibli magic cloud poof (stays running silently in background).
* `"Hey Piper, come back"` — Reappears in a magic cloud poof right on the taskbar.
* `"Nothing"` / `"I don't need anything anymore"` — Cleanly returns to idle wake-word listening.
