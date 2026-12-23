"""Mail watch: read-only Gmail checker for Piper using built-in Python IMAP."""
import email
from email.header import decode_header
from email.utils import parseaddr
import imaplib
import os
import re

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_PATH = os.path.join(ROOT_DIR, ".env")
IMAP_HOST = "imap.gmail.com"
IMAP_PORT = 993

# Default keywords; add personal/company keywords via WATCH_KEYWORDS in .env
DEFAULT_WATCH_KEYWORDS = (
    "internship", "intern", "interview", "application",
    "offer", "hiring", "hr",
)


def _read_env():
  """Reads key=value pairs from the local .env file."""
  values = {}
  if os.path.exists(ENV_PATH):
    with open(ENV_PATH, "r", encoding="utf-8") as f:
      for line in f:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
          continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
  return values


def _load_watch_keywords():
  """Combines default keywords with any custom WATCH_KEYWORDS from .env."""
  raw = _read_env().get("WATCH_KEYWORDS", "")
  extra = [kw.strip().lower() for kw in raw.split(",") if kw.strip()]
  return tuple(dict.fromkeys([*DEFAULT_WATCH_KEYWORDS, *extra]))


WATCH_KEYWORDS = _load_watch_keywords()


def _load_credentials():
  """Reads GMAIL_ADDRESS and GMAIL_APP_PASSWORD from .env."""
  values = _read_env()
  address = values.get("GMAIL_ADDRESS", "")
  password = values.get("GMAIL_APP_PASSWORD", "").replace(" ", "")
  if not address or not password:
    raise RuntimeError(
        "Missing GMAIL_ADDRESS or GMAIL_APP_PASSWORD in .env"
    )
  return address, password


def _decode_mime(raw_text):
  """Turns encoded email headers (like =?UTF-8?...) into clean readable text."""
  if not raw_text:
    return ""
  parts = []
  for chunk, charset in decode_header(raw_text):
    if isinstance(chunk, bytes):
      parts.append(chunk.decode(charset or "utf-8", errors="replace"))
    else:
      parts.append(chunk)
  text = " ".join("".join(parts).split())
  # Keep letters, numbers, and basic punctuation so Piper speaks cleanly
  return re.sub(r"[^\w\s.,!?;:'\"()&/@-]", "", text).strip()


def _clean_sender(raw_from):
  """Returns just the sender's name (or email if no display name)."""
  name, addr = parseaddr(raw_from)
  cleaned = _decode_mime(name).strip('"').strip()
  return cleaned or addr or "Unknown sender"


def _matches_keywords(text, keywords):
  """Matches whole words only so 'hr' never matches 'Christmas'."""
  lowered = text.lower()
  return any(
      re.search(rf"\b{re.escape(kw.lower())}\b", lowered) for kw in keywords
  )


def _connect():
  address, password = _load_credentials()
  mail = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT, timeout=20)
  mail.login(address, password)
  status, data = mail.select("INBOX", readonly=True)  # Never marks as read
  total = int(data[0]) if status == "OK" and data and data[0] else 0
  return mail, total


def _parse_batch(msg_data):
  """Extracts [{uid, sender, subject}, ...] from one batch IMAP fetch."""
  parsed = []
  for item in msg_data:
    if not isinstance(item, tuple) or len(item) < 2:
      continue
    meta = item[0].decode("ascii", errors="ignore")
    uid_match = re.search(r"UID\s+(\d+)", meta)
    uid = uid_match.group(1) if uid_match else meta
    msg = email.message_from_bytes(item[1])
    sender = _clean_sender(msg.get("From", ""))
    subject = _decode_mime(msg.get("Subject", "")) or "No subject"
    parsed.append({"uid": uid, "sender": sender, "subject": subject})
  return list(reversed(parsed))  # Newest first


def fetch_emails(unread_only=True, limit=5, keywords=None):
  """Returns recent inbox emails as a list of {uid, sender, subject} dicts."""
  mail, total = _connect()
  try:
    if total == 0:
      return []

    scan_count = max(limit * 5, 30) if keywords else limit
    if unread_only:
      status, data = mail.uid("search", None, "UNSEEN")
      if status != "OK" or not data or not data[0]:
        return []
      uids = data[0].split()[-scan_count:]
      uid_list = b",".join(uids).decode("ascii")
      status, msg_data = mail.uid(
          "fetch", uid_list, "(UID BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])"
      )
    else:
      start = max(1, total - scan_count + 1)
      status, msg_data = mail.fetch(
          f"{start}:{total}",
          "(UID BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])",
      )

    if status != "OK" or not msg_data:
      return []

    results = []
    for item in _parse_batch(msg_data):
      haystack = f"{item['sender']} {item['subject']}"
      if keywords and not _matches_keywords(haystack, keywords):
        continue
      results.append(item)
      if len(results) >= limit:
        break
    return results
  finally:
    try:
      mail.logout()
    except Exception:
      pass


def summarize_for_speech(internship_only=False):
  """Returns a short spoken summary of unread (or internship) emails."""
  try:
    if internship_only:
      matches = fetch_emails(
          unread_only=False, limit=3, keywords=WATCH_KEYWORDS
      )
      if not matches:
        return "I checked your Gmail, and there are no internship emails yet."
      top = matches[0]
      if len(matches) == 1:
        return (
            f"You have an internship email from {top['sender']}, "
            f"with the subject {top['subject']}."
        )
      return (
          f"I found {len(matches)} recent internship emails. "
          f"The latest is from {top['sender']} about {top['subject']}."
      )

    unread = fetch_emails(unread_only=True, limit=3)
    if not unread:
      return "You have no unread emails right now."
    items = "; ".join(
        f"from {m['sender']} about {m['subject']}" for m in unread
    )
    count_word = (
        "1 unread email"
        if len(unread) == 1
        else f"at least {len(unread)} unread emails"
    )
    return f"You have {count_word}. Latest: {items}."
  except Exception as error:
    return f"I couldn't check Gmail right now. {error}"


def check_new_priority_emails(seen_uids):
  """Returns brand-new unread emails matching WATCH_KEYWORDS and updates seen_uids."""
  unread = fetch_emails(unread_only=True, limit=15)
  new_matches = []
  for item in unread:
    uid = item["uid"]
    if uid in seen_uids:
      continue
    seen_uids.add(uid)
    haystack = f"{item['sender']} {item['subject']}"
    if _matches_keywords(haystack, WATCH_KEYWORDS):
      new_matches.append(item)
  return new_matches


def _join_names(senders):
  """Joins unique sender names naturally: 'Skanlog and Digi5'."""
  unique = list(dict.fromkeys(senders))
  if not unique:
    return ""
  if len(unique) == 1:
    return unique[0]
  if len(unique) == 2:
    return f"{unique[0]} and {unique[1]}"
  return f"{', '.join(unique[:-1])}, and {unique[-1]}"


def startup_briefing(greeting_prefix):
  """Checks unread internship emails on startup and returns (spoken_text, seen_uids)."""
  for attempt in range(2):
    try:
      unread = fetch_emails(unread_only=True, limit=30)
      seen_uids = {item["uid"] for item in unread}
      matches = [
          item
          for item in unread
          if _matches_keywords(
              f"{item['sender']} {item['subject']}", WATCH_KEYWORDS
          )
      ]
      if not matches:
        return (
            f"{greeting_prefix} I checked your Gmail, and there's no report yet "
            "with your internship emails.",
            seen_uids,
        )
      senders = _join_names([m["sender"] for m in matches])
      if len(matches) == 1:
        return (
            f"{greeting_prefix} There is 1 email response from {senders}, "
            "please check your email now.",
            seen_uids,
        )
      return (
          f"{greeting_prefix} There are {len(matches)} email responses from "
          f"{senders}, please check your email now.",
          seen_uids,
      )
    except Exception:
      if attempt == 0:
        import time

        time.sleep(5)  # Give Wi-Fi a moment on fresh PC boot
  return (
      f"{greeting_prefix} I'm up and ready, though I couldn't reach Gmail just "
      "now. I'll keep checking in the background.",
      set(),
  )


def snapshot_unread_uids():
  """Records current unread UIDs at startup so old emails aren't re-announced."""
  try:
    return {item["uid"] for item in fetch_emails(unread_only=True, limit=30)}
  except Exception:
    return set()


if __name__ == "__main__":
  print(summarize_for_speech(internship_only=False))
  print(summarize_for_speech(internship_only=True))
