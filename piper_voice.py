"""Piper: run this file. It connects the ears, brain, mouth and pet."""
import datetime
import re
import threading
import time

import brain
import ears
import mouth
from pet import TurnipPet

# Saying one of these ends the conversation. Add your own here.
GOODBYES = (
    "no more concerns", "no concerns", "no other concerns", "nothing else",
    "thats all", "that is all", "thats it", "im good", "im done",
    "no thanks", "no thank you", "goodbye", "good bye", "bye",
)
# Saying one of these hides Turnip Head while Piper keeps listening in the background.
HIDE_PHRASES = (
    "be gone", "begone", "go away", "disappear", "hide",
    "hide yourself", "vanish", "get off the screen", "leave the screen",
)
# Saying one of these brings Turnip Head back onto the screen.
SHOW_PHRASES = (
    "come back", "show yourself", "reappear", "come out",
    "appear", "unhide",
)
QUIET_LIMIT = 120  # Seconds of silence before she stops listening on her own


def startup_greeting():
  hour = datetime.datetime.now().hour
  if hour < 12:
    return "Good morning, Daniel! I'm up and ready whenever you need me."
  if hour < 18:
    return "Good afternoon, Daniel! I'm here and ready to help."
  return "Good evening, Daniel! I'm awake and ready whenever you call."


def extract_after_wake(text):
  """Returns (was Piper called?, anything said after her name)."""
  match = re.search(
      r"\b(?:hey|wassup|what'?s up)?\s*piper\b[,.!?\s]*", text, re.IGNORECASE
  )
  if not match:
    return False, ""
  return True, text[match.end() :].strip()


QUESTION_STARTERS = ("how", "what", "why", "when", "where", "who")


def matches_phrase(text, phrases, ignore_questions=False):
  """True for a short command containing one of the given phrases."""
  words = re.sub(r"[^a-z ]", "", text.lower()).split()
  if not words or len(words) > 6:
    return False
  if ignore_questions and words[0] in QUESTION_STARTERS:
    return False
  sentence = f" {' '.join(words)} "
  return any(f" {phrase} " in sentence for phrase in phrases)


def is_goodbye(text):
  """True for a short sign-off, not a longer question containing those words."""
  return matches_phrase(text, GOODBYES)


def is_hide(text):
  """True when asking Turnip Head to disappear from the screen."""
  return matches_phrase(text, HIDE_PHRASES, ignore_questions=True)


def is_show(text):
  """True when asking Turnip Head to reappear on the screen."""
  return matches_phrase(text, SHOW_PHRASES, ignore_questions=True)


def converse(pet, threshold, command):
  """Keeps the chat going, without the wake word, until you sign off."""
  deadline = time.time() + QUIET_LIMIT
  while True:
    if command:
      if is_hide(command):
        print(f"You: {command}")
        pet.set_state("speaking")
        mouth.play(
            mouth.synthesize("Poof! I'll stay in the background if you need me.")
        )
        pet.hide()
        return
      if is_show(command):
        print(f"You: {command}")
        pet.show()
        pet.set_state("speaking")
        mouth.play(mouth.synthesize("I'm back! What do you need?"))
        command = ""
        deadline = time.time() + QUIET_LIMIT
      elif is_goodbye(command):
        print(f"You: {command}")
        pet.set_state("speaking")
        mouth.play(mouth.synthesize("Alright, call me if you need me."))
        return
      else:
        answer(pet, command)
        deadline = time.time() + QUIET_LIMIT

    time_left = deadline - time.time()
    if time_left < 1:
      return
    pet.set_state("listening")
    audio = ears.listen(
        threshold, silence_seconds=0.8, max_seconds=15.0, wait_timeout=time_left
    )
    if audio is None:
      return
    pet.set_state("thinking")
    command = ears.hear_command(audio)


def answer(pet, command):
  pet.set_state("thinking")
  started = time.time()

  def first_sound():
    print(f"Started speaking after {time.time() - started:.1f}s")
    pet.set_state("speaking")

  print(f"You: {command}")
  mouth.speak_sentences(brain.reply_sentences(command), on_first_sound=first_sound)


def assistant_loop(pet):
  wassup = mouth.synthesize("Wassup?")
  threshold = ears.calibrate_mic()
  pet.set_state("speaking")
  mouth.play(mouth.synthesize(startup_greeting()))

  while True:
    try:
      pet.set_state("idle")
      audio = ears.listen(threshold, silence_seconds=0.6, max_seconds=10.0)
      called, command = extract_after_wake(ears.hear_wake(audio))
      if not called:
        continue

      # Reload the model in the background if it was unloaded while idle
      threading.Thread(target=brain.warm_up, daemon=True).start()

      short_command = len(command.split()) < 2
      is_control = is_hide(command) or is_show(command) or is_goodbye(command)
      if short_command and not is_control:  # Only her name was said
        command = ""
        pet.set_state("listening")
        mouth.play(wassup)

      converse(pet, threshold, command)

    except Exception as error:
      print(f"Error in loop: {error}")
      time.sleep(1)


def main():
  brain.warm_up()
  pet = TurnipPet()
  threading.Thread(target=assistant_loop, args=(pet,), daemon=True).start()
  pet.root.mainloop()


if __name__ == "__main__":
  main()