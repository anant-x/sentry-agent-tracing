# Sentry Agent Tracing · Student deadline demo

Compare two traces for the same task. A local planner requests a course deadline, then asks for approval before submission. Nothing is submitted. No paid API key is required.

## Run both paths

Use Python 3.12. Leave `SENTRY_DSN` unset to run locally. To send traces to your own Sentry project, set that environment variable privately before running the CLI.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt pytest
.venv/bin/python agent.py
.venv/bin/python agent.py --clean
.venv/bin/python -m pytest -q
```

| Run | First lookup | Retry | Submission gate | Total spans |
| --- | --- | --- | --- | --- |
| Default | `course_name` triggers a missing `course_id` error | Once with `course_id` | Awaiting human approval | 5 |
| `--clean` | `course_id` succeeds | None | Awaiting human approval | 4 |

Use `--course DSAI1103` to try the second sample course. In Sentry, open the `invoke_agent proof-gated-student-admin` trace. Compare the arguments on the two deadline calls, then inspect the final `submit` result. The tests capture SDK envelopes in memory to check the span relationships, statuses, arguments and approval result without uploading data.

The local planner is a deterministic function. The first argument mistake is deliberate, the deadlines are fixtures, and the chat span uses estimated token counts. No LLM runs. The updated version measures the planning step alone and records a retry only after the expected error. Unexpected errors stop the run.

## December 2026 challenge archive

The [published DEV article](https://dev.to/anantx/i-traced-my-proof-gated-student-agent-the-trace-caught-a-broken-tool-call-before-it-caught-me-2m1o) describes the [original version](https://github.com/anant-x/sentry-agent-tracing/tree/5a18bee). The comparison mode and tests in this branch came later.

![Redrawn Sentry timeline showing a failed deadline lookup, retry and approval gate](trace.svg)

The diagram redraws one [historical Sentry trace](https://anant-x.sentry.io/explore/traces/trace/62779817f92a4363a483a45c5f525a8e/) (workspace access may be required). That run took 51.35 ms, including an intentional 50 ms pause in the original script. Its 19 tokens were estimates. [Historical GitHub Actions run](https://github.com/anant-x/sentry-agent-tracing/actions/runs/52126326363).
