"""Checks the agent PROGRAM with a fake LLM (python -m pytest tests/test_agent.py).

The fake server only plays a fixed script. It proves that tool calls, the critic and the
JSON answer work. It says NOTHING about how clever a real LLM is.
"""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agent"))
import llm  # noqa: E402
import triage  # noqa: E402
from tools import ToolBox, load_report  # noqa: E402

GOOD = dict(evidence=["a fact"], bug_class="stop_bit_low", most_likely_cause="c", suspect_module="uart_tx.v",
            suspect_signal="tx", confidence="high", next_check="n")


@pytest.fixture
def fake(monkeypatch):
    seen = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append(body)
            tools_done = [m for m in body["messages"] if m.get("role") == "tool"]
            script = [("search_knowledge", {"query": "stop bit"}), ("ml_predict", {}), ("read_rtl", {"module": "uart_tx.v"}),
                      ("get_waveform", {"test": seen_test, "time_ns": 2000}), ("no_such_tool", {})]
            if body.get("tools") and len(tools_done) < len(script):
                n, a = script[len(tools_done)]
                msg = dict(role="assistant", content="", tool_calls=[{"function": {"name": n, "arguments": a}}])
            elif "verdict" in str(body.get("format")):
                msg = dict(role="assistant", content=json.dumps(dict(contradictions=["x"], verdict="reject")))
            else:
                msg = dict(role="assistant", content=json.dumps(GOOD))
            out = json.dumps(dict(message=msg)).encode()
            self.send_response(200); self.end_headers(); self.wfile.write(out)

        def log_message(self, *a):
            pass

    seen_test = load_report("D01")["failing_tests"][0]["test"]
    s = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setattr(llm, "HOST", f"http://127.0.0.1:{s.server_port}")
    yield seen
    s.shutdown()


def test_agent_loop(fake):
    r = triage.triage("D01", "agent")
    tools = [t["tool"] for t in r["trace"] if "tool" in t]
    assert tools == ["search_knowledge", "ml_predict", "read_rtl", "get_waveform", "no_such_tool"]
    assert not any("Tool error" in t["result"] for t in r["trace"] if "tool" in t)
    assert r["trace"][-1]["verdict"] == "reject"          # critic ran, then a second answer
    assert r["answer"]["bug_class"] == "stop_bit_low"


@pytest.mark.parametrize("mode", ["llm", "llm_rag"])
def test_single_call(fake, mode):
    assert triage.triage("D01", mode)["answer"]["suspect_module"] == "uart_tx.v"


def test_no_answer_leak(fake):
    """The LLM must never see the bug folder name or the answers file."""
    for i in range(1, 13):
        triage.triage(f"D{i:02d}", "agent")
    text = json.dumps(fake)
    for folder in (ROOT / "bugs").glob("bug*/"):
        assert folder.name not in text
    assert "answers.json" not in text


def test_evidence_check():
    assert triage.check_evidence(["bit lasts 17 clocks", "got 0xAB"], "a bit lasts 17 clocks") == "1/2"


def test_code_tool_hides_comments():
    assert "//" not in ToolBox("D01").tool_read_rtl("uart_tx.v")


def test_broken_json_is_asked_again(monkeypatch):
    answers = ['{"evidence": ["this never en', json.dumps(GOOD)]
    monkeypatch.setattr(llm, "chat", lambda *a, **k: dict(content=answers.pop(0)))
    assert triage.ask([])["bug_class"] == "stop_bit_low"
    answers[:] = ["{", "{"]
    with pytest.raises(ValueError):
        triage.ask([])
