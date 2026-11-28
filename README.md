# Agent Handoff Testbed

A live LLM agent that files an expense report on a controlled website and asks a person
for help at planted moments. The way it asks (information type, timing, modality) is
configurable, so different handoff designs can be compared. Built for the ISE 298 project
"Designing Handoff Requests for AI Agents" (San José State University, advisor Dr. Gaojian Huang).

## Demo

https://github.com/user-attachments/assets/bdab84c5-6731-4b3c-a40e-1571d6e9639f

The recording shows one full session with banner handoff requests (explain-type, immediate
timing), then a session with notification handoff requests (instruct-type, advance timing).

## Quick start

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open http://localhost:8000, pick the settings in the setup box, and click **Start**.

* **scripted** backend: needs no API key. The agent always takes the same steps. Use it for demos and testing.
* **claude** backend: the real LLM agent. Set your key first, then restart the server:

```bash
export ANTHROPIC_API_KEY=sk-ant-...
export TESTBED_MODEL=claude-sonnet-5-5   # optional; or type a model name in the setup box
uvicorn app.main:app --reload
```

### Free option: a local model with Ollama

No API key or credits needed. The model runs on your own computer.

```bash
# 1. Install Ollama from https://ollama.com/download and open it once
# 2. Download a model (about 5 GB; use qwen3:4b instead on a Mac with 8 GB of memory)
ollama pull qwen3:8b
# 3. Run the testbed with the local backend
python tools/run_reliability.py --backend local --repeats 1
```

In the web app, choose **local** as the agent backend. To use a different model, set
`TESTBED_LOCAL_MODEL` or type its name in the setup box. Small local models are slower and
make more mistakes than Claude; the scenario controller still guarantees every handoff fires.

## What the participant sees

* **Left:** an arithmetic task (the secondary task that keeps attention away from the agent) and a live feed of the agent's actions.
* **Right:** the receipts, the expense report being filled in, and the travel policy.
* When the agent needs help, it pauses and shows a handoff request. The participant responds, and the agent carries on with their decision.

## Design conditions

| Factor | Levels |
|---|---|
| Information type | `inform` (generic "I need your help"), `instruct` (what to do), `explain` (what is wrong and why) |
| Timing | `immediate` (at the problem step), `advance` (one step earlier: when the receipt is read, or at report review) |
| Modality | `banner` (in-page banner, silent), `notification` (system notification + tone + corner alert) |

## Planted scenarios

Shown for receipt set A. Sets B–F have the same structure with different merchants and amounts.

| Scenario | Receipt | Correct answer |
|---|---|---|
| Amount mismatch | R2 Marriott: receipt $412.60, card $421.60 | 412.60 (policy reimburses the receipt amount) |
| Missing field | R3 Uber: no category | Ground transportation |
| Policy limit | R5 Morton's: $186 meal, $75 limit | Exclude from report |
| Possible duplicate | R7 = R6 Staples, same receipt no. | Remove duplicate |
| Final submission | report submit (irreversible) | Submit report |

The scenario controller, not the LLM, decides when each handoff fires, so every participant
meets the same five handoffs regardless of how the model behaves. If the agent skips the
advance step (for example, creates an expense without reading the receipt first), the handoff
fires late at the problem step and is marked `planned = 0` in the log.

## Data

Everything is stored in `data/testbed.db` (SQLite). Download the handoff log from the link in
the setup box, or from `/api/export/handoffs.csv`. One row per handoff:

| Column | Meaning |
|---|---|
| `trigger_point`, `planned` | which agent step triggered it; 1 = at the intended point |
| `answer`, `expected`, `correct` | the person's decision and whether it was right |
| `display_latency_s` | trigger to on-screen |
| `time_to_open_s` | on-screen to the person opening the request |
| `time_to_resolve_s` | on-screen to the person's final answer (response time) |

The `events` table holds the full trace (every tool call, model response and handoff event),
and the `secondary` table holds the arithmetic answers.

## Reliability check

```bash
python tools/run_reliability.py                                # scripted agent, all 12 conditions
python tools/run_reliability.py --backend claude --repeats 3   # Claude (uses API credits)
python tools/run_reliability.py --backend local --repeats 3    # free local model via Ollama
```

It runs every condition with a simulated person and reports, per scenario, whether the handoff
fired exactly once, at its planned point, and whether the final report came out correct.

## Running the study

```bash
python tools/sample_size.py                          # N for the recommended design (prints 19; use 24)
python tools/make_schedule.py --participants 24      # counterbalanced schedule.csv
python tools/analyze.py data/testbed.db              # measures_by_handoff.csv + measures_by_condition.csv
```

Recommended design: information type (3) × timing (2) within subjects, six blocks per person,
each block with its own receipt set (A–F); modality between subjects. In the setup box, enter the
participant ID, block number, condition and receipt set from `schedule.csv` for each block.

Running anyone other than yourself and recording their data is human-subjects research.
Confirm IRB coverage before running participants.

## Project layout

```
app/scenarios.py   seed data, receipt sets A–F and the five planted problems
app/handoff.py     builds each handoff message from the design condition
app/controller.py  scenario controller and the agent's tools
app/agent.py       tool-calling loops for Claude and local models, and the scripted agent
app/main.py        FastAPI server and API
app/static/        participant interface
tools/             reliability test, schedule generator, analysis, sample size
```
