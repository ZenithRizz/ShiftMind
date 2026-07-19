"""Wayfinding features: seat finder (fans), food/amenity finder (fans), and
task-location finder (volunteers). Each is a self-contained, read-only Q&A —
no shift-state mutation — so it's implemented as a single-turn generation
rather than going through the stateful orchestrator tool loop in app/llm.py.

When the real backend is active, the directions are genuinely LLM-generated
from structured venue facts (app/venue.py). In offline mode — or if the real
call fails (rate limit, network blip) — a deterministic template fills in the
same facts. Callers get back `used_ai=False` in either case so the UI is
honest about which one actually produced the response.
"""
from __future__ import annotations

import logging

from app import venue
from app.llm import OpenRouterBackend, get_backend

logger = logging.getLogger(__name__)

_LANGUAGE_NAMES = {"en": "English", "es": "Español", "fr": "Français", "pt": "Português", "ar": "العربية"}

_SEAT_TEMPLATES = {
    "en": "Head from {from_zone} toward {zone} — look for {landmark}, about a {minutes}-minute walk. {section_note}",
    "es": "Dirígete desde {from_zone} hacia {zone} — busca {landmark}, a unos {minutes} minutos caminando. {section_note}",
    "fr": "Depuis {from_zone}, allez vers {zone} — repérez {landmark}, à environ {minutes} minutes à pied. {section_note}",
}
_SEAT_SECTION_NOTE = {
    "en": "Your seat (Section {section}) is right past there.",
    "es": "Tu asiento (Sección {section}) está justo después.",
    "fr": "Votre place (Section {section}) est juste après.",
}

_FOOD_TEMPLATES = {
    "en": "Closest options from {zone}: {options}.",
    "es": "Las opciones más cercanas desde {zone}: {options}.",
    "fr": "Options les plus proches depuis {zone} : {options}.",
}

_TASK_TEMPLATES = {
    "en": "Your task is at {zone} ({landmark}), about a {minutes}-minute walk from where you are.",
    "es": "Tu tarea está en {zone} ({landmark}), a unos {minutes} minutos caminando desde donde estás.",
    "fr": "Votre tâche se trouve à {zone} ({landmark}), à environ {minutes} minutes à pied d'où vous êtes.",
}


def _template(table: dict[str, str], language: str) -> str:
    return table.get(language, table["en"])


def _try_generate(system: str, user: str) -> str | None:
    """Returns the AI-generated text, or None if the real backend isn't
    active or the call failed — callers fall back to templates either way."""
    backend = get_backend()
    if not isinstance(backend, OpenRouterBackend):
        return None
    try:
        return backend.generate_text(system, user)
    except Exception:
        logger.exception("OpenRouterBackend.generate_text failed for wayfinding; falling back to template")
        return None


def seat_directions(language: str, seat_text: str, from_zone: str) -> tuple[str, bool]:
    parsed = venue.parse_seat_text(seat_text)
    target_zone = parsed["zone"] or from_zone
    minutes = venue.walk_minutes(from_zone, target_zone)
    landmark = venue.ZONES[target_zone]["landmark"]

    system = (
        "You are a stadium wayfinding assistant. Given structured facts about a fan's seat "
        "and current position, write short, friendly, concrete walking directions in "
        f"{_LANGUAGE_NAMES.get(language, language)}. Mention the landmark and the estimated "
        "walk time. Two sentences max, no preamble."
    )
    user = (
        f"Fan is currently at {from_zone}. Their seat text was: '{seat_text}'. "
        f"Parsed section: {parsed['section']}, row: {parsed['row']}, seat: {parsed['seat']}. "
        f"Nearest gate to their seat: {target_zone} (landmark: {landmark}). "
        f"Estimated walk time: {minutes} minutes."
    )
    generated = _try_generate(system, user)
    if generated:
        return generated, True

    section_note = ""
    if parsed["section"] is not None:
        section_note = _template(_SEAT_SECTION_NOTE, language).format(section=parsed["section"])
    text = _template(_SEAT_TEMPLATES, language).format(
        from_zone=from_zone, zone=target_zone, landmark=landmark, minutes=minutes, section_note=section_note,
    )
    return text, False


def food_suggestions(language: str, from_zone: str) -> tuple[str, bool]:
    stalls = venue.food_stalls_near(from_zone)[:3]

    system = (
        "You are a stadium wayfinding assistant. Given a fan's current zone and a list of "
        "nearby food stalls with cuisine type and zone, recommend the closest 2-3 in "
        f"{_LANGUAGE_NAMES.get(language, language)}, briefly noting cuisine and walk time. "
        "Two to three sentences max, no preamble."
    )
    user = (
        f"Fan is at {from_zone}. Nearby stalls (closest first): " +
        "; ".join(
            f"{s['name']} ({s['type']}, {s['zone']}, {venue.walk_minutes(from_zone, str(s['zone']))} min walk)"
            for s in stalls
        )
    )
    generated = _try_generate(system, user)
    if generated:
        return generated, True

    options = ", ".join(
        f"{s['name']} ({s['type']}, {venue.walk_minutes(from_zone, str(s['zone']))} min)" for s in stalls
    )
    text = _template(_FOOD_TEMPLATES, language).format(zone=from_zone, options=options)
    return text, False


def task_directions(language: str, volunteer_zone: str, task_zone: str) -> tuple[str, bool]:
    minutes = venue.walk_minutes(volunteer_zone, task_zone)
    landmark = venue.ZONES[task_zone]["landmark"]

    system = (
        "You are a stadium wayfinding assistant helping a volunteer reach their assigned "
        f"task. Write one short, clear sentence in {_LANGUAGE_NAMES.get(language, language)} "
        "with the destination landmark and walk time. No preamble."
    )
    user = (
        f"Volunteer is at {volunteer_zone}. Task is at {task_zone} (landmark: {landmark}). "
        f"Estimated walk time: {minutes} minutes."
    )
    generated = _try_generate(system, user)
    if generated:
        return generated, True

    text = _template(_TASK_TEMPLATES, language).format(zone=task_zone, landmark=landmark, minutes=minutes)
    return text, False
