"""Trace Qwen inference, an optional tool argument fault and an approval gate."""

import argparse
import json
import os
import time

import sentry_sdk
from sentry_sdk import start_span

from planner import MODEL, SYSTEM, generate, load_model

AGENT = "proof-gated-student-admin"
DEADLINES = {"COMP1011": "2027-01-12", "DSAI1103": "2027-01-14"}


def validate_plan(text, course):
    """No model output can dispatch an arbitrary tool or change courses."""
    plan = json.loads(text)
    if plan != {"tool": "fetch_deadlines", "course_id": course}:
        raise ValueError("Model plan does not match the permitted course lookup")
    return {"course_id": plan["course_id"]}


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
                "gen_ai.system_instructions": SYSTEM,
                "gen_ai.request.model": MODEL,
                "gen_ai.agent.name": AGENT,
                "gen_ai.input.messages": messages,
            },
        ) as span:
            start = time.perf_counter()
            response = generate(instruction, tuple(DEADLINES))
            latency = time.perf_counter() - start
            span.set_attribute("gen_ai.response.model", MODEL)
            span.set_attribute(
                "gen_ai.output.messages", message("assistant", response.text)
            )
            span.set_attribute("gen_ai.usage.input_tokens", response.input_tokens)
            span.set_attribute("gen_ai.usage.output_tokens", response.output_tokens)
            submitted_args = validate_plan(response.text, course)
            events.append("model_plan")

        # Demonstrate a legacy adapter bug after validating the real model output.
        args = submitted_args
        if simulate_error:
            events.append("injected_fault: course_id renamed to course_name")
            args = {"course_name": submitted_args["course_id"]}
        try:
            deadlines = call_tool("fetch_deadlines", tool_fetch_deadlines, args)
        except KeyError as error:
            if error.args != ("course_id",) or "course_name" not in args:
                raise
            events.append(
                "broken_tool_call: fetch_deadlines KeyError course_id missing"
            )
            deadlines = call_tool(
                "fetch_deadlines", tool_fetch_deadlines, submitted_args
            )
            events.append("retry_with_corrected_args")

        events.append("deadlines_fetched")
        result = call_tool("submit", tool_submit, {"course_id": course})
        events.append(f"proof_gate: {result['status']}")
        output = {
            "plan": response.text,
            "model": MODEL,
            "input_tokens": response.input_tokens,
            "output_tokens": response.output_tokens,
            "deadlines": deadlines,
            "submit": result,
            "gate": result,
            "events": events,
            "planner_latency_s": latency,
        }
        agent_span.set_attribute(
            "gen_ai.output.messages", message("assistant", json.dumps(output))
        )
        if sentry_sdk.is_initialized():
            output["trace_id"] = agent_span.trace_id
    return output


def configure_tracing(dsn, *, transport=None):
    sentry_sdk.init(
        dsn=dsn,
        transport=transport,
        traces_sample_rate=1.0,
        environment="qwen-demo",
        default_integrations=False,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--clean", action="store_true", help="supply the correct argument immediately"
    )
    parser.add_argument("--course", choices=DEADLINES, default="COMP1011")
    args = parser.parse_args()
    # Exclude weight download and initialization from inference latency.
    load_model()
    if os.getenv("SENTRY_DSN"):
        configure_tracing(os.environ["SENTRY_DSN"])
    try:
        print(json.dumps(run(args.course, simulate_error=not args.clean), indent=2))
    finally:
        sentry_sdk.flush(timeout=5)
