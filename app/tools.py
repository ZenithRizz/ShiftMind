"""Tool definitions for the ShiftMind orchestrator's Claude tool-use loop.

Each tool is a thin, side-effecting wrapper around `ShiftState`. Claude decides
*which* tools to call and in *what order* for a given incoming event (a fan
request or a volunteer update) — that decision-making is the agentic part;
these functions are just the hands it acts through.
"""
from __future__ import annotations

from typing import Any

from app.state import ShiftState

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "name": "create_task",
        "description": "Create a new task in the shift state for a triaged fan request or a volunteer-reported incident.",
        "input_schema": {
            "type": "object",
            "properties": {
                "category": {"type": "string", "description": "e.g. accessibility, lost_item, lost_person, medical, translation, safety, general"},
                "description": {"type": "string"},
                "zone": {"type": "string", "description": "Stadium zone/gate, e.g. 'Gate C'"},
                "language": {"type": "string", "description": "ISO code of the requester's language, e.g. 'es'"},
                "fan_id": {"type": "string", "description": "The fan this task is for, if any. Empty string if volunteer-reported with no linked fan."},
                "severity": {"type": "integer", "description": "1-10 severity score"},
            },
            "required": ["category", "description", "zone", "language", "fan_id", "severity"],
        },
    },
    {
        "name": "assign_or_queue",
        "description": "Attempt to assign the task to an eligible available volunteer in its zone (falls back to any available volunteer, else queues it). Returns whether the assigned volunteer needs a first-time training card for this task category.",
        "input_schema": {
            "type": "object",
            "properties": {"task_id": {"type": "integer"}},
            "required": ["task_id"],
        },
    },
    {
        "name": "escalate",
        "description": "Escalate a high-severity task to the human supervisor with a structured brief. Does not replace dispatch — call in addition to assign_or_queue, not instead of it.",
        "input_schema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "integer"},
                "summary": {"type": "string"},
                "recommended_action": {"type": "string"},
            },
            "required": ["task_id", "summary", "recommended_action"],
        },
    },
    {
        "name": "send_fan_message",
        "description": "Send a translated, fan-facing status message. Must be written in the fan's own language.",
        "input_schema": {
            "type": "object",
            "properties": {"fan_id": {"type": "string"}, "message": {"type": "string"}},
            "required": ["fan_id", "message"],
        },
    },
    {
        "name": "send_volunteer_message",
        "description": "Send a translated dispatch/instruction message to a volunteer, written in the volunteer's own language. If assign_or_queue reported needs_training=true, include a short 3-5 step how-to card in this same message.",
        "input_schema": {
            "type": "object",
            "properties": {"volunteer_id": {"type": "string"}, "message": {"type": "string"}},
            "required": ["volunteer_id", "message"],
        },
    },
    {
        "name": "update_volunteer_status",
        "description": "Update a volunteer's availability (e.g. after they report 'free' or 'busy'). Returns any tasks queued in their zone that may now be assignable.",
        "input_schema": {
            "type": "object",
            "properties": {
                "volunteer_id": {"type": "string"},
                "status": {"type": "string", "enum": ["available", "busy"]},
            },
            "required": ["volunteer_id", "status"],
        },
    },
    {
        "name": "resolve_task",
        "description": "Mark a task resolved (e.g. after a volunteer reports completion). Frees the volunteer and returns the originating fan_id/zone/fan_language so you can notify the fan in their own language and retry any queued tasks in that zone.",
        "input_schema": {
            "type": "object",
            "properties": {"task_id": {"type": "integer"}},
            "required": ["task_id"],
        },
    },
    {
        "name": "get_queued_tasks",
        "description": "List tasks currently queued (unassigned) in a zone, useful after a volunteer becomes available to see what can now be dispatched.",
        "input_schema": {
            "type": "object",
            "properties": {"zone": {"type": "string"}},
            "required": ["zone"],
        },
    },
]


class ToolExecutor:
    def __init__(self, state: ShiftState) -> None:
        self.state = state

    def run(self, name: str, tool_input: dict[str, Any]) -> dict[str, Any]:
        handler = getattr(self, f"tool_{name}", None)
        if handler is None:
            return {"error": f"unknown tool '{name}'"}
        return handler(**tool_input)

    def tool_create_task(self, category: str, description: str, zone: str, language: str,
                          fan_id: str, severity: int) -> dict[str, Any]:
        task = self.state.create_task(category, description, zone, language, fan_id, severity)
        return {"task_id": task.id, "status": task.status}

    def tool_assign_or_queue(self, task_id: int) -> dict[str, Any]:
        task = self.state.tasks.get(task_id)
        if task is None:
            return {"error": f"no such task {task_id}"}
        volunteer = self.state.find_eligible_volunteer(task.zone)
        if volunteer is None:
            self.state.queue_task(task)
            return {"status": "queued"}
        needs_training = task.category not in volunteer.seen_task_types
        volunteer.seen_task_types.add(task.category)
        self.state.assign_volunteer(task, volunteer)
        return {
            "status": "assigned",
            "volunteer_id": volunteer.id,
            "volunteer_name": volunteer.name,
            "volunteer_language": volunteer.language,
            "needs_training": needs_training,
        }

    def tool_escalate(self, task_id: int, summary: str, recommended_action: str) -> dict[str, Any]:
        task = self.state.tasks.get(task_id)
        if task is None:
            return {"error": f"no such task {task_id}"}
        esc = self.state.escalate(task, {"summary": summary, "recommended_action": recommended_action})
        return {"escalation_id": esc.id}

    def tool_send_fan_message(self, fan_id: str, message: str) -> dict[str, Any]:
        self.state.notify_fan(fan_id, message)
        return {"ok": True}

    def tool_send_volunteer_message(self, volunteer_id: str, message: str) -> dict[str, Any]:
        self.state.notify_volunteer(volunteer_id, message)
        return {"ok": True}

    def tool_update_volunteer_status(self, volunteer_id: str, status: str) -> dict[str, Any]:
        vol = self.state.volunteers.get(volunteer_id)
        if vol is None:
            return {"error": f"no such volunteer {volunteer_id}"}
        vol.status = status  # type: ignore[assignment]
        self.state.log("volunteer_status", f"{vol.name} is now {status}.")
        queued = self.state.queued_tasks_in_zone(vol.zone) if status == "available" else []
        return {"ok": True, "unblocked_zone_tasks": [t.id for t in queued]}

    def tool_resolve_task(self, task_id: int) -> dict[str, Any]:
        task = self.state.tasks.get(task_id)
        if task is None:
            return {"error": f"no such task {task_id}"}
        zone, fan_id, language = task.zone, task.fan_id, task.language
        self.state.resolve_task(task)
        return {"ok": True, "fan_id": fan_id, "zone": zone, "fan_language": language}

    def tool_get_queued_tasks(self, zone: str) -> dict[str, Any]:
        tasks = self.state.queued_tasks_in_zone(zone)
        return {"tasks": [{"task_id": t.id, "category": t.category, "description": t.description} for t in tasks]}
