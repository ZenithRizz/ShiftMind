"""Shift state graph shared by fans, volunteers, and the supervisor view.

This is the piece that makes ShiftMind an agent rather than a chatbot: every
fan request and volunteer update mutates the same live graph, and later
decisions (dispatch, escalation) are made against the accumulated state, not
just the latest message.

State is persisted to SQLite (see `app/db.py`) after every mutation, so a
server restart resumes the same shift instead of losing everything.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Literal

from app import db

TaskStatus = Literal["new", "queued", "assigned", "en_route", "resolved"]
VolunteerStatus = Literal["available", "busy"]


@dataclass
class Task:
    id: int
    category: str
    description: str
    zone: str
    language: str
    fan_id: str
    severity: int
    status: TaskStatus = "new"
    assigned_volunteer: str | None = None

    def touch(self, status: TaskStatus, volunteer_id: str | None = None) -> None:
        self.status = status
        if volunteer_id is not None:
            self.assigned_volunteer = volunteer_id


@dataclass
class Volunteer:
    id: str
    name: str
    language: str
    zone: str
    status: VolunteerStatus = "available"
    current_task: int | None = None
    seen_task_types: set[str] = field(default_factory=set)


@dataclass
class Escalation:
    id: int
    task_id: int
    brief: dict
    timestamp: float


@dataclass
class Event:
    timestamp: float
    kind: str
    detail: str


class ShiftState:
    """Single-shift, single-stadium state graph, persisted to SQLite so a
    restart resumes rather than resets. Multi-shift/multi-stadium persistence
    remains explicitly post-hackathon scope — see outputs/prd.md."""

    def __init__(self, persist: bool = True) -> None:
        self.persist = persist
        self._next_task_id = 1
        self._next_escalation_id = 1
        self.tasks: dict[int, Task] = {}
        self.volunteers: dict[str, Volunteer] = {}
        self.escalations: list[Escalation] = []
        self.event_log: list[Event] = []
        self.fan_inbox: dict[str, list[str]] = {}
        self.volunteer_inbox: dict[str, list[str]] = {}
        self.pending_clarification: dict[str, str] = {}

        loaded = db.load_state() if persist else None
        if loaded:
            self._load(loaded)
        else:
            self.seed()

    # -- persistence -------------------------------------------------------
    def _to_dict(self) -> dict:
        return {
            "next_task_id": self._next_task_id,
            "next_escalation_id": self._next_escalation_id,
            "tasks": [t.__dict__ | {} for t in self.tasks.values()],
            "volunteers": [
                v.__dict__ | {"seen_task_types": sorted(v.seen_task_types)}
                for v in self.volunteers.values()
            ],
            "escalations": [e.__dict__ for e in self.escalations],
            "event_log": [e.__dict__ for e in self.event_log],
            "fan_inbox": self.fan_inbox,
            "volunteer_inbox": self.volunteer_inbox,
        }

    def _load(self, data: dict) -> None:
        self._next_task_id = data.get("next_task_id", 1)
        self._next_escalation_id = data.get("next_escalation_id", 1)
        self.tasks = {t["id"]: Task(**t) for t in data.get("tasks", [])}
        self.volunteers = {
            v["id"]: Volunteer(**(v | {"seen_task_types": set(v.get("seen_task_types", []))}))
            for v in data.get("volunteers", [])
        }
        self.escalations = [Escalation(**e) for e in data.get("escalations", [])]
        self.event_log = [Event(**e) for e in data.get("event_log", [])]
        self.fan_inbox = data.get("fan_inbox", {})
        self.volunteer_inbox = data.get("volunteer_inbox", {})

    def _save(self) -> None:
        if self.persist:
            db.save_state(self._to_dict())

    def seed(self) -> None:
        self._next_task_id = 1
        self._next_escalation_id = 1
        self.volunteers.clear()
        self.tasks.clear()
        self.escalations.clear()
        self.event_log.clear()
        self.fan_inbox.clear()
        self.volunteer_inbox.clear()
        self.pending_clarification.clear()
        for v in (
            Volunteer(id="jordan", name="Jordan", language="en", zone="Gate C"),
            Volunteer(id="lucia", name="Lucia", language="es", zone="Gate A"),
            Volunteer(id="amara", name="Amara", language="fr", zone="Gate B"),
        ):
            self.volunteers[v.id] = v
        self.log("system", "Shift state seeded with 3 volunteers across Gates A/B/C.")

    def log(self, kind: str, detail: str) -> None:
        self.event_log.append(Event(timestamp=time.time(), kind=kind, detail=detail))
        self._save()

    # -- tasks -----------------------------------------------------------
    def create_task(self, category: str, description: str, zone: str, language: str,
                     fan_id: str, severity: int) -> Task:
        task = Task(
            id=self._next_task_id, category=category, description=description,
            zone=zone, language=language, fan_id=fan_id, severity=severity,
        )
        self._next_task_id += 1
        self.tasks[task.id] = task
        self.log("task_created", f"Task {task.id} ({category}, severity {severity}) in {zone} for fan {fan_id}.")
        return task

    def find_eligible_volunteer(self, zone: str) -> Volunteer | None:
        for v in self.volunteers.values():
            if v.status == "available" and v.zone == zone:
                return v
        # fall back to any available volunteer if none in-zone
        for v in self.volunteers.values():
            if v.status == "available":
                return v
        return None

    def assign_volunteer(self, task: Task, volunteer: Volunteer) -> None:
        task.touch("assigned", volunteer.id)
        volunteer.status = "busy"
        volunteer.current_task = task.id
        self.log("task_assigned", f"Task {task.id} assigned to {volunteer.name} ({volunteer.zone}).")

    def queue_task(self, task: Task) -> None:
        task.touch("queued")
        self.log("task_queued", f"Task {task.id} queued — no eligible volunteer in {task.zone}.")

    def resolve_task(self, task: Task) -> None:
        task.touch("resolved")
        if task.assigned_volunteer:
            vol = self.volunteers.get(task.assigned_volunteer)
            if vol:
                vol.status = "available"
                vol.current_task = None
        self.log("task_resolved", f"Task {task.id} resolved.")

    # -- escalations -------------------------------------------------------
    def escalate(self, task: Task, brief: dict) -> Escalation:
        esc = Escalation(id=self._next_escalation_id, task_id=task.id, brief=brief, timestamp=time.time())
        self._next_escalation_id += 1
        self.escalations.append(esc)
        self.log("escalation", f"Task {task.id} escalated to supervisor: {brief.get('summary', '')}")
        return esc

    # -- messaging ---------------------------------------------------------
    def notify_fan(self, fan_id: str, message: str) -> None:
        self.fan_inbox.setdefault(fan_id, []).append(message)
        self.log("fan_notified", f"Fan {fan_id}: {message}")

    def notify_volunteer(self, volunteer_id: str, message: str) -> None:
        self.volunteer_inbox.setdefault(volunteer_id, []).append(message)
        self.log("volunteer_notified", f"Volunteer {volunteer_id}: {message}")

    def queued_tasks_in_zone(self, zone: str) -> list[Task]:
        return [t for t in self.tasks.values() if t.status == "queued" and t.zone == zone]

    def supervisor_view(self) -> dict:
        return {
            "tasks": [t.__dict__ for t in sorted(self.tasks.values(), key=lambda t: t.id)],
            "volunteers": [v.__dict__ | {"seen_task_types": sorted(v.seen_task_types)} for v in self.volunteers.values()],
            "escalations": [e.__dict__ for e in self.escalations],
            "event_log": [{"timestamp": e.timestamp, "kind": e.kind, "detail": e.detail} for e in self.event_log],
        }
