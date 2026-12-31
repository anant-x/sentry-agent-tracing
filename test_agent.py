import json

import pytest
import sentry_sdk

import agent
from agent import run, tool_submit
from planner import MODEL, Completion


@pytest.fixture(autouse=True)
def controlled_generation(monkeypatch):
    def completion(instruction, courses):
        course = "DSAI1103" if "DSAI1103" in instruction else "COMP1011"
        return Completion(
            json.dumps({"tool": "fetch_deadlines", "course_id": course}), 53, 12
        )

    monkeypatch.setattr(agent, "generate", completion)


def test_run_shows_failure_and_fix():
    r = run()
    assert r["deadlines"] and r["gate"]["status"] == "awaiting_human_approval"
    assert any("broken_tool_call" in e for e in r["events"])


def test_submit_never_auto_executes():
    assert tool_submit("X")["status"] == "awaiting_human_approval"


def test_clean_run_uses_course_and_skips_retry():
    r = run("DSAI1103", simulate_error=False)
    assert r["events"] == [
        "model_plan",
        "deadlines_fetched",
        "proof_gate: awaiting_human_approval",
    ]
    assert r["deadlines"] == [{"course": "DSAI1103", "due": "2027-01-14"}]
    assert r["gate"]["course_id"] == "DSAI1103"


def test_unexpected_tool_error_does_not_retry_or_submit(monkeypatch):
    calls = []

    def broken(**kwargs):
        calls.append(kwargs)
        raise KeyError("database")

    monkeypatch.setattr(agent, "tool_fetch_deadlines", broken)
    monkeypatch.setattr(
        agent, "tool_submit", lambda **kwargs: pytest.fail("attempted submit")
    )
    with pytest.raises(KeyError, match="database"):
        run()
    assert len(calls) == 1


def test_no_failure_event_when_first_request_succeeds(monkeypatch):
    monkeypatch.setattr(
        agent, "tool_fetch_deadlines", lambda **kwargs: [{"course": "COMP1011"}]
    )
    assert run()["events"] == [
        "model_plan",
        "injected_fault: course_id renamed to course_name",
        "deadlines_fetched",
        "proof_gate: awaiting_human_approval",
    ]


@pytest.mark.parametrize("simulate_error", [True, False])
def test_real_sdk_spans_offline(simulate_error):
    envelopes = []

    class Capture(sentry_sdk.transport.Transport):
        def capture_envelope(self, envelope):
            envelopes.append(envelope)

    agent.configure_tracing("https://example@example.invalid/1", transport=Capture())
    try:
        output = run("private text DSAI1103", simulate_error=simulate_error)
        sentry_sdk.flush()
        items = [item for envelope in envelopes for item in envelope.items]
        payloads = [item.payload.json for item in items]
        assert "private text" not in json.dumps(payloads)
        spans = [
            span
            for item in items
            if item.type == "span"
            for span in item.payload.json["items"]
        ]
        (root,) = [s for s in spans if s["is_segment"]]
        assert root["trace_id"] == output["trace_id"]
        assert root["attributes"]["sentry.environment"]["value"] == "qwen-demo"
        assert root["name"].startswith("invoke_agent ")
        children = sorted(
            (s for s in spans if not s["is_segment"]),
            key=lambda s: s["start_timestamp"],
        )
        assert all(s["parent_span_id"] == root["span_id"] for s in children)
        chat, *tools = children
        assert chat["attributes"]["gen_ai.response.model"]["value"] == MODEL
        assert chat["attributes"]["gen_ai.usage.input_tokens"]["value"] == 53
        assert chat["attributes"]["gen_ai.usage.output_tokens"]["value"] == 12
        assert root["attributes"]["demo.simulate_error"]["value"] is simulate_error
        assert [s["status"] for s in tools] == (
            ["error", "ok", "ok"] if simulate_error else ["ok", "ok"]
        )
        assert tools[-1]["name"] == "execute_tool submit"

        def tool_data(span, field):
            return json.loads(span["attributes"]["gen_ai.tool.call." + field]["value"])

        if simulate_error:
            assert tool_data(tools[0], "arguments") == {"course_name": "DSAI1103"}
            assert tools[0]["attributes"]["error.type"]["value"] == "KeyError"
        assert tool_data(tools[-2], "arguments") == {"course_id": "DSAI1103"}
        assert tool_data(tools[-1], "result")["status"] == "awaiting_human_approval"
    finally:
        sentry_sdk.init(dsn="", default_integrations=False)


@pytest.mark.parametrize(
    "text",
    [
        "not JSON",
        '{"tool":"submit","course_id":"COMP1011"}',
        '{"tool":"fetch_deadlines","course_id":"DSAI1103"}',
        '{"tool":"fetch_deadlines","course_id":"COMP1011","extra":true}',
    ],
)
def test_untrusted_model_plan_stops_before_tools(monkeypatch, text):
    monkeypatch.setattr(agent, "generate", lambda *_: Completion(text, 1, 2))
    monkeypatch.setattr(
        agent, "call_tool", lambda *_: pytest.fail("unexpected tool call")
    )
    with pytest.raises(ValueError):
        run()


def test_inference_failure_does_not_fall_back_to_a_script(monkeypatch):
    def fail(*_):
        raise RuntimeError("model unavailable")

    monkeypatch.setattr(agent, "generate", fail)
    with pytest.raises(RuntimeError, match="model unavailable"):
        run()
