.PHONY: hello lint synth regression extract index dataset train triage eval test all wave
PY ?= python3

hello:            ## Phase 0/1: one byte, plain Verilog test bench
	mkdir -p results
	iverilog -g2012 -o results/hello.vvp tests/tb_simple.v rtl/*.v
	cd results && vvp hello.vvp
wave: hello       ## look at the waveform
	gtkwave results/simple.vcd
lint:             ## check the code style and common mistakes
	verilator --lint-only -Wall --top-module uart_top rtl/*.v && echo "Lint: clean"
synth:            ## Verilog -> gates
	mkdir -p results
	yosys -q -l results/synth.log scripts/synth.ys && tail -25 results/synth.log
regression:       ## 10 tests x 13 designs
	$(PY) regression/run_all.py
extract: 
	$(PY) agent/extract.py
index:
	$(PY) agent/build_index.py
dataset:          ## slow: simulates all bug variants (about 20 min on 2 cores)
	$(PY) ml/make_dataset.py
train:
	$(PY) ml/train.py
eval:
	$(PY) eval/evaluate.py
test:             ## checks the agent code with a fake LLM
	$(PY) -m pytest -q tests/test_agent.py
all: hello lint synth regression extract index train eval test
