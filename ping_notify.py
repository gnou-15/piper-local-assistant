import json
import os
import subprocess
import sys
import time
import winsound

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOCK_FILE = os.path.join(BASE_DIR, ".piper_last_run")
COOLDOWN_SECONDS = 5


def should_notify():
  # If you run `python ping_notify.py` manually in the terminal, always play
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
  model_path = os.path.join(BASE_DIR, "en_GB-cori-medium.onnx")
  output_wav = os.path.join(BASE_DIR, "piper_task_done.wav")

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


if should_notify():
  speak_task_done()

print("{}")