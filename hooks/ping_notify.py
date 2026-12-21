"""Antigravity Stop hook: speaks 'Task done.' only when the main agent finishes."""
import json
import os
import subprocess
import sys
import time
import winsound

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VOICE_DIR = os.path.join(ROOT_DIR, "assets", "voice")
LOCK_FILE = os.path.join(ROOT_DIR, ".piper_last_run")
COOLDOWN_SECONDS = 5


def is_main_conversation(transcript_path):
  """True for the main chat (starts with USER_INPUT), False for subagents."""
  if not transcript_path or not os.path.exists(transcript_path):
    return True
  try:
    with open(transcript_path, "r", encoding="utf-8") as f:
      first_line = f.readline().strip()
    if not first_line:
      return False
    first_step = json.loads(first_line)
    return first_step.get("type") == "USER_INPUT"
  except Exception:
    return False


def should_notify():
  # If you run `python hooks/ping_notify.py` manually in the terminal, always play
  if sys.stdin.isatty():
    return True

  try:
    raw = sys.stdin.read().strip()
    if not raw:
      return False
    data = json.loads(raw)
  except Exception:
    return False

  if not (
      data.get("terminationReason") == "NO_TOOL_CALL"
      and data.get("fullyIdle") is True
  ):
    return False

  # Ignore subagents finishing while the main agent is still working
  if not is_main_conversation(data.get("transcriptPath")):
    return False

  # Cooldown check: ignore back-to-back duplicate triggers within 5 seconds
  now = time.time()
  if os.path.exists(LOCK_FILE):
    try:
      with open(LOCK_FILE, "r", encoding="utf-8") as f:
        last_run = float(f.read().strip())
      if now - last_run < COOLDOWN_SECONDS:
        return False
    except Exception:
      pass

  with open(LOCK_FILE, "w", encoding="utf-8") as f:
    f.write(str(now))

  return True


def speak_task_done():
  model_path = os.path.join(VOICE_DIR, "en_GB-cori-medium.onnx")
  output_wav = os.path.join(VOICE_DIR, "piper_task_done.wav")

  if not os.path.exists(output_wav):
    subprocess.run(
        [
            sys.executable,
            "-m",
            "piper",
            "--model",
            model_path,
            "--output_file",
            output_wav,
        ],
        input="Task done.",
        text=True,
        check=True,
    )

  winsound.PlaySound(output_wav, winsound.SND_FILENAME)


if __name__ == "__main__":
  if should_notify():
    speak_task_done()
  print("{}")
