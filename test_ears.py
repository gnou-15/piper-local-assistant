from faster_whisper import WhisperModel
import sounddevice as sd

SAMPLE_RATE = 16000
DURATION = 5  # seconds

print("Loading Whisper 'base' model on CPU (first run downloads ~145 MB)...")
model = WhisperModel("base", device="cpu", compute_type="int8")

print(f"\nListening for {DURATION} seconds — speak now!")
audio = sd.rec(
    int(DURATION * SAMPLE_RATE),
    samplerate=SAMPLE_RATE,
    channels=1,
    dtype="float32",
)
sd.wait()  # Wait until recording finishes

print("Transcribing...")
segments, info = model.transcribe(audio.flatten(), beam_size=5)
text = " ".join(segment.text.strip() for segment in segments)

print(f"\nPiper heard: {text}")