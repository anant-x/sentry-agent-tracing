---
title: "I traced my proof-gated student agent: the trace caught a broken tool call before it caught me"
published: false
tags: devchallenge, sentrychallenge, ai, python
---

This is a submission for the Sentry Agent Tracing Challenge.

## What I built
Operator, a proof-gated student-admin agent: it fetches deadlines, proposes actions, and never auto-executes consequential ones (submit/send/delete wait for exact-action human approval). Code: LINK_TO_REPO. Demo: LINK_TO_DEMO.

## How the agent is set up
One `gen_ai.invoke_agent` root span, a `gen_ai.chat` planning span with input/output token usage, and `gen_ai.execute_tool` spans per tool call. Free Sentry Developer plan, `traces_sample_rate=1.0`, no PII.

## How it performs
[INSERT REAL NUMBERS FROM SENTRY: p50 latency, tokens per run, runs]
Local planner, so model cost is $0; token counts are text-length estimates labelled in spans. The point is the trace shape survives swapping in a hosted model unchanged.

## What went wrong
[INSERT SENTRY SCREENSHOT: broken tool call]
First run: `fetch_deadlines` raised `KeyError: course_id missing` because the agent passed a course name. Without tracing this looked like a silent empty result.

## How I fixed it
[INSERT SENTRY SCREENSHOT: successful retry span tree]
Retry with corrected args inside its own span; the approval gate span proves submit stopped at `awaiting_human_approval` instead of executing. Executed is not verified, and proposed is not approved.

## Bonus
Broken tool call + wasted tokens on the failed call, both visible in one trace. Conversations view: [INSERT IF USED].
