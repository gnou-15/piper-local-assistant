import collections
import os
import queue
import subprocess
import sys
import winsound
from faster_whisper import WhisperModel
import numpy as np
import sounddevice as sd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
VOICE_MODEL = os.path.join(BASE_DIR, "en_GB-cori-medium.onnx")
WASSUP_WAV = os.path.join(BASE_DIR, "piper_wassup.wav")

SAMPLE_RATE = 16000
CHUNK_SECONDS = 0.1
CHUNK_SIZE = int(SAMPLE_RATE * CHUNK_SECONDS)
WAKE_HINT = "Wassup Piper, Hey Piper, Piper."

# 1. Pre-generate Piper's instant "Wassup?" clip once
if not os.path.exists(WASSUP_WAV):
  print("Generating Piper's 'Wassup?' audio clip...")
  subprocess.run(
      [
          sys.executable,
          "-m",
          "piper",
          "--model",
          VOICE_MODEL,
          "--output_file",
          WASSUP_WAV,
      ],
      input="Wassup?",
      text=True,
      encoding="utf-8",
      check=True,
  )

print("Loading Whisper 'tiny.en' for fast wake-word detection (~75 MB)...")
wake_model = WhisperModel("tiny.en", device="cpu", compute_type="int8")


def calibrate_mic():
  print("\nCalibrating room noise — stay quiet for 1.5 seconds...")
  audio = sd.rec(
      int(1.5 * SAMPLE_RATE),
      samplerate=SAMPLE_RATE,
      channels=1,
      dtype="float32",
  )
  sd.wait()
  noise_floor = float(np.sqrt(np.mean(audio**2)))
  threshold = max(noise_floor * 2.5, 0.015)
  print(
      f"Calibration done! Noise floor: {noise_floor:.4f} | Trigger"
      f" threshold: {threshold:.4f}"
  )
  return threshold


def listen_for_speech(threshold, silence_seconds=1.0):
  q = queue.Queue()

  def callback(indata, frames, time_info, status):
    q.put(indata.copy())

  pre_buffer = collections.deque(maxlen=4)  # Keep 0.4s before speech starts
  recorded = []
  speaking = False
  silent_chunks = 0
  max_silent = int(silence_seconds / CHUNK_SECONDS)
  max_chunks = int(10.0 / CHUNK_SECONDS)

  with sd.InputStream(
      samplerate=SAMPLE_RATE,
      channels=1,
      dtype="float32",
      blocksize=CHUNK_SIZE,
      callback=callback,
  ):
    while True:
      chunk = q.get()
      rms = float(np.sqrt(np.mean(chunk**2)))

      if not speaking:
        pre_buffer.append(chunk)
        if rms > threshold:
          speaking = True
          recorded.extend(pre_buffer)
          silent_chunks = 0
      else:
        recorded.append(chunk)
        if rms <= threshold:
          silent_chunks += 1
        else:
          silent_chunks = 0

        if silent_chunks >= max_silent or len(recorded) >= max_chunks:
          break

  return np.concatenate(recorded, axis=0).flatten()


threshold = calibrate_mic()
print("\nHands-free mode active! Say 'Wassup Piper' (Ctrl+C to quit)...")

while True:
  try:
    audio = listen_for_speech(threshold, silence_seconds=0.9)
    segments, _ = wake_model.transcribe(
        audio, beam_size=1, initial_prompt=WAKE_HINT
    )
    heard = " ".join(s.text.strip() for s in segments).strip()

    if not heard:
      continue

    print(f"[Heard]: {heard}")

    if "hey piper" in heard.lower():
      print(">>> Wake word detected! Playing 'Wassup?'...")
      winsound.PlaySound(WASSUP_WAV, winsound.SND_FILENAME)
  except KeyboardInterrupt:
    print("\nStopped listening.")
    break