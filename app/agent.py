"""Thin orchestration layer: turns an incoming fan/volunteer event into the
envelope the active backend (real AI or offline) understands, runs the turn,
and reads the resulting fan-/volunteer-facing messages back out of state.

Splitting it this way keeps `app/llm.py` focused on "how do we get GenAI (or
its offline stand-in) to act" and keeps this file focused on "what does the
rest of the app need back from that turn."

If the real backend is configured but a single call fails (rate limit,
network blip, provider outage), we fall back to the offline logic for just
that one request rather than 500ing — a live demo/production app shouldn't
go down because an upstream API hiccuped. `used_ai` reflects what actually
produced the response, so the UI never claims AI ran when it didn't.
"""
from __future__ import annotations

import logging

from app.llm import OfflineBackend, get_backend
from app.state import ShiftState

logger = logging.getLogger(__name__)
_offline_fallback = OfflineBackend()


def _new_messages(inbox: dict[str, list[str]], key: str, before: int) -> list[str]:
    return inbox.get(key, [])[before:]


def process_fan_request(state: ShiftState, fan_id: str, text: str, zone: str, language: str) -> dict:
    before = len(state.fan_inbox.get(fan_id, []))
    envelope = f"kind=fan_request|fan_id={fan_id}|text={text}|zone={zone}|language={language}"
    backend = get_backend()
    used_ai = backend.__class__.__name__ == "OpenRouterBackend"

    if used_ai:
        prose = (
            f"A fan (id={fan_id}, language={language}) submitted this request from {zone}: "
            f"\"{text}\". Handle it end to end."
        )
        try:
            backend.run_turn(state, prose)
        except Exception:
            logger.exception("OpenRouterBackend.run_turn failed for fan request; falling back to offline mode")
            used_ai = False
            _offline_fallback.run_turn(state, envelope)
    else:
        backend.run_turn(state, envelope)

    return {
        "fan_id": fan_id,
        "messages": _new_messages(state.fan_inbox, fan_id, before),
        "used_ai": used_ai,
    }


def process_volunteer_update(state: ShiftState, volunteer_id: str, text: str) -> dict:
    before = len(state.volunteer_inbox.get(volunteer_id, []))
    vol = state.volunteers.get(volunteer_id)
    envelope = f"kind=volunteer_update|volunteer_id={volunteer_id}|text={text}"
    backend = get_backend()
    used_ai = backend.__class__.__name__ == "OpenRouterBackend" and vol is not None

    if used_ai:
        current_task_note = (
            f"currently assigned task_id={vol.current_task}" if vol.current_task is not None
            else "no task currently assigned"
        )
        prose = (
            f"Volunteer {vol.name} (id={volunteer_id}, language={vol.language}, zone={vol.zone}, "
            f"{current_task_note}) reported: \"{text}\". Handle it end to end. If they're reporting "
            f"a task as done, use their current task_id above directly — do not ask them for it."
        )
        try:
            backend.run_turn(state, prose)
        except Exception:
            logger.exception("OpenRouterBackend.run_turn failed for volunteer update; falling back to offline mode")
            used_ai = False
            _offline_fallback.run_turn(state, envelope)
    else:
        backend.run_turn(state, envelope)

    return {
        "volunteer_id": volunteer_id,
        "messages": _new_messages(state.volunteer_inbox, volunteer_id, before),
        "used_ai": used_ai,
    }
