"""ShiftMind API — FastAPI app tying the frontend to the orchestrator.

Run with: uvicorn app.main:app --reload
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.agent import process_fan_request, process_volunteer_update
from app.llm import get_backend
from app.scenario import run_scripted_demo
from app.state import ShiftState
from app import wayfinding

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

app = FastAPI(title="ShiftMind")
state = ShiftState()


class FanRequestIn(BaseModel):
    fan_id: str
    text: str
    zone: str
    language: str


class VolunteerUpdateIn(BaseModel):
    volunteer_id: str
    text: str


class SeatFinderIn(BaseModel):
    fan_id: str
    language: str
    from_zone: str
    seat_text: str


class FoodFinderIn(BaseModel):
    fan_id: str
    language: str
    from_zone: str


class TaskLocationIn(BaseModel):
    volunteer_id: str


@app.get("/api/health")
def health() -> dict:
    backend = get_backend()
    return {
        "ok": True,
        "backend": backend.__class__.__name__,
        "model": getattr(backend, "model", None),
    }


@app.get("/api/volunteers")
def list_volunteers() -> dict:
    return {"volunteers": [
        {"id": v.id, "name": v.name, "language": v.language, "zone": v.zone}
        for v in state.volunteers.values()
    ]}


@app.post("/api/fan/request")
def fan_request(payload: FanRequestIn) -> dict:
    if not payload.text.strip():
        raise HTTPException(status_code=400, detail="text must not be empty")
    return process_fan_request(state, payload.fan_id, payload.text, payload.zone, payload.language)


@app.get("/api/fan/{fan_id}/inbox")
def fan_inbox(fan_id: str) -> dict:
    return {"fan_id": fan_id, "messages": state.fan_inbox.get(fan_id, [])}


@app.post("/api/volunteer/update")
def volunteer_update(payload: VolunteerUpdateIn) -> dict:
    if payload.volunteer_id not in state.volunteers:
        raise HTTPException(status_code=404, detail="unknown volunteer_id")
    if not payload.text.strip():
        raise HTTPException(status_code=400, detail="text must not be empty")
    return process_volunteer_update(state, payload.volunteer_id, payload.text)


@app.get("/api/volunteer/{volunteer_id}/inbox")
def volunteer_inbox(volunteer_id: str) -> dict:
    return {"volunteer_id": volunteer_id, "messages": state.volunteer_inbox.get(volunteer_id, [])}


@app.post("/api/fan/find_seat")
def find_seat(payload: SeatFinderIn) -> dict:
    if not payload.seat_text.strip():
        raise HTTPException(status_code=400, detail="seat_text must not be empty")
    directions, used_ai = wayfinding.seat_directions(payload.language, payload.seat_text, payload.from_zone)
    return {"directions": directions, "used_ai": used_ai}


@app.post("/api/fan/find_food")
def find_food(payload: FoodFinderIn) -> dict:
    suggestions, used_ai = wayfinding.food_suggestions(payload.language, payload.from_zone)
    return {"suggestions": suggestions, "used_ai": used_ai}


@app.post("/api/volunteer/find_task_location")
def find_task_location(payload: TaskLocationIn) -> dict:
    vol = state.volunteers.get(payload.volunteer_id)
    if vol is None:
        raise HTTPException(status_code=404, detail="unknown volunteer_id")
    if vol.current_task is None:
        return {"directions": None, "used_ai": False, "detail": "No task currently assigned."}
    task = state.tasks.get(vol.current_task)
    if task is None:
        return {"directions": None, "used_ai": False, "detail": "No task currently assigned."}
    directions, used_ai = wayfinding.task_directions(vol.language, vol.zone, task.zone)
    return {"directions": directions, "used_ai": used_ai, "task_id": task.id, "task_zone": task.zone}


@app.get("/api/supervisor/view")
def supervisor_view() -> dict:
    return state.supervisor_view()


@app.post("/api/demo/reset")
def demo_reset() -> dict:
    state.seed()
    return {"ok": True}


@app.post("/api/demo/run_scenario")
def demo_run_scenario() -> dict:
    return {"transcript": run_scripted_demo(state)}


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "index.html"))
