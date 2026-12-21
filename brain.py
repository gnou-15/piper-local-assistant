"""Brain: talks to the local Qwen model and hands back one sentence at a time."""
import datetime
import json
import re
import urllib.request

# Use 127.0.0.1, not "localhost": on Windows "localhost" adds about 2 seconds.
OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
MODEL = "qwen3:8b-q4_K_M"
KEEP_ALIVE = "30m"  # How long the model stays loaded on the GPU after a reply
MAX_TURNS = 6  # Past exchanges to remember; a long history slows replies

SYSTEM_PROMPT = (
    "You are Piper, Daniel's local voice assistant on his Windows 11 PC.\n"
    "Reply in 1 to 2 short, natural spoken sentences.\n"
    "Never use markdown, bullet points, asterisks, emojis, or status tags."
)

history = []


def _post(messages, stream):
  payload = {
      "model": MODEL,
      "messages": messages,
      "stream": stream,
      "think": False,
      "keep_alive": KEEP_ALIVE,
      "options": {"num_predict": 120},
  }
  request = urllib.request.Request(
      OLLAMA_URL,
      data=json.dumps(payload).encode("utf-8"),
      headers={"Content-Type": "application/json"},
  )
  return urllib.request.urlopen(request, timeout=120)


def warm_up():
  """Loads the model onto the GPU ahead of time so the next reply starts fast."""
  try:
    with _post([], stream=False) as response:
      response.read()
  except OSError as error:
    print(f"Could not reach Ollama: {error}")


def _system_prompt():
  """Builds the system prompt with your PC's live date, time, and 7-day calendar."""
  now = datetime.datetime.now()
  today = now.strftime("%A, %B %d, %Y")
  current_time = now.strftime("%I:%M %p").lstrip("0")
  upcoming = ", ".join(
      (now + datetime.timedelta(days=i)).strftime("%a %b %d")
      for i in range(1, 8)
  )
  return (
      f"{SYSTEM_PROMPT}\n"
      f"Current local date and time on Daniel's PC: {today} at {current_time}.\n"
      f"Next 7 days: {upcoming}."
  )


def reply_sentences(user_text):
  """Yields the reply sentence by sentence while the model is still writing."""
  question = {"role": "user", "content": user_text}
  messages = [
      {"role": "system", "content": _system_prompt()},
      *history,
      question,
  ]
  full_reply, pending = "", ""

  with _post(messages, stream=True) as response:
    for line in response:
      piece = json.loads(line).get("message", {}).get("content", "")
      full_reply += piece
      pending += piece
      # A sentence is complete once . ! or ? is followed by a space
      *finished, pending = re.split(r"(?<=[.!?])\s+", pending)
      for sentence in finished:
        yield sentence

  if pending.strip():
    yield pending.strip()

  history.extend([question, {"role": "assistant", "content": full_reply.strip()}])
  del history[: -MAX_TURNS * 2]
