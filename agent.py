"""Compare a scripted tool-argument failure with a healthy local plan."""

import argparse
import json
import os
import time

import sentry_sdk
from sentry_sdk import start_span

AGENT = "proof-gated-student-admin"
MODEL = "local-deterministic-planner"
DEADLINES = {"COMP1011": "2027-01-12", "DSAI1103": "2027-01-14"}


def est_tokens(text):
    return max(1, len(text) // 4)


def tool_fetch_deadlines(**arguments):
    course = arguments["course_id"]
    return [{"course": course, "due": DEADLINES[course]}]


def tool_submit(course_id):
    return {"status": "awaiting_human_approval", "course_id": course_id}


def call_tool(name, tool, arguments):
    with start_span(
        name=f"execute_tool {name}",
        attributes={
            "sentry.op": "gen_ai.execute_tool",
            "gen_ai.operation.name": "execute_tool",
            "gen_ai.agent.name": AGENT,
            "gen_ai.tool.name": name,
            "gen_ai.tool.call.arguments": json.dumps(arguments),
        },
    ) as span:
        try:
            result = tool(**arguments)
        except Exception as exc:
            span.status = "error"
            span.set_attribute("error.type", type(exc).__name__)
            span.set_attribute("sentry.status.message", str(exc))
            raise
        span.set_attribute("gen_ai.tool.call.result", json.dumps(result))
        return result


def message(role, text):
    return json.dumps([{"role": role, "parts": [{"type": "text", "content": text}]}])


def run(task="get me ready for tomorrow", *, simulate_error=True):
    # Only send a synthetic instruction and an allowlisted course to the trace.
    course = next((code for code in DEADLINES if code in task.upper()), "COMP1011")
    instruction = (
        f"Check deadlines for {course} and request approval before submitting."
    )
    messages = message("user", instruction)
    events = []
    with start_span(
        name=f"invoke_agent {AGENT}",
        attributes={
            "sentry.op": "gen_ai.invoke_agent",
            "gen_ai.operation.name": "invoke_agent",
            "gen_ai.agent.name": AGENT,
            "gen_ai.input.messages": messages,
            "demo.simulate_error": simulate_error,
        },
    ) as agent_span:
        with start_span(
            name=f"chat {MODEL}",
            attributes={
                "sentry.op": "gen_ai.chat",
                "gen_ai.operation.name": "chat",
                "gen_ai.provider.name": "local",
                "gen_ai.request.model": MODEL,
                "gen_ai.agent.name": AGENT,
                "gen_ai.input.messages": messages,
            },
        ) as span:
            start = time.perf_counter()
            args = {"course_name" if simulate_error else "course_id": course}
            plan = f"fetch_deadlines({json.dumps(args)}), then request approval for {course}"
            latency = time.perf_counter() - start
            span.set_attribute("gen_ai.response.model", MODEL)
            span.set_attribute("gen_ai.output.messages", message("assistant", plan))
            span.set_attribute("gen_ai.usage.input_tokens", est_tokens(instruction))
            span.set_attribute("gen_ai.usage.output_tokens", est_tokens(plan))
            span.set_attribute("token_counts_are_estimates", True)
            events.append("local_plan")

        try:
            deadlines = call_tool("fetch_deadlines", tool_fetch_deadlines, args)
        except KeyError as error:
            if error.args != ("course_id",) or "course_name" not in args:
                raise
            events.append(
                "broken_tool_call: fetch_deadlines KeyError course_id missing"
            )
            deadlines = call_tool(
                "fetch_deadlines", tool_fetch_deadlines, {"course_id": course}
            )
            events.append("retry_with_corrected_args")

        events.append("deadlines_fetched")
        result = call_tool("submit", tool_submit, {"course_id": course})
        events.append(f"proof_gate: {result['status']}")
        output = {
            "plan": plan,
            "deadlines": deadlines,
            "submit": result,
            "gate": result,
            "events": events,
            "planner_latency_s": latency,
        }
        agent_span.set_attribute(
            "gen_ai.output.messages", message("assistant", json.dumps(output))
        )
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--clean", action="store_true", help="supply the correct argument immediately"
    )
    parser.add_argument("--course", choices=DEADLINES, default="COMP1011")
    args = parser.parse_args()
    if os.getenv("SENTRY_DSN"):
        sentry_sdk.init(
            dsn=os.environ["SENTRY_DSN"],
            traces_sample_rate=1.0,
            environment="challenge-demo",
            send_default_pii=False,
        )
    try:
        print(json.dumps(run(args.course, simulate_error=not args.clean), indent=2))
    finally:
        sentry_sdk.flush(timeout=5)
