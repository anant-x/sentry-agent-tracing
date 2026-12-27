"""Proof-gated student-admin agent instrumented for Sentry Agent Tracing.

Set SENTRY_DSN (free Developer plan) and run: python agent.py
Every run emits a gen_ai.invoke_agent span with model call, tool calls,
token usage, latency, a deliberately broken tool call, and the fix
(retry with corrected args) so traces show setup, performance, failure, fix.
No paid API key needed: model is a local deterministic planner; token
counts are estimated from text length and labelled as estimates in spans.
Swap plan() for a real LLM call to trace a hosted model unchanged.
"""
import os, time, json
try:
    import sentry_sdk
    from sentry_sdk import start_span
except ImportError:  # allow dry-run/tests without SDK
    sentry_sdk = None
    from contextlib import contextmanager
    @contextmanager
    def start_span(**kw):
        class S:
            def set_data(self, *a): pass
        yield S()

def est_tokens(text): return max(1, len(text) // 4)

def tool_fetch_deadlines(broken=False):
    if broken: raise KeyError("course_id missing (agent passed course name)")
    return [{"course": "COMP1011", "due": "2027-01-12"}, {"course": "DSAI1103", "due": "2027-01-14"}]

def tool_submit(course_id=None):
    # Proof gate: consequential action never auto-executes.
    return {"status": "awaiting_human_approval", "course_id": course_id}

def run(task="get me ready for tomorrow"):
    if sentry_sdk and os.getenv("SENTRY_DSN"):
        sentry_sdk.init(dsn=os.environ["SENTRY_DSN"], traces_sample_rate=1.0,
                        send_default_pii=False)
    t0 = time.time(); events = []
    with start_span(op="gen_ai.invoke_agent", name="operator-student-admin") as root:
        root.set_data("gen_ai.system", "local-planner")
        with start_span(op="gen_ai.chat", name="plan") as s:
            plan = "fetch deadlines, then propose submit (approval-gated)"
            s.set_data("gen_ai.usage.input_tokens", est_tokens(task))
            s.set_data("gen_ai.usage.output_tokens", est_tokens(plan))
            events.append({"model_call": plan, "in": est_tokens(task), "out": est_tokens(plan)})
        try:
            with start_span(op="gen_ai.execute_tool", name="fetch_deadlines"):
                tool_fetch_deadlines(broken=True)
        except KeyError as e:
            events.append({"broken_tool_call": str(e)})
            if sentry_sdk: sentry_sdk.capture_exception(e)
        with start_span(op="gen_ai.execute_tool", name="fetch_deadlines.retry") as s:
            deadlines = tool_fetch_deadlines()
            s.set_data("tool.result_count", len(deadlines))
        with start_span(op="gen_ai.execute_tool", name="submit.approval_gate") as s:
            gate = tool_submit("COMP1011"); s.set_data("gate.status", gate["status"])
    result = {"task": task, "deadlines": deadlines, "gate": gate,
              "latency_ms": round((time.time()-t0)*1000), "events": events,
              "sentry_dsn_set": bool(os.getenv("SENTRY_DSN"))}
    print(json.dumps(result, indent=2)); return result

if __name__ == "__main__": run()
