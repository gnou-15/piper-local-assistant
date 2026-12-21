"""Antigravity PreToolUse hook: speaks 'Needs attention' when user action is needed."""
import json
import os
import subprocess
import sys
import time
import winsound

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VOICE_DIR = os.path.join(ROOT_DIR, "assets", "voice")
LOCK_FILE = os.path.join(ROOT_DIR, ".piper_attention_last_run")
COOLDOWN_SECONDS = 5


def needs_user_action(data):
  """True when Antigravity is about to pause and wait for a click."""
  tool_call = data.get("toolCall") or {}
  name = tool_call.get("name", "")
  args = tool_call.get("args") or {}

  if name == "ask_question":
    return True

  if name == "run_command" and args.get("BypassSandbox") is True:
    return True

  if name in ("write_file", "edit_file"):
    artifact_meta = args.get("ArtifactMetadata") or {}
    if artifact_meta.get("RequestFeedback") is True:
      return True

  return False


def should_notify():
  # Running `python needs_attention.py` directly in the terminal always plays
  if sys.stdin.isatty():
    return True

  try:
    raw = sys.stdin.read().strip()
    if not raw:
      return False
    data = json.loads(raw)
  except Exception:
    return False

  if not needs_user_action(data):
    return False

  # Cooldown check: ignore back-to-back triggers within 5 seconds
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


def speak_needs_attention():
  model_path = os.path.join(VOICE_DIR, "en_GB-cori-medium.onnx")
  output_wav = os.path.join(VOICE_DIR, "piper_needs_attention.wav")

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
        input="Needs attention.",
        text=True,
        check=True,
    )

  winsound.PlaySound(output_wav, winsound.SND_FILENAME)


if __name__ == "__main__":
  if should_notify():
    speak_needs_attention()
  print("{}")
