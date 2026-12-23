"""Small helper: compile one design with Icarus and run cocotb tests on it."""
import contextlib
import io
import logging
import os
import re
import subprocess
import sys
from pathlib import Path

from cocotb_tools.runner import get_results, get_runner

ROOT = Path(__file__).resolve().parent.parent
TB = ROOT / "tests"
sys.path.insert(0, str(TB))              # cocotb looks for test_uart.py here
TESTS = re.findall(r"^async def (test_\w+)", (TB / "test_uart.py").read_text(), re.M)


def lint(design):
    """Run Verilator lint. Returns the warnings, e.g. ['BLKSEQ uart_tx.v:45 ...']."""
    cmd = ["verilator", "--lint-only", "-Wall", "-Wno-fatal", "--top-module", "uart_top"]
    files = [str(Path(design) / f) for f in ("uart_top.v", "uart_tx.v", "uart_rx.v")]
    try:
        out = subprocess.run(cmd + files, capture_output=True, text=True).stderr
    except FileNotFoundError:
        sys.exit("verilator not found. Run: sudo apt install verilator")
    found = re.findall(r"%Warning-(\w+): \S*?(\w+\.v):(\d+):\d+: (.*)", out)
    return [f"{kind} {f}:{line} {msg}" for kind, f, line, msg in found]


def run_design(design, work, clks_per_bit=16, seed=1, tests=None):
    """Runs every test in its own simulation. Returns a list of result dicts."""
    design, work = Path(design).resolve(), Path(work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    env = {"CLKS_PER_BIT": str(clks_per_bit), "TEST_SEED": str(seed),
           "COCOTB_ANSI_OUTPUT": "0"}
    os.environ["SIM_CMD_SUFFIX"] = "-vcd"   # the runner turns waveforms off; turn them on again
    sources = [design / f for f in ("uart_tx.v", "uart_rx.v", "uart_top.v")]
    sources += [TB / "uart_checker.sv", TB / "tb_top.sv"]
    runner = get_runner("icarus")
    logging.disable(logging.INFO)
    with contextlib.redirect_stdout(io.StringIO()):
        runner.build(sources=sources, hdl_toplevel="tb_top", build_dir=work / "build",
                     parameters={"CLKS_PER_BIT": clks_per_bit}, always=True,
                     log_file=work / "build.log")
    results = []
    for test in tests or TESTS:
        log, vcd, xml = work / f"{test}.log", work / f"{test}.vcd", work / f"{test}.xml"
        with contextlib.redirect_stdout(io.StringIO()):
            try:
                runner.test(hdl_toplevel="tb_top", test_module="test_uart", testcase=test,
                            build_dir=work / "build", test_dir=work, extra_env=env,
                            plusargs=[f"+vcd={vcd}"], results_xml=str(xml), log_file=log)
            except (SystemExit, RuntimeError):
                pass
        text = log.read_text(errors="replace")
        n, bad = get_results(xml) if xml.exists() else (0, 1)
        if "_setup_regression_manager" in text:
            raise RuntimeError(f"cocotb could not start, see {log}")
        first = re.search(r"FAIL (test_\w+): (.*) at time (\d+) ns", text)
        end = re.findall(r"^\s*([\d.]+)ns", text, re.M)
        results.append(dict(
            test=test, passed=bool(n == 1 and bad == 0),
            message=first.group(2) if first else ("" if n == 1 and bad == 0 else "test crashed or timed out"),
            fail_time_ns=int(first.group(3)) if first else None,
            sim_time_ns=float(end[-1]) if end else 0.0, log=str(log), vcd=str(vcd)))
    return results
