"""Mouth: turns text into Piper speech and plays it."""
import io
import os
import queue
import threading
import wave
import winsound

import numpy as np

# Safe import across different piper-tts versions
try:
  from piper.voice import PiperVoice
except ImportError:
  try:
    from piper_tts import PiperVoice
  except ImportError:
    from piper import PiperVoice

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VOICE_MODEL = os.path.join(ROOT_DIR, "assets", "voice", "en_GB-cori-medium.onnx")

voice = PiperVoice.load(VOICE_MODEL)


def synthesize(text):
  """Returns the spoken text as WAV data held in memory (no file needed)."""
  buffer = io.BytesIO()
  with wave.open(buffer, "wb") as wav_file:
    if hasattr(voice, "synthesize_wav"):
      voice.synthesize_wav(text, wav_file)
    else:
      voice.synthesize(text, wav_file)
  return buffer.getvalue()


def analyze_lip_sync(wav_data, step_ms=75):
  """Turns WAV audio into smoothed mouth shapes ('closed', 'speak', 'open', 'o')."""
  with wave.open(io.BytesIO(wav_data), "rb") as wav_file:
    sample_rate = wav_file.getframerate()
    raw = wav_file.readframes(wav_file.getnframes())
    width = wav_file.getsampwidth()

  if width != 2 or not raw:
    return [], step_ms

  samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
  step = max(1, int(sample_rate * step_ms / 1000))
  freqs = np.fft.rfftfreq(step, d=1.0 / sample_rate)
  low_mask = (freqs >= 120) & (freqs < 850)
  mid_mask = (freqs >= 850) & (freqs < 3200)

  timeline = []
  for start in range(0, len(samples), step):
    chunk = samples[start : start + step]
    if len(chunk) < step // 2:
      break
    rms = float(np.sqrt(np.mean(chunk**2)))
    if rms < 0.022:
      timeline.append("closed")
      continue
    if len(chunk) < step:
      chunk = np.pad(chunk, (0, step - len(chunk)))
    spectrum = np.abs(np.fft.rfft(chunk))
    low_energy = float(np.sum(spectrum[low_mask]))
    mid_energy = float(np.sum(spectrum[mid_mask])) + 1e-6

    if low_energy / mid_energy > 1.85:
      timeline.append("o")
    elif rms > 0.095:
      timeline.append("open")
    else:
      timeline.append("speak")

  # Smooth out isolated 1-step flickers for cleaner mouth movement
  for i in range(1, len(timeline) - 1):
    if timeline[i - 1] == timeline[i + 1] and timeline[i] != timeline[i - 1]:
      timeline[i] = timeline[i - 1]

  return timeline, step_ms


def play(wav_data, on_play=None):
  if on_play:
    on_play(wav_data)
  winsound.PlaySound(wav_data, winsound.SND_MEMORY)


def speak_sentences(sentences, on_first_sound=None, on_play=None):
  """Speaks each sentence as soon as it arrives, while later ones are prepared."""
  ready = queue.Queue()

  def prepare():
    try:
      for sentence in sentences:
        text = sentence.replace("*", "").replace("#", "").strip()
        if any(c.isalnum() for c in text):
          ready.put(synthesize(text))
      ready.put(None)
    except Exception as error:
      ready.put(error)

  threading.Thread(target=prepare, daemon=True).start()

  while (item := ready.get()) is not None:
    if isinstance(item, Exception):
      raise item
    if on_first_sound:
      on_first_sound()
      on_first_sound = None
    play(item, on_play=on_play)
