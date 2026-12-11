"""Ask one question through the REST API and print the workflow trace + answer.

Usage: python scripts/e2e_ask.py "question" [provider] [use_external]
"""
import json
import sys
import time
import urllib.request

BASE = "http://127.0.0.1:8000/api"


def call(method, path, body=None):
    req = urllib.request.Request(BASE + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b"null")


question = sys.argv[1]
provider = sys.argv[2] if len(sys.argv) > 2 else "ollama"
use_external = (sys.argv[3] if len(sys.argv) > 3 else "true") == "true"
start = call("POST", "/chat", {"question": question, "provider": provider, "options": {"use_external": use_external}})
run_id = start["run_id"]
print("run", run_id, start["model"], flush=True)
t0 = time.time()
while True:
    run = call("GET", f"/runs/{run_id}")
    if run["status"] in ("completed", "failed"):
        break
    time.sleep(5)
print(f"status={run['status']} route={run['route']} total={time.time() - t0:.0f}s error={run['error']}")
for s in run["steps"]:
    print(f"  {s['node']:<20} {s['status']:<10} {s['duration_ms'] or 0:>7} ms  {json.dumps(s['summary'], ensure_ascii=False)[:260]}")
conv = call("GET", f"/conversations/{run['conversation_id']}")
answer = [m for m in conv["messages"] if m["role"] == "assistant"][-1]
print("\n" + answer["content"])
print("\nMESSAGE_ID", answer["id"])
