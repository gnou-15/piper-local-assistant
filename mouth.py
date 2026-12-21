"""Mouth: turns text into Piper speech and plays it."""
import io
import os
import queue
import threading
import wave
import winsound

# Safe import across different piper-tts versions
try:
  from piper.voice import PiperVoice
except ImportError:
  try:
    from piper_tts import PiperVoice
  except ImportError:
    from piper import PiperVoice

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
VOICE_MODEL = os.path.join(BASE_DIR, "en_GB-cori-medium.onnx")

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


def play(wav_data):
  winsound.PlaySound(wav_data, winsound.SND_MEMORY)


def speak_sentences(sentences, on_first_sound=None):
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
    play(item)
