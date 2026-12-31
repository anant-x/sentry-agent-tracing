# Tracing a student deadline agent with Sentry

When an agent calls a tool with the wrong argument, did the model make the mistake or did the application change its output? This demo records both sides of the handoff. Qwen generates a deadline lookup, a Python adapter passes it to the tool, and a separate gate stops submission until a person approves it.

## See the trace

In the [December 31 GitHub Actions run](https://github.com/anant-x/sentry-agent-tracing/actions/runs/52965115187), Sentry recorded **1.02 seconds, five spans and 93 tokens** (76 input and 17 output). This is one CPU run. No hosted model API was billed. [Open the Sentry trace](https://anant-x.sentry.io/explore/traces/trace/f7bbb0ca02714510a0483f6dfabd1237/) with workspace access, or inspect these screenshots from Agent Activity.

**1. The model returned the right argument.** Qwen produced `course_id` for COMP1011. The first tool call received `course_name` instead. The mismatch pinpoints the deliberately injected adapter error.

![Sentry Agent Activity showing Qwen's JSON output, 93 tokens and both tool calls](sentry-qwen.jpg)

**2. The retry succeeded and submission stopped.** The retry passed the original validated argument. The submit tool returned `awaiting_human_approval`. No assignment was sent.

![Sentry submit span with the human approval status after a successful retry](sentry-approval.jpg)

## Reproduce it

Use Python 3.12 and a CPU. The first run downloads about 1 GB of pinned [Qwen2.5-0.5B-Instruct weights and tokenizer](https://huggingface.co/onnx-community/Qwen2.5-0.5B-Instruct/tree/22942cb7d7ba4cc81bb4673549ca4d4614469b5e) to the Hugging Face cache. Model inference runs on the local machine or GitHub runner. No paid model API key is required.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt pytest
.venv/bin/python agent.py
.venv/bin/python agent.py --clean --course DSAI1103
.venv/bin/python -m pytest -q
```

Leave `SENTRY_DSN` unset for local results. To collect traces, set it privately in the shell that runs the CLI. Open the printed trace ID in Sentry and choose **Agent Activity → Timeline**. The GitHub Actions workflow uses a repository secret. After the first download, set `HF_HUB_OFFLINE=1` for offline inference. Run `python -m pytest -q test_agent.py` for just the isolated tests.

| Run | First lookup | Retry | Final gate |
| --- | --- | --- | --- |
| Default | Adapter injects `course_name`, causing a KeyError | Once with the model's validated `course_id` | Awaiting human approval |
| `--clean` | Uses the model's validated `course_id` directly | None | Awaiting human approval |

## What the model decides

[The planner](planner.py) uses ONNX Runtime to run the FP16 Qwen model. Each decoding step selects the highest-scoring allowed token. The grammar permits one read-only tool and two course IDs. The model must choose the course. [The agent](agent.py) independently checks the decoded action against the requested course before calling any tool. Invalid plans and inference failures stop the run.

The chat span counts the actual prompt tokens, including the system instructions and chat template, and generated tokens including the end marker. The CLI loads the weights before tracing so the measured inference excludes setup. The examples use synthetic deadlines. The submission tool only returns a pending approval and cannot submit anything.

## What failed during development

The [first Linux run](https://github.com/anant-x/sentry-agent-tracing/actions/runs/52964497769) caught two problems that passed locally. Free-form decoding added Markdown around a JSON object and shortened DSAI1103 to DSA1103. The grammar now rules out both malformed responses. A [later test](https://github.com/anant-x/sentry-agent-tracing/actions/runs/52964954720) also caught an int8 model selecting a valid but incorrect course. The agent refused the lookup. The demo now uses FP16 weights and keeps that independent check. The tests exercise both courses with the actual model, reject unexpected actions and inspect the spans captured in memory.

## Original challenge entry · December 27, 2026

The [published DEV article](https://dev.to/anantx/i-traced-my-proof-gated-student-agent-the-trace-caught-a-broken-tool-call-before-it-caught-me-2m1o) describes the [original demo](https://github.com/anant-x/sentry-agent-tracing/tree/5a18bee), which used a scripted planner, an artificial pause and estimated token counts. The Qwen integration and new screenshots were added after the challenge. The historical [Sentry trace](https://anant-x.sentry.io/explore/traces/trace/62779817f92a4363a483a45c5f525a8e/) is shown below for comparison.

![Original Sentry Agent Activity view with the scripted planner and 19 estimated tokens](sentry-original.jpg)
