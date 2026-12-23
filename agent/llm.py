"""Talks to a local LLM through Ollama (http://localhost:11434). No cloud, no API key."""
import json
import os
import sys
import time
import urllib.error
import urllib.request

HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
if not HOST.startswith("http"):
    HOST = "http://" + HOST
MODEL = os.environ.get("CHIPDEBUG_LLM", "qwen3:4b-instruct")   # "-instruct" answers directly, without long hidden thoughts
CTX = int(os.environ.get("CHIPDEBUG_CTX", "8192"))         # how much text it can read at once (uses memory)
EMBED = os.environ.get("CHIPDEBUG_EMBED", "nomic-embed-text")


def _post(path, body, timeout=900):
    req = urllib.request.Request(HOST + path, json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def has_model(name):
    """Is Ollama running, and has this model been pulled?"""
    try:
        with urllib.request.urlopen(HOST + "/api/tags", timeout=3) as r:
            names = [m["name"] for m in json.loads(r.read())["models"]]
    except (urllib.error.URLError, OSError):
        return False
    return any(n == name or n == name + ":latest" for n in names)


def chat(messages, tools=None, schema=None, max_tokens=700):
    """One LLM call. `tools` lets it ask for a tool; `schema` forces JSON output."""
    body = dict(model=MODEL, messages=messages, stream=False,
                options=dict(temperature=0, seed=1, num_ctx=CTX, num_predict=max_tokens))
    if tools:
        body["tools"] = tools
    if schema:
        body["format"] = schema
    t0 = time.time()
    print("    asking the LLM ...", end="", file=sys.stderr, flush=True)
    r = _post("/api/chat", body)
    used = r.get("prompt_eval_count", 0) + r.get("eval_count", 0)
    print(f" {time.time() - t0:.0f} s, {used} tokens", file=sys.stderr, flush=True)
    if used >= CTX - 10:
        print(f"    WARNING: the text filled the memory ({CTX} tokens). Try CHIPDEBUG_CTX={2 * CTX}", file=sys.stderr)
    return r["message"]


def embed(texts):
    return _post("/api/embed", dict(model=EMBED, input=list(texts)))["embeddings"]
