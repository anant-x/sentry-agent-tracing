# sentry-agent-tracing

Proof-gated student admin agent traced with Sentry Agent Tracing — entry for the DEV Sentry Agent Tracing Challenge (https://dev.to/challenges/sentry-2026-12-02).

Every run emits a `gen_ai.invoke_agent` span containing:

- a `gen_ai.chat` planner span (model, input/output messages, estimated token usage, latency),
- a deliberately broken `gen_ai.execute_tool` call (`fetch_deadlines` with a course name instead of `course_id`, raising `KeyError`),
- the retry with corrected arguments (the fix),
- a proof-gated `submit` tool that returns `awaiting_human_approval` and never auto-executes.

The planner is a local deterministic model so the demo needs no paid API key; token counts are estimates and are labelled `token_counts_are_estimates=true` in the span. Swap the planner for a hosted LLM call and the same spans carry real usage.

## Run it

    pip install -r requirements.txt
    SENTRY_DSN=<your free Sentry DSN> python agent.py
    python -m pytest -q

GitHub Actions runs the tests and the agent on every push (DSN stored as the `SENTRY_DSN` Actions secret): https://github.com/anant-x/sentry-agent-tracing/actions

`DEV_POST.md` is the draft of the DEV submission post.
