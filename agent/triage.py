"""Phase 6: the AI triage agent.

    python agent/triage.py D03                  # full agent (needs Ollama)
    python agent/triage.py D03 --mode ml_rag    # no LLM needed

Modes (compared by eval/evaluate.py)
  ml_rag  : ML ensemble picks the class, RAG finds the note, a template writes the answer
  llm     : one LLM call, only the failure report
  llm_rag : one LLM call, failure report + notes from ChromaDB
  agent   : INVESTIGATOR agent uses tools step by step -> writes a diagnosis
            -> CRITIC agent checks it against the evidence -> final answer
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import llm  # noqa: E402
from classes import CLASSES, MODULES  # noqa: E402
from tools import SPECS, ToolBox, load_report, report_text  # noqa: E402

MODES = ["ml_rag", "llm", "llm_rag", "agent"]
MAX_STEPS = 8

TEXT = {"type": "string", "maxLength": 200}       # limits stop a small model from writing forever
SCHEMA = {"type": "object", "properties": {
    "evidence": {"type": "array", "items": TEXT, "minItems": 1, "maxItems": 4},
    "bug_class": {"type": "string", "enum": list(CLASSES) + ["other"]},
    "most_likely_cause": TEXT,
    "suspect_module": {"type": "string", "enum": MODULES},
    "suspect_signal": {"type": "string", "maxLength": 40},
    "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
    "next_check": TEXT}}
SCHEMA["required"] = list(SCHEMA["properties"])
CRITIC_SCHEMA = {"type": "object", "properties": {
    "contradictions": {"type": "array", "items": TEXT, "maxItems": 3},
    "verdict": {"type": "string", "enum": ["accept", "reject"]}},
    "required": ["contradictions", "verdict"]}

CLASS_TEXT = "\n".join(f"- {k}: {v[0]}" for k, v in CLASSES.items()) + "\n- other: none of these"
SYSTEM = f"""You are a chip debug engineer. A UART design in Verilog fails its tests.
Find the ONE root cause. Use evidence, do not guess. Copy real numbers from the report.
First decide if the transmitter or the receiver is wrong: if the TX line is correct, suspect the receiver.

Possible bug classes:
{CLASS_TEXT}"""
ANSWER = "Now give your final diagnosis as JSON. Every evidence item must be a fact you have really seen. " \
         "Give at most 4 evidence items. Use one short sentence for each text."


def rag_query(rep):
    """The abnormal facts make the best search query."""
    normal = ("correct in all", "is 1 in all", "timing is correct", ": works")
    odd = [o for o in rep["observations"] if not any(n in o for n in normal)]
    return " ".join(odd + [t["error"] for t in rep["failing_tests"][:2]])


def check_evidence(evidence, seen):
    """Simple hallucination check: do the numbers in the evidence exist in what was seen?"""
    ok = 0
    seen_nums = set(re.findall(r"0x[0-9A-Fa-f]+|\d+(?:\.\d+)?", seen.lower()))
    for e in evidence:
        ok += all(n in seen_nums for n in re.findall(r"0x[0-9a-f]+|\d+(?:\.\d+)?", e.lower()))
    return f"{ok}/{len(evidence)}"


def ask_json(messages, schema):
    """Ask for JSON. If the answer is cut off or broken, ask one more time."""
    for last_try in (False, True):
        try:
            ans = json.loads(llm.chat(messages, schema=schema)["content"])
            if all(k in ans for k in schema["required"]):
                return ans
            problem = "fields are missing"
        except json.JSONDecodeError as e:
            problem = str(e)
        print(f"    the JSON answer was broken ({problem})", file=sys.stderr)
        if last_try:
            raise ValueError("the LLM gave broken JSON two times")
        messages = messages + [dict(role="user", content="Your JSON was too long or broken. Answer again, much shorter: "
                                    "2 evidence items and very short sentences.")]


def ask(messages):
    return ask_json(messages, SCHEMA)


def run_ml_rag(design, trace):
    from build_index import search
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ml"))
    from predict import predict
    rep = load_report(design)
    p = predict(rep["features"])
    best = p["top3"][0]
    desc, signal, nxt = CLASSES[best["class"]]
    notes = [i for i, _, _ in search(rag_query(rep), 3)]
    trace.append(dict(ml_top3=p["top3"], models=p["models"], notes=notes))
    agrees = any(i.endswith("#" + best["class"]) for i in notes)
    conf = "high" if best["p"] > .7 and agrees else "medium" if best["p"] > .4 or agrees else "low"
    return dict(bug_class=best["class"], most_likely_cause=desc, suspect_module=p["module"],
                suspect_signal=signal, evidence=rep["observations"][:8], confidence=conf,
                next_check=nxt), report_text(rep)


def run_llm(design, trace, rag):
    rep = load_report(design)
    text = report_text(rep)
    if rag:
        from build_index import search
        hits = search(rag_query(rep), 4)
        trace.append(dict(notes=[i for i, _, _ in hits]))
        text += "\n\nNOTES FROM THE KNOWLEDGE BASE\n" + "\n\n".join(t for _, t, _ in hits)
    return ask([dict(role="system", content=SYSTEM),
                dict(role="user", content=text + "\n\n" + ANSWER)]), text


def run_agent(design, trace):
    box = ToolBox(design)
    text = report_text(box.report)
    seen = text
    msgs = [dict(role="system", content=SYSTEM + "\n\nYou have tools. Work step by step: search the notes, "
                 "ask the ML model, look at the waveform, and read the suspect module to confirm. "
                 "Stop when you can point to the wrong line."),
            dict(role="user", content=text)]
    # ---- agent 1: the investigator chooses tools until it is ready ----
    for _ in range(MAX_STEPS):
        m = llm.chat(msgs, tools=SPECS, max_tokens=400)
        msgs.append(m)
        calls = m.get("tool_calls") or []
        if not calls:
            break
        for c in calls:
            fn = c["function"]
            args = fn.get("arguments") or {}
            args = json.loads(args) if isinstance(args, str) else args
            print(f"  investigator uses {fn['name']} {args or ''}", file=sys.stderr, flush=True)
            result = box.call(fn["name"], args)
            seen += "\n" + result
            trace.append(dict(agent="investigator", tool=fn["name"], args=args, result=result[:600]))
            msgs.append(dict(role="tool", tool_name=fn["name"], content=result))
    msgs.append(dict(role="user", content=ANSWER))
    ans = ask(msgs)
    print(f"  investigator says: {ans['bug_class']}. Now the critic checks it", file=sys.stderr, flush=True)
    # ---- agent 2: the critic looks for facts that do not fit ----
    critic = ask_json([
        dict(role="system", content="You review a chip bug diagnosis. List facts in the report that the diagnosis "
             "cannot explain. Reject only if a fact clearly contradicts it."),
        dict(role="user", content=f"{text}\n\nBUG CLASSES\n{CLASS_TEXT}\n\nDIAGNOSIS\n{json.dumps(ans)}")],
        CRITIC_SCHEMA)
    trace.append(dict(agent="critic", **critic))
    if critic["verdict"] == "reject" and critic["contradictions"]:
        msgs += [dict(role="assistant", content=json.dumps(ans)),
                 dict(role="user", content="A reviewer found facts that may not fit: " + "; ".join(critic["contradictions"])
                      + ". Think again. Keep your answer if you are sure, or correct it. " + ANSWER)]
        ans = ask(msgs)
    return ans, seen


def triage(design, mode="agent"):
    trace, t0 = [], time.time()
    if mode == "ml_rag":
        ans, seen = run_ml_rag(design, trace)
    elif mode in ("llm", "llm_rag"):
        ans, seen = run_llm(design, trace, mode == "llm_rag")
    else:
        ans, seen = run_agent(design, trace)
    ans["evidence_numbers_verified"] = check_evidence(ans["evidence"], seen)
    return dict(design=design, mode=mode, seconds=round(time.time() - t0, 2), answer=ans, trace=trace)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("design", help="D01 ... D12 (see results/reports)")
    ap.add_argument("--mode", choices=MODES, default="agent")
    ap.add_argument("--trace", action="store_true", help="show every step")
    a = ap.parse_args()
    if a.mode != "ml_rag" and not llm.has_model(llm.MODEL):
        sys.exit(f"Ollama model '{llm.MODEL}' not found. Start Ollama and run: ollama pull {llm.MODEL}\n"
                 "Or use --mode ml_rag, which needs no LLM.")
    r = triage(a.design, a.mode)
    if a.trace:
        print(json.dumps(r["trace"], indent=2))
    print(json.dumps(r["answer"], indent=2))
    print(f"({r['seconds']} s)")
