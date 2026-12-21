"""Ears: records from the microphone and turns speech into text."""
import collections
import queue

from faster_whisper import WhisperModel
import numpy as np
import sounddevice as sd

SAMPLE_RATE = 16000
CHUNK_SECONDS = 0.1
CHUNK_SIZE = int(SAMPLE_RATE * CHUNK_SECONDS)

WAKE_HINT = "Hey Piper."
COMMAND_HINT = "Hey Piper, Vanish, Skanlog, Digi5, Kimberly Labao, Gmail, Messenger."

# Loaded lazily so Turnip Head appears on screen immediately at startup.
# tiny.en is quick enough to listen all the time; base is used for your request.
_wake_model = None
_command_model = None


def _get_wake_model():
  global _wake_model
  if _wake_model is None:
    _wake_model = WhisperModel("tiny.en", device="cpu", compute_type="int8")
  return _wake_model


def _get_command_model():
  global _command_model
  if _command_model is None:
    _command_model = WhisperModel("base", device="cpu", compute_type="int8")
  return _command_model


def warm_up():
  """Loads both Whisper models in the background after the pet is visible."""
  _get_wake_model()
  _get_command_model()


def calibrate_mic():
  """Measures room noise so quiet background sound is ignored."""
  audio = sd.rec(
      int(1.5 * SAMPLE_RATE),
      samplerate=SAMPLE_RATE,
      channels=1,
      dtype="float32",
  )
  sd.wait()
  noise_floor = float(np.sqrt(np.mean(audio**2)))
  return max(noise_floor * 2.5, 0.015)


def listen(threshold, silence_seconds, max_seconds, wait_timeout=None):
  """Records until you stop talking. Returns None if you never start."""
  chunks = queue.Queue()

  def callback(indata, frames, time_info, status):
    chunks.put(indata.copy())

  pre_buffer = collections.deque(maxlen=4)  # Keeps the start of your first word
  recorded = []
  silent_chunks = 0
  idle_chunks = 0
  # Once you start talking, use a gentler threshold so soft words don't count as silence
  continue_threshold = threshold * 0.7
  max_silent = round(silence_seconds / CHUNK_SECONDS)
  max_chunks = round(max_seconds / CHUNK_SECONDS)
  max_idle = round(wait_timeout / CHUNK_SECONDS) if wait_timeout else None

  with sd.InputStream(
      samplerate=SAMPLE_RATE,
      channels=1,
      dtype="float32",
      blocksize=CHUNK_SIZE,
      callback=callback,
  ):
    while silent_chunks < max_silent and len(recorded) < max_chunks:
      try:
        chunk = chunks.get(timeout=5.0)
      except queue.Empty:
        raise RuntimeError("Audio stream stalled; restarting microphone")
      volume = float(np.sqrt(np.mean(chunk**2)))

      if recorded:
        recorded.append(chunk)
        silent_chunks = 0 if volume > continue_threshold else silent_chunks + 1
        continue

      pre_buffer.append(chunk)
      if volume > threshold:
        recorded.extend(pre_buffer)
      elif max_idle is not None:
        idle_chunks += 1
        if idle_chunks >= max_idle:
          return None

  return np.concatenate(recorded, axis=0).flatten()


def _transcribe(model, audio, hint, voice_filter=False):
  segments, _ = model.transcribe(
      audio,
      beam_size=1,
      language="en",
      initial_prompt=hint,
      vad_filter=voice_filter,  # Skips sounds that are not speech
  )
  return " ".join(s.text.strip() for s in segments).strip()


def hear_wake(audio):
  return _transcribe(_get_wake_model(), audio, WAKE_HINT, voice_filter=True)


def hear_command(audio):
  return _transcribe(
      _get_command_model(), audio, COMMAND_HINT, voice_filter=True
  )
