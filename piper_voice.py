"""Piper: run this file. It connects the ears, brain, mouth and pet."""
import datetime
import logging
import os
import re
import threading
import time

from core import ears, mail_watch, mouth
from core.pet import TurnipPet

LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "piper_runtime.log")
logging.basicConfig(
    filename=LOG_PATH,
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)

# Saying one of these ends the conversation. Add your own here.
GOODBYES = (
    "no more concerns", "no concerns", "no other concerns", "nothing else",
    "nothing anymore", "nothing", "dont need nothing", "dont need anything",
    "do not need anything", "do not need nothing", "dont need you",
    "no more questions", "no questions", "no request", "no requests",
    "never mind", "nevermind", "all good", "were good", "go idle",
    "go to sleep", "go back to sleep", "stop listening", "stand by",
    "thats all", "that is all", "thats it", "im good", "im done",
    "no thanks", "no thank you", "goodbye", "good bye", "bye",
)
# Saying one of these hides Turnip Head while Piper keeps listening in the background.
HIDE_PHRASES = (
    "vanish", "go away", "disappear", "hide",
    "hide yourself", "get off the screen", "leave the screen",
)
# Saying one of these brings Turnip Head back onto the screen.
SHOW_PHRASES = (
    "come back", "show yourself", "reappear", "come out",
    "appear", "unhide",
)
# Saying one of these asks Piper to check your Gmail inbox.
EMAIL_PHRASES = (
    "check my gmail", "check gmail", "check my email", "check email",
    "check on my email", "check on my emails", "check my emails",
    "check my inbox", "check inbox", "any new email", "any new emails",
    "new emails", "unread emails", "internship email", "internship emails",
    "internship reply", "internship response", "any reply", "did i get a reply",
)
EMAIL_POLL_SECONDS = 60  # Auto-check Gmail for internship replies every 1 min
QUIET_LIMIT = 120  # Seconds of silence before she stops listening on her own
speech_lock = threading.Lock()
seen_email_uids = set()
startup_mail_ready = threading.Event()


def time_greeting():
  hour = datetime.datetime.now().hour
  if hour < 12:
    return "Good morning, Daniel!"
  if hour < 18:
    return "Good afternoon, Daniel!"
  return "Good evening, Daniel!"


def extract_after_wake(text):
  """Returns (was 'Hey Piper' said?, anything said after her name)."""
  match = re.search(r"\bhey[,\s]+piper\b[,.!?\s]*", text, re.IGNORECASE)
  if not match:
    return False, ""
  return True, text[match.end() :].strip()


QUESTION_STARTERS = ("how", "what", "why", "when", "where", "who")


def matches_phrase(text, phrases, ignore_questions=False, max_words=6):
  """True for a short command containing one of the given phrases."""
  words = re.sub(r"[^a-z ]", "", text.lower()).split()
  if not words or len(words) > max_words:
    return False
  if ignore_questions and words[0] in QUESTION_STARTERS:
    return False
  sentence = f" {' '.join(words)} "
  return any(f" {phrase} " in sentence for phrase in phrases)


def is_goodbye(text):
  """True for a short sign-off, not a longer question containing those words."""
  return matches_phrase(text, GOODBYES, ignore_questions=True, max_words=10)


def is_hide(text):
  """True when asking Turnip Head to disappear from the screen."""
  return matches_phrase(text, HIDE_PHRASES, ignore_questions=True)


def is_show(text):
  """True when asking Turnip Head to reappear on the screen."""
  return matches_phrase(text, SHOW_PHRASES, ignore_questions=True)


def is_email_check(text):
  """True when asking Piper to check Gmail or internship replies."""
  return matches_phrase(text, EMAIL_PHRASES, max_words=12)


def speak_text(pet, text, sync=True):
  """Speaks one line safely with optional real-time lip-sync."""
  wav = mouth.synthesize(text)
  on_play = (
      (lambda data: pet.sync_speech(*mouth.analyze_lip_sync(data)))
      if sync
      else None
  )
  with speech_lock:
    if sync:
      pet.set_state("speaking")
    mouth.play(wav, on_play=on_play)


def converse(pet, threshold, command):
  """Keeps the chat going, without the wake word, until you sign off."""
  deadline = time.time() + QUIET_LIMIT
  while True:
    if command:
      if is_hide(command):
        print(f"You: {command}")
        pet.pose_poof()
        speak_text(pet, "Poof!", sync=False)
        pet.hide()
        speak_text(pet, "I'll stay in the background if you need me.", sync=False)
        return
      if is_show(command):
        print(f"You: {command}")
        pet.show()
        speak_text(pet, "I'm back! What do you need?")
        command = ""
        deadline = time.time() + QUIET_LIMIT
      elif is_email_check(command):
        print(f"You: {command}")
        internship_only = any(
            word in command.lower()
            for word in ("internship", "intern", "reply", "response", "application")
        )
        result = []

        def fetch():
          result.append(
              mail_watch.summarize_for_speech(internship_only=internship_only)
          )

        worker = threading.Thread(target=fetch, daemon=True)
        worker.start()
        speak_text(pet, "On it, checking your Gmail now.")
        pet.set_state("thinking")
        worker.join()
        speak_text(pet, result[0])
        command = ""
        deadline = time.time() + QUIET_LIMIT
      elif is_goodbye(command):
        print(f"You: {command}")
        speak_text(pet, "Alright, call me if you need me.")
        return
      else:
        answer(pet, command)
        deadline = time.time() + QUIET_LIMIT

    time_left = deadline - time.time()
    if time_left < 1:
      return
    pet.set_state("listening")
    audio = ears.listen(
        threshold, silence_seconds=2.2, max_seconds=60.0, wait_timeout=time_left
    )
    if audio is None:
      return
    pet.set_state("thinking")
    command = ears.hear_command(audio)


def answer(pet, command):
  """Handles instant built-in replies without loading a local LLM (0 GB VRAM)."""
  print(f"You: {command}")
  lower = command.lower()
  now = datetime.datetime.now()

  if any(w in lower for w in ("what time", "current time", "the time")):
    reply = f"It's {now.strftime('%I:%M %p').lstrip('0')}."
  elif any(w in lower for w in ("what date", "the date", "what day", "today")):
    reply = f"Today is {now.strftime('%A, %B %d, %Y')}."
  else:
    reply = (
        "Local AI chat is off to save GPU memory. I can check your Gmail, "
        "tell you the date or time, or vanish."
    )

  speak_text(pet, reply)


def email_watcher_loop(pet):
  """Quietly checks Gmail every minute for new internship-related emails."""
  startup_mail_ready.wait()
  if not seen_email_uids:
    seen_email_uids.update(mail_watch.snapshot_unread_uids())
  while True:
    time.sleep(EMAIL_POLL_SECONDS)
    try:
      new_emails = mail_watch.check_new_priority_emails(seen_email_uids)
      for item in new_emails:
        notice = (
            f"Hey Daniel! {item['sender']} finally reached out! Yay! "
            "Check your email!"
        )
        print(f"Gmail alert: {notice} (Subject: {item['subject']})")
        pet.celebrate(hops=3)
        speak_text(pet, notice, sync=False)
        pet.set_state("idle")
    except Exception as error:
      logging.warning("Gmail watcher error: %s", error)
      print(f"Gmail watcher error: {error}")


def assistant_loop(pet):
  # Warm up Whisper on CPU in the background so Turnip Head appears right away
  ears.warm_up()
  wassup = mouth.synthesize("Wassup?")
  threshold = ears.calibrate_mic()
  briefing, initial_uids = mail_watch.startup_briefing(time_greeting())
  seen_email_uids.update(initial_uids)
  startup_mail_ready.set()
  print(f"Piper: {briefing}")
  speak_text(pet, briefing)

  while True:
    try:
      pet.set_state("idle")
      audio = ears.listen(threshold, silence_seconds=1.4, max_seconds=30.0)
      called, command = extract_after_wake(ears.hear_wake(audio))
      if not called:
        continue

      short_command = len(command.split()) < 2
      is_control = (
          is_hide(command)
          or is_show(command)
          or is_goodbye(command)
          or is_email_check(command)
      )
      if short_command and not is_control:  # Only her name was said
        command = ""
        pet.set_state("listening")
        with speech_lock:
          mouth.play(wassup)

      converse(pet, threshold, command)

    except Exception as error:
      logging.warning("Error in loop: %s", error)
      print(f"Error in loop: {error}")
      time.sleep(1)


def main():
  logging.info("Piper starting up")
  try:
    pet_holder = []

    def on_dismiss():
      if pet_holder:
        threading.Thread(
            target=speak_text,
            args=(pet_holder[0], "I'll stay in the background.", False),
            daemon=True,
        ).start()

    pet = TurnipPet(on_dismiss=on_dismiss)
    pet_holder.append(pet)
    threading.Thread(target=assistant_loop, args=(pet,), daemon=True).start()
    threading.Thread(target=email_watcher_loop, args=(pet,), daemon=True).start()
    pet.root.mainloop()
  except Exception:
    logging.exception("Piper crashed in main()")
    raise
  finally:
    logging.info("Piper exited")


if __name__ == "__main__":
  main()