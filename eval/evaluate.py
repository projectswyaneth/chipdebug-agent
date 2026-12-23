"""Phase 7: how often is the agent right?

    python eval/evaluate.py                       # every mode that can run here
    python eval/evaluate.py --modes llm llm_rag   # choose modes

This is the only program (besides the bug maker) that opens bugs/answers.json.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agent"))
import llm  # noqa: E402
from build_index import client, search  # noqa: E402
from tools import load_report  # noqa: E402
from triage import MODES, rag_query, triage  # noqa: E402


def run(design, mode):
    """Run one case. Finished LLM answers are saved, so a stopped run can continue later."""
    if mode == "ml_rag":
        return triage(design, mode)
    # the key changes when the model, the report, the notes or the agent code changes
    parts = [llm.MODEL, str(llm.CTX), mode, (ROOT / "results/reports" / f"{design}.json").read_text()]
    parts += [f.read_text() for f in sorted((ROOT / "agent").glob("*.py")) + sorted((ROOT / "agent/knowledge").glob("*.md"))]
    parts.append(json.dumps(client().get_collection("notes").metadata))
    if mode == "agent":
        parts.append(hashlib.md5((ROOT / "ml/model.joblib").read_bytes()).hexdigest())
    key = hashlib.md5("".join(parts).encode()).hexdigest()[:10]
    f = ROOT / "results/llm_cache" / f"{mode}_{design}_{key}.json"
    if f.exists():
        return json.loads(f.read_text())
    r = triage(design, mode)
    f.parent.mkdir(exist_ok=True)
    f.write_text(json.dumps(r, indent=1))
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modes", nargs="+", choices=MODES)
    a = ap.parse_args()
    has_llm = llm.has_model(llm.MODEL)
    modes = a.modes or (MODES if has_llm else ["ml_rag"])
    if not has_llm and any(m != "ml_rag" for m in modes):
        sys.exit(f"LLM modes need Ollama with the model {llm.MODEL}. Run: ollama pull {llm.MODEL}")

    answers = json.loads((ROOT / "bugs/answers.json").read_text())
    names = json.loads((ROOT / "results/design_map.json").read_text())
    path = ROOT / "results/evaluation.json"
    old = json.loads(path.read_text()) if path.exists() else {}

    # RAG alone: is the right note among the first k search results?
    hit = {1: 0, 3: 0, 4: 0}
    for d, real in names.items():
        ids = [i.split("#")[1] for i, _, _ in search(rag_query(load_report(d)), 4)]
        for k in hit:
            hit[k] += answers[real]["label"] in ids[:k]
    old["retrieval"] = {f"hit@{k}": f"{v}/{len(names)}" for k, v in hit.items()}
    print("RAG search:", old["retrieval"])

    for mode in modes:
        cases = []
        for d, real in names.items():
            true = answers[real]
            try:
                r = run(d, mode)
            except OSError as e:                # Ollama stopped or timed out: this is not a wrong answer
                sys.exit(f"\nThe LLM did not answer ({e}). Finished answers are saved. Check Ollama and run this again.")
            except Exception as e:              # a crash or broken JSON counts as wrong
                r = dict(seconds=0, answer=dict(bug_class=f"error: {e}", suspect_module="", evidence_numbers_verified="0/0"))
            ans = r["answer"]
            c = dict(design=d, bug=real, true=true["label"], predicted=ans["bug_class"],
                     class_ok=ans["bug_class"] == true["label"], module_ok=ans["suspect_module"] == true["module"],
                     seconds=r["seconds"], evidence=ans["evidence_numbers_verified"], confidence=ans.get("confidence"))
            cases.append(c)
            print(f"  {mode:8s} {d} {'OK   ' if c['class_ok'] else 'WRONG'} {c['predicted']:24s} true: {c['true']}", flush=True)
        n = len(cases)
        old[mode] = dict(llm=None if mode == "ml_rag" else llm.MODEL, n=n,
                         top1=sum(c["class_ok"] for c in cases), module=sum(c["module_ok"] for c in cases),
                         mean_seconds=round(sum(c["seconds"] for c in cases) / n, 2), cases=cases)
        path.write_text(json.dumps(old, indent=1) + "\n")

    lines = ["| Mode | LLM | Bug class correct | Right file | Seconds per bug |", "|---|---|---|---|---|"]
    for m in MODES:
        if m in old:
            r = old[m]
            lines.append(f"| {m} | {r['llm'] or '-'} | {r['top1']}/{r['n']} | {r['module']}/{r['n']} | {r['mean_seconds']} |")
        else:
            lines.append(f"| {m} | not run yet | | | |")
    path.write_text(json.dumps(old, indent=1) + "\n")
    (ROOT / "results/evaluation.md").write_text("\n".join(lines) + "\n")
    print("\n" + "\n".join(lines))


if __name__ == "__main__":
    main()
