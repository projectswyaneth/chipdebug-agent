"""The tools the AI agent can use, like an engineer opening logs, waves and code."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agent"))
import vcd  # noqa: E402
from extract import table_around  # noqa: E402


def load_report(design):
    return json.loads((ROOT / "results/reports" / f"{design}.json").read_text())


def report_text(rep):
    """The failure report as short text for the LLM (without the ML numbers)."""
    out = [f"Design {rep['design']}, CLKS_PER_BIT = {rep['clks_per_bit']}", "", "FAILING TESTS"]
    out += [f"- {t['test']} at {t['time_ns']} ns: {t['error']}" for t in rep["failing_tests"]]
    out += ["", "PASSING TESTS: " + ", ".join(rep["passing_tests"]), "", "MEASURED FACTS"]
    out += [f"- {o}" for o in rep["observations"]]
    if rep["lint"]:
        out += ["", "LINT"] + [f"- {x}" for x in rep["lint"]]
    return "\n".join(out)


def _spec(name, desc, **props):
    return {"type": "function", "function": {
        "name": name, "description": desc,
        "parameters": {"type": "object", "properties": props, "required": list(props)}}}


SPECS = [
    _spec("search_knowledge", "Search the UART spec and debug notes.",
          query={"type": "string", "description": "symptoms or question"}),
    _spec("get_waveform", "Table of signal values just before a time in a FAILING test.",
          test={"type": "string", "description": "e.g. test_single_byte"},
          time_ns={"type": "integer", "description": "time in ns"}),
    _spec("read_rtl", "Read the Verilog source code of one module of this design.",
          module={"type": "string", "enum": ["uart_tx.v", "uart_rx.v", "uart_top.v"]}),
    _spec("ml_predict", "Top 3 guesses of the trained ML ensemble with probabilities. It can be wrong."),
]


class ToolBox:
    def __init__(self, design):
        self.report = load_report(design)
        # private: maps D01 -> real folder. Its name is never shown to the LLM.
        self._folder = json.loads((ROOT / "results/design_map.json").read_text())[design]
        self.used = []

    def call(self, name, args):
        self.used.append(name)
        fn = getattr(self, "tool_" + str(name), None)
        if fn is None:
            return f"Unknown tool {name}. Tools: {[s['function']['name'] for s in SPECS]}"
        try:
            return fn(**(args or {}))
        except Exception as e:                      # give the error back to the LLM
            return f"Tool error: {type(e).__name__}: {str(e).replace(self._folder, 'design')}"

    def tool_search_knowledge(self, query):
        from build_index import search
        return "\n\n".join(f"[{i}]\n{t}" for i, t, _ in search(query, 3))

    def tool_get_waveform(self, test, time_ns):
        failing = [t["test"] for t in self.report["failing_tests"]]
        if test not in failing:
            return f"Waveforms exist only for failing tests: {failing}"
        w = vcd.read(ROOT / "results/runs" / self._folder / f"{test}.vcd")
        return "\n".join(table_around(w, int(time_ns), self.report["clks_per_bit"]))

    def tool_read_rtl(self, module):
        if module not in ("uart_tx.v", "uart_rx.v", "uart_top.v"):
            return "Unknown module"
        code = (ROOT / "bugs" / self._folder / module).read_text()
        code = re.sub(r"//.*", "", code)            # comments describe the GOOD design
        return "\n".join(f"{i:3d} {x.rstrip()}" for i, x in enumerate(code.splitlines(), 1) if x.strip())

    def tool_ml_predict(self):
        sys.path.insert(0, str(ROOT / "ml"))
        from predict import predict
        p = predict(self.report["features"])
        return json.dumps(p["top3"])
