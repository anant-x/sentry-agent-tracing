# sentry-agent-tracing

Proof-gated student admin agent traced with Sentry Agent Tracing — entry for the DEV Sentry Agent Tracing Challenge (https://dev.to/challenges/sentry-2026-12-02), submitted 27 Dec 2026.

Every run emits a `gen_ai.invoke_agent` span containing:

- a `gen_ai.chat` planner span (model, input/output messages, estimated token usage, latency),
- a deliberately broken `gen_ai.execute_tool` call (`fetch_deadlines` with a course name instead of `course_id`, raising `KeyError`),
- the retry with corrected arguments (the fix),
- a proof-gated `submit` tool that returns `awaiting_human_approval` and never auto-executes.

## Published post and real trace

- Published DEV post (27 Dec 2026): https://dev.to/anantx/i-traced-my-proof-gated-student-agent-the-trace-caught-a-broken-tool-call-before-it-caught-me-2m1o
- Real Sentry trace from that run: https://anant-x.sentry.io/explore/traces/trace/62779817f92a4363a483a45c5f525a8e/ (trace ID `62779817f92a4363a483a45c5f525a8e`; Sentry showed 1 agent run, 3 tool calls, 1 error, 1 LLM call, 19 tokens, 51.35ms)
- GitHub Actions run that sent real traces: https://github.com/anant-x/sentry-agent-tracing/actions/runs/52126326363
- `trace.svg` is a timeline **redrawn** from the Sentry Agent Activity view with the values Sentry showed, as labelled in the post — it is not a literal Sentry screenshot.

## What is real, and what is staged

Real: the Sentry Python SDK instrumentation and spans actually sent to Sentry
(the trace above), the `KeyError` raised by the broken tool call and recorded
as an error span, the corrected retry span, the proof-gated `submit` returning
`awaiting_human_approval` without executing, and the DSN kept as a GitHub
Actions secret, never committed.

Staged / hardcoded — this is a tracing demo, not a working agent:

- The "planner" is not a model: `plan` is a hardcoded string, chosen so the
  demo needs no paid API key. No LLM is called.
- Token counts are estimates (`len(text) // 4`), labelled
  `token_counts_are_estimates=true` in the span. The 19 tokens in the trace
  are estimated, not measured usage, and model cost is $0 because there is
  no model.
- The broken call and the fix are scripted, not emergent: `run()` deliberately
  calls `fetch_deadlines(broken=True)` first, then retries with corrected
  arguments as the next hardcoded step. No model made the mistake and no
  recovery logic decided the retry.
- Tool results are hardcoded too (the two deadlines and their dates), the
  `submit` course is hardcoded, and most of the planner span's ~50ms latency
  is an artificial `time.sleep(0.05)`, not model latency.

Swap the hardcoded planner for a hosted LLM call and the same spans would
carry real usage and latency; as submitted, they demonstrate trace shape,
failure visibility, and the approval gate.

## Run it

    pip install -r requirements.txt
    SENTRY_DSN=<your free Sentry DSN> python agent.py
    python -m pytest -q

GitHub Actions runs the tests and the agent on every push (DSN stored as the `SENTRY_DSN` Actions secret): https://github.com/anant-x/sentry-agent-tracing/actions

`DEV_POST.md` is the early pre-publication draft (it still contains placeholders and `published: false`); the canonical submission is the published DEV post linked above, which differs from that draft.
