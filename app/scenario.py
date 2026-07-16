"""Scripted demo scenario exercising every success metric from the PRD:

1. A non-English fan request is triaged, dispatched, and resolved with a
   translated follow-up (closed loop).
2. A volunteer's status update changes a later dispatch decision — a task
   that was queued because every volunteer was busy gets assigned the moment
   a volunteer reports being free again (proves statefulness).
3. At least 3 languages appear across fan requests and dispatch messages
   (Spanish, French, English).
4. At least one automatic severity-based escalation occurs.

It is intentionally scripted (fixed fan/volunteer inputs) rather than
free-form so a reviewer gets a reproducible, narratable transcript — see
README for how to run it from the UI or via `/api/demo/run_scenario`.
"""
from __future__ import annotations

from app.agent import process_fan_request, process_volunteer_update
from app.state import ShiftState


def run_scripted_demo(state: ShiftState) -> list[dict]:
    state.seed()
    transcript: list[dict] = []

    def record(step: str, actor: str, detail: str, result: dict) -> None:
        transcript.append({
            "step": step,
            "actor": actor,
            "detail": detail,
            "messages": result.get("messages", []),
        })

    r = process_fan_request(
        state, fan_id="maria", zone="Gate C", language="es",
        text="Necesito una silla de ruedas y ayuda para llegar a mi asiento cerca de la puerta C.",
    )
    record("1", "Maria (fan, Spanish, Gate C)", "Requests a wheelchair escort.", r)

    r = process_fan_request(
        state, fan_id="diego", zone="Gate B", language="fr",
        text="La foule est dangereuse près de la porte B, il faut faire quelque chose vite.",
    )
    record("2", "Diego (fan, French, Gate B)", "Reports a dangerous crowd crush — expect auto-escalation.", r)

    r = process_fan_request(
        state, fan_id="tom", zone="Gate A", language="en",
        text="I lost my wallet near gate A, can someone help me look for it?",
    )
    record("3", "Tom (fan, English, Gate A)", "Reports a lost item — dispatched to Lucia (Spanish-speaking volunteer).", r)

    r = process_fan_request(
        state, fan_id="sofia", zone="Gate C", language="es",
        text="Alguien se desmayó cerca de la puerta C, necesita atención médica urgente.",
    )
    record("4", "Sofia (fan, Spanish, Gate C)", "Medical emergency — every volunteer is now busy, so this should queue.", r)

    r = process_volunteer_update(state, volunteer_id="jordan", text="Done, task resolved.")
    record("5", "Jordan (volunteer)", "Reports finishing Maria's task — should free him up and trigger Sofia's queued medical task.", r)

    transcript.append({
        "step": "final",
        "actor": "system",
        "detail": "Full shift state after the scenario.",
        "messages": [],
        "supervisor_view": state.supervisor_view(),
    })
    return transcript
