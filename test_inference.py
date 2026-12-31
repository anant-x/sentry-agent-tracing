"""End-to-end CPU smoke tests. Download the pinned model once for both paths."""

import json

import pytest

import agent


@pytest.mark.parametrize("course,inject", [("COMP1011", True), ("DSAI1103", False)])
def test_real_model(course, inject):
    result = agent.run(course, simulate_error=inject)
    assert json.loads(result["plan"]) == {
        "tool": "fetch_deadlines",
        "course_id": course,
    }
    assert result["input_tokens"] > 0 and result["output_tokens"] > 0
    assert result["gate"] == {"status": "awaiting_human_approval", "course_id": course}
    assert ("retry_with_corrected_args" in result["events"]) == inject
