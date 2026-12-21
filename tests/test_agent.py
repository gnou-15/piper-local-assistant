import json
import urllib.request

url = "http://localhost:11434/api/generate"

data = {
    "model": "qwen3:8b-q4_K_M",
    "prompt": "You are my personal coding secretary. Greet me in one short sentence.",
    "stream": False,
    "think": False,
}

req = urllib.request.Request(
    url,
    data=json.dumps(data).encode("utf-8"),
    headers={"Content-Type": "application/json"},
)

with urllib.request.urlopen(req) as resp:
  result = json.loads(resp.read().decode("utf-8"))
  print(result["response"])