"""Small seeded stadium layout used by the wayfinding feature.

This is intentionally a lightweight, hand-authored layout (not real GPS/CAD
data) — enough structure for the AI to reason over and generate concrete,
landmark-based directions, without pulling in mapping data or a real
geodata dependency that would work against the repo-size and no-build-step
constraints.
"""
from __future__ import annotations

import re

ZONES: dict[str, dict[str, str]] = {
    "Gate A": {"landmark": "the large golden eagle statue", "level": "Main Concourse, West"},
    "Gate B": {"landmark": "the giant video scoreboard arch", "level": "Main Concourse, North"},
    "Gate C": {"landmark": "the fan-zone plaza with the World Cup trophy replica", "level": "Main Concourse, East"},
}

# section number ranges -> nearest gate
SECTION_RANGES: list[tuple[range, str]] = [
    (range(100, 120), "Gate A"),
    (range(120, 140), "Gate B"),
    (range(140, 160), "Gate C"),
]

# walking minutes between zones (symmetric); same-zone entries are the "you're basically there" case
WALK_MINUTES: dict[tuple[str, str], int] = {
    ("Gate A", "Gate A"): 1, ("Gate B", "Gate B"): 1, ("Gate C", "Gate C"): 1,
    ("Gate A", "Gate B"): 6, ("Gate B", "Gate A"): 6,
    ("Gate A", "Gate C"): 8, ("Gate C", "Gate A"): 8,
    ("Gate B", "Gate C"): 5, ("Gate C", "Gate B"): 5,
}

FOOD_STALLS: list[dict[str, object]] = [
    {"name": "Global Bites Food Court", "type": "food court, multiple cuisines", "zone": "Gate C"},
    {"name": "Taco & Churro Stand", "type": "Mexican street food", "zone": "Gate A"},
    {"name": "Pretzel & Beer Cart", "type": "snacks & drinks", "zone": "Gate B"},
    {"name": "Vegan Corner", "type": "plant-based", "zone": "Gate A"},
    {"name": "Halal Grill House", "type": "halal grill", "zone": "Gate C"},
    {"name": "Sushi Express", "type": "Japanese", "zone": "Gate B"},
]


def zone_for_section(section: int) -> str:
    for r, zone in SECTION_RANGES:
        if section in r:
            return zone
    return "Gate B"  # fallback for out-of-range sections


def parse_seat_text(text: str) -> dict[str, str | int | None]:
    """Best-effort extraction of a section number (and row/seat if present)
    from free text like 'Section 134, Row 12, Seat 5' or just '134'."""
    section_match = re.search(r"(?:section\s*)?(\d{3})\b", text, re.IGNORECASE)
    row_match = re.search(r"row\s*(\d+)", text, re.IGNORECASE)
    seat_match = re.search(r"seat\s*(\d+)", text, re.IGNORECASE)
    section = int(section_match.group(1)) if section_match else None
    return {
        "section": section,
        "row": row_match.group(1) if row_match else None,
        "seat": seat_match.group(1) if seat_match else None,
        "zone": zone_for_section(section) if section is not None else None,
    }


def walk_minutes(from_zone: str, to_zone: str) -> int:
    return WALK_MINUTES.get((from_zone, to_zone), 6)


def food_stalls_near(zone: str) -> list[dict[str, object]]:
    def sort_key(stall: dict[str, object]) -> int:
        return walk_minutes(zone, str(stall["zone"]))
    return sorted(FOOD_STALLS, key=sort_key)
