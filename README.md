# ChipDebug Agent

**Finds bugs in a Verilog chip design by reading failing test logs and waveforms.**
It joins Verilog, Python/cocotb verification, machine learning, RAG and LLM agents in one flow.

### [Play the live demo: can you find the bug before the AI?](https://projectswyaneth.github.io/chipdebug-agent/)

[![Demo: the correct chip (white) and a broken chip (orange)](docs/demo.gif)](https://projectswyaneth.github.io/chipdebug-agent/)

White is the correct chip, orange is a broken one. The demo shows saved results from real simulations.

## The problem
When a chip test fails, an engineer reads long logs and waveforms to find out why. This project does a small version of that "debug triage": it takes a failing design and answers *which bug, which file, which signal, and what is the evidence*.

## How it works

```mermaid
flowchart LR
  A[UART in Verilog<br/>+ 12 injected bugs] --> B[cocotb regression<br/>10 tests, assertions, lint]
  B --> C[Fact extractor<br/>logs + VCD waveforms]
  C --> D[ML ensemble<br/>best 3 of 10 models]
  C --> E[Investigator agent<br/>local LLM with tools]
  D -->|tool| E
  F[(ChromaDB<br/>spec + debug notes)] -->|RAG tool| E
  G[Waveforms and RTL] -->|tools| E
  E --> H[Critic agent<br/>checks the evidence]
  H --> I[Diagnosis in JSON]
```

| Part | What is inside |
|---|---|
| `rtl/` | UART transmitter, receiver and loopback top in Verilog (8N1) |
| `tests/` | 10 cocotb tests, a SystemVerilog assertion checker, a plain Verilog test bench |
| `bugs/` | 12 broken designs and the program that makes them |
| `regression/` | Runs all tests on all designs |
| `agent/` | Extractor, RAG index, tools, the two agents |
| `ml/` | Dataset maker, training and validation, trained model |
| `eval/` | Measures how often the answers are right |
| `docs/` | Charts used on this page |

## Results

![UART frame](docs/uart_frame.png)

**Verification.** The correct design passes 10/10 tests and is lint clean. All 12 buggy designs are caught. Synthesis with Yosys gives 333 generic cells, 74 of them flip-flops.

**Machine learning.** 210 training runs from 53 bug variants, 69 measured facts, 12 bug classes. Validation is grouped by variant, so each model is tested on ways of making a bug that it never saw.

| Model (nested validation) | Accuracy on unseen variants |
|---|---|
| Logistic Regression | 88.8% ± 5.3 |
| Extra Trees | 87.9% ± 6.7 |
| LightGBM | 87.7% ± 7.6 |
| **Ensemble of the three** | **92.7% ± 7.1** (right answer in top 3: 96.3%) |

![Model comparison](docs/model_comparison.png)
![Confusion matrix](docs/confusion_matrix.png)

**The 12 official bugs (never used for training).**

| Mode | Bug class correct | Right file | Seconds per bug |
|---|---|---|---|
| **ML ensemble + RAG (`ml_rag`)** | **11/12** | **12/12** | 0.1 |
| LLM only (`llm`) | 4/12 | 12/12 | 15 |
| LLM + RAG (`llm_rag`) | 7/12 | 10/12 | 16 |
| Full agent (`agent`) | 4/12 | 9/12 | 152 |

LLM: `qwen3:4b-instruct`, run locally with Ollama on a laptop.

**What we learned**
- **The trained ML models beat the small LLM**, and they are much faster. So the ML ensemble gives the main answer in this project.
- **RAG helped the LLM**: from 4 to 7 correct bug classes, although the right file went from 12 to 10.
- **More agents were not better here.** The investigator's first answer was right for 6 of 12 bugs. After the critic it was 4 of 12: the critic made it change two right answers (D01 and D10) and fixed none.
- **Neural search was not better than word search.** The right note was in the first 3 results for 8/12 bugs with `nomic-embed-text`, and 11/12 with TF-IDF. The notes and the reports share exact signal names, which suits word search.
- With only 12 bugs, a difference of 1 or 2 bugs can be luck.

## Explore the results
Open the [live demo](https://projectswyaneth.github.io/chipdebug-agent/), or double-click `results_viewer.html` after you download the project. Pick a bug to see its wave, its failed tests, the answer of every method and the wrong Verilog line, or play **guess the bug** against the AI agent. After new runs, make the page again with `python scripts/make_viewer.py`.

## Run it (Ubuntu 24.04 or WSL)

```bash
bash scripts/setup.sh                       # once
source ~/chipdebug-venv/bin/activate        # in every new terminal
make lint hello synth                       # Verilog flow
make regression extract index               # tests, facts, RAG index
make train                                  # compare and train the ML models
python agent/triage.py D01 --mode ml_rag    # diagnosis without an LLM
```

With the LLM agents (needs [Ollama](https://ollama.com)):

```bash
ollama pull qwen3:4b-instruct
ollama pull nomic-embed-text
make index                                  # now uses neural embeddings
python agent/triage.py D01 --trace          # watch the agent work
make eval                                   # measures all four modes
```

Use another model with `CHIPDEBUG_LLM=<name>`. `make wave` opens GTKWave.

## Honest limits
- It is one small design with one bug at a time and 12 known bug classes. A real chip is much harder.
- The dataset is small (53 variants). The best models are close together, inside the error bars.
- Five yes/no facts were added after looking at the first cross-validation errors (ensemble 83% → 93%), so the 93% is a little optimistic.
- The bug classes and the debug notes were written by someone who knew the 12 bugs.
- The one official miss is the missing start bit. It looks like a "bits shifted" problem.
- The weakest class is `fsm_wrong_next_state`: only 33% on unseen variants, because it has just 3 training variants. More variants would help.
- The agents get neutral names (D01 ... D12). They never see `answers.json`, the bug folder names or the code comments.
