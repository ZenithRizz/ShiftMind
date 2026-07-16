"""Smoke test for the scripted demo: proves the closed loop, the
severity-based escalation, and the statefulness claim (a queued task gets
assigned once a volunteer frees up) all hold in the offline backend, without
needing an ANTHROPIC_API_KEY to run in CI."""
from app.scenario import run_scripted_demo
from app.state import ShiftState


def test_scripted_demo_closes_the_loop_and_escalates():
    state = ShiftState(persist=False)  # keep the test isolated from the app's real shiftmind.db
    transcript = run_scripted_demo(state)

    steps = {t["step"]: t for t in transcript}
    assert steps["1"]["messages"], "Maria should get a fan-facing acknowledgment"
    assert steps["4"]["messages"], "Sofia should get a queued acknowledgment"

    final_view = steps["final"]["supervisor_view"]
    tasks_by_id = {t["id"]: t for t in final_view["tasks"]}

    maria_task = next(t for t in tasks_by_id.values() if t["fan_id"] == "maria")
    assert maria_task["status"] == "resolved"

    sofia_task = next(t for t in tasks_by_id.values() if t["fan_id"] == "sofia")
    assert sofia_task["status"] == "assigned", (
        "Sofia's task should move from queued to assigned once Jordan frees up — "
        "this is the statefulness the whole design hinges on."
    )
    assert sofia_task["assigned_volunteer"] == "jordan"

    assert len(final_view["escalations"]) >= 1, "Diego's high-severity report should auto-escalate"

    languages_used = {t["language"] for t in tasks_by_id.values()}
    assert {"es", "fr", "en"}.issubset(languages_used)
