from agent import run, tool_submit
def test_run_shows_failure_and_fix():
    r = run(); assert r["deadlines"] and r["gate"]["status"] == "awaiting_human_approval"
    assert any("broken_tool_call" in e for e in r["events"])
def test_submit_never_auto_executes():
    assert tool_submit("X")["status"] == "awaiting_human_approval"
