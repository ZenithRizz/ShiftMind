"""Thin orchestration layer: turns an incoming fan/volunteer event into the
envelope the active backend (Claude or offline) understands, runs the turn,
and reads the resulting fan-/volunteer-facing messages back out of state.

Splitting it this way keeps `app/llm.py` focused on "how do we get GenAI (or
its offline stand-in) to act" and keeps this file focused on "what does the
rest of the app need back from that turn."
"""
from __future__ import annotations

from app.llm import get_backend
from app.state import ShiftState


def _new_messages(inbox: dict[str, list[str]], key: str, before: int) -> list[str]:
    return inbox.get(key, [])[before:]


def process_fan_request(state: ShiftState, fan_id: str, text: str, zone: str, language: str) -> dict:
    before = len(state.fan_inbox.get(fan_id, []))
    envelope = (
        f"kind=fan_request|fan_id={fan_id}|text={text}|zone={zone}|language={language}"
    )
    backend = get_backend()
    if backend.__class__.__name__ == "ClaudeBackend":
        prose = (
            f"A fan (id={fan_id}, language={language}) submitted this request from {zone}: "
            f"\"{text}\". Handle it end to end."
        )
        backend.run_turn(state, prose)
    else:
        backend.run_turn(state, envelope)
    return {
        "fan_id": fan_id,
        "messages": _new_messages(state.fan_inbox, fan_id, before),
        "used_ai": backend.__class__.__name__ == "ClaudeBackend",
    }


def process_volunteer_update(state: ShiftState, volunteer_id: str, text: str) -> dict:
    before = len(state.volunteer_inbox.get(volunteer_id, []))
    vol = state.volunteers.get(volunteer_id)
    envelope = f"kind=volunteer_update|volunteer_id={volunteer_id}|text={text}"
    backend = get_backend()
    if backend.__class__.__name__ == "ClaudeBackend" and vol is not None:
        prose = (
            f"Volunteer {vol.name} (id={volunteer_id}, language={vol.language}, zone={vol.zone}) "
            f"reported: \"{text}\". Handle it end to end."
        )
        backend.run_turn(state, prose)
    else:
        backend.run_turn(state, envelope)
    return {
        "volunteer_id": volunteer_id,
        "messages": _new_messages(state.volunteer_inbox, volunteer_id, before),
        "used_ai": backend.__class__.__name__ == "ClaudeBackend",
    }
