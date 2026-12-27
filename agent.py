"""Proof-gated student-admin agent instrumented for Sentry Agent Tracing.

Set SENTRY_DSN (free Developer plan) and run: python agent.py
Every run emits a gen_ai.invoke_agent span with model call, tool calls,
token usage, latency, a deliberately broken tool call, and the fix
(retry with corrected args) so traces show setup, performance, failure, fix.
No paid API key needed: model is a local deterministic planner; token
counts are estimated from text length and labelled as estimates in spans.
Swap plan() for a real LLM call to trace a hosted model unchanged.
Instrumentation follows Sentry Python SDK 3.x manual agent tracing:
start_span(name=..., attributes={"sentry.op": "gen_ai.*", ...}).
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
            status = None
            def set_data(self, *a): pass
            def set_attribute(self, *a): pass
        yield S()

AGENT = "proof-gated-student-admin"
MODEL = "local-deterministic-planner"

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
                        environment="challenge-demo")
    messages = [{"role": "user", "parts": [{"type": "text", "content": task}]}]
    with start_span(name=f"invoke_agent {AGENT}", attributes={
        "sentry.op": "gen_ai.invoke_agent",
        "gen_ai.operation.name": "invoke_agent",
        "gen_ai.agent.name": AGENT,
        "gen_ai.input.messages": json.dumps(messages),
    }) as agent_span:
        # 1) Model/planner call
        t0 = time.time()
        with start_span(name=f"chat {MODEL}", attributes={
            "sentry.op": "gen_ai.chat",
            "gen_ai.operation.name": "chat",
            "gen_ai.provider.name": "local",
            "gen_ai.request.model": MODEL,
            "gen_ai.agent.name": AGENT,
            "gen_ai.system_instructions": "Plan tool calls; never submit without human proof.",
            "gen_ai.input.messages": json.dumps(messages),
        }) as span:
            time.sleep(0.05)
            plan = "fetch deadlines, then submit COMP1011 after human proof"
            span.set_attribute("gen_ai.response.model", MODEL)
            span.set_attribute("gen_ai.output.messages", json.dumps(
                [{"role": "assistant", "parts": [{"type": "text", "content": plan}]}]))
            span.set_attribute("gen_ai.usage.input_tokens", est_tokens(task))
            span.set_attribute("gen_ai.usage.output_tokens", est_tokens(plan))
            span.set_attribute("token_counts_are_estimates", True)
        # 2) Broken tool call (visible failure)
        try:
            with start_span(name="execute_tool fetch_deadlines", attributes={
                "sentry.op": "gen_ai.execute_tool",
                "gen_ai.operation.name": "execute_tool",
                "gen_ai.agent.name": AGENT,
                "gen_ai.tool.name": "fetch_deadlines",
                "gen_ai.tool.call.arguments": json.dumps({"course_name": "COMP1011"}),
            }) as span:
                try:
                    tool_fetch_deadlines(broken=True)
                except Exception as exc:
                    span.status = "error"
                    span.set_attribute("error.type", type(exc).__name__)
                    span.set_attribute("sentry.status.message", repr(exc))
                    raise
        except KeyError:
            pass  # agent recovers below; failure stays in trace
        # 3) Retry with corrected args (the fix)
        with start_span(name="execute_tool fetch_deadlines", attributes={
            "sentry.op": "gen_ai.execute_tool",
            "gen_ai.operation.name": "execute_tool",
            "gen_ai.agent.name": AGENT,
            "gen_ai.tool.name": "fetch_deadlines",
            "gen_ai.tool.call.arguments": json.dumps({"course_id": "COMP1011"}),
        }) as span:
            deadlines = tool_fetch_deadlines(broken=False)
            span.set_attribute("gen_ai.tool.call.result", json.dumps(deadlines))
        # 4) Proof-gated consequential tool
        with start_span(name="execute_tool submit", attributes={
            "sentry.op": "gen_ai.execute_tool",
            "gen_ai.operation.name": "execute_tool",
            "gen_ai.agent.name": AGENT,
            "gen_ai.tool.name": "submit",
            "gen_ai.tool.call.arguments": json.dumps({"course_id": "COMP1011"}),
        }) as span:
            result = tool_submit("COMP1011")
            span.set_attribute("gen_ai.tool.call.result", json.dumps(result))
        output = {"plan": plan, "deadlines": deadlines, "submit": result, "gate": result, "events": ["model_call", "broken_tool_call: fetch_deadlines KeyError course_id missing", "retry_with_corrected_args", "proof_gate: awaiting_human_approval"],
                  "planner_latency_s": round(time.time() - t0, 3)}
        agent_span.set_attribute("gen_ai.output.messages", json.dumps(
            [{"role": "assistant", "parts": [{"type": "text", "content": json.dumps(output)}]}]))
    if sentry_sdk:
        sentry_sdk.flush(timeout=5)
    return output

if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
