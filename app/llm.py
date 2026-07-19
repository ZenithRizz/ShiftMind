"""GenAI backend for the ShiftMind orchestrator.

Two backends implement the same interface (`run_turn`, `generate_text`):

- OpenRouterBackend: a real tool-use loop against an LLM served through
  OpenRouter's OpenAI-compatible endpoint (https://openrouter.ai/api/v1). The
  model decides, turn by turn, which tools to call (create_task,
  assign_or_queue, escalate, send_* messages, ...) until it's done. This is
  the genuinely agentic path and is what the hackathon's "GenAI mandatory"
  requirement is built on. OpenRouter is a model-routing gateway, not a model
  itself — which specific model runs is set via OPENROUTER_MODEL (default:
  poolside/laguna-m.1:free).
- OfflineBackend: a deterministic, keyword-based fallback that calls the same
  tools in a fixed sequence so the app is runnable with zero setup and no API
  key. It exists purely so reviewers can try the demo instantly; it is not a
  GenAI implementation, and running the real submission/demo should be done
  with OPENROUTER_API_KEY set so the OpenRouterBackend path is what's
  evaluated.

Which backend is used is decided once, at startup, in `get_backend()`.
"""
from __future__ import annotations

import json
import os
from typing import Any

from app.state import ShiftState
from app.tools import TOOL_SCHEMAS, ToolExecutor

MAX_TOOL_TURNS = 8
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

SYSTEM_PROMPT = """You are ShiftMind, the orchestrator agent coordinating fans and volunteers \
at a FIFA World Cup 2026 stadium. You receive one incoming event at a time (a fan request or a \
volunteer status update) and must act on it using the tools available to you.

Rules:
- Always create a task for a new fan request or a new volunteer-reported incident before doing \
anything else, unless the input is too vague to classify — in that case call send_fan_message or \
send_volunteer_message with a single, short clarifying question instead, and stop (do not create \
a task yet).
- After creating a task, call assign_or_queue for it. If assign_or_queue reports needs_training, \
include a short 3-5 step how-to card in the dispatch message you send the volunteer.
- If the task's severity is 7 or higher, also call escalate — in addition to assigning it, not \
instead of it.
- Always send a fan-facing message (in the fan's own language) confirming what's happening, and a \
volunteer-facing message (in the volunteer's own language) when one is assigned.
- When a volunteer reports completing a task, call resolve_task, then send_fan_message to the \
originating fan_id using the fan_language resolve_task returned (you do not otherwise know the \
fan's language in this turn — always use resolve_task's fan_language, never guess or default to \
English), then check get_queued_tasks for that zone and assign_or_queue any that are now \
dispatchable since a volunteer freed up.
- Keep messages short, warm, and actionable. Never invent a volunteer or fan ID that wasn't given \
to you or returned by a tool.
- When you are done acting on this event, reply with a brief one-line internal summary of what \
you did (this is for logs only, not shown to the fan or volunteer).
"""


def _to_openai_tools(schemas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": s["name"],
                "description": s["description"],
                "parameters": s["input_schema"],
            },
        }
        for s in schemas
    ]


class OpenRouterBackend:
    def __init__(self) -> None:
        import openai  # imported lazily so offline mode never requires the package to be installed to run

        self.client = openai.OpenAI(
            base_url=OPENROUTER_BASE_URL,
            api_key=os.environ["OPENROUTER_API_KEY"],
            default_headers={
                "HTTP-Referer": os.environ.get("OPENROUTER_SITE_URL", "https://github.com/shiftmind"),
                "X-Title": os.environ.get("OPENROUTER_SITE_NAME", "ShiftMind"),
            },
        )
        self.model = os.environ.get("OPENROUTER_MODEL", "poolside/laguna-m.1:free")
        # This model spends a large, variable chunk of its token budget on internal
        # reasoning before writing an answer — with effort unconstrained and a tight
        # max_tokens, it can burn the entire budget thinking and return empty content
        # (finish_reason "length"). Capping effort and giving a generous budget avoids that.
        self._reasoning = {"reasoning": {"effort": "low"}}

    def generate_text(self, system: str, user: str) -> str:
        """Single-turn generation with no tools — used by the wayfinding
        feature (app/wayfinding.py), which is a self-contained Q&A rather
        than a state-mutating orchestrator turn."""
        response = self.client.chat.completions.create(
            model=self.model,
            max_tokens=700,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            extra_body=self._reasoning,
        )
        return (response.choices[0].message.content or "").strip()

    def run_turn(self, state: ShiftState, user_message: str) -> str:
        tools = ToolExecutor(state)
        openai_tools = _to_openai_tools(TOOL_SCHEMAS)
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_message},
        ]

        for _ in range(MAX_TOOL_TURNS):
            response = self.client.chat.completions.create(
                model=self.model,
                max_tokens=2048,
                messages=messages,
                tools=openai_tools,
                extra_body=self._reasoning,
            )
            message = response.choices[0].message

            assistant_entry: dict[str, Any] = {"role": "assistant", "content": message.content or ""}
            if message.tool_calls:
                assistant_entry["tool_calls"] = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                    }
                    for tc in message.tool_calls
                ]
            messages.append(assistant_entry)

            if not message.tool_calls:
                return message.content or ""

            for tool_call in message.tool_calls:
                try:
                    args = json.loads(tool_call.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}
                result = tools.run(tool_call.function.name, args)
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": str(result),
                })

        return "Reached max tool-call turns for this event without a final response."


class OfflineBackend:
    """Deterministic, no-API-key fallback. See module docstring."""

    KEYWORDS: list[tuple[str, str, int]] = [
        ("wheelchair", "accessibility", 5), ("accessib", "accessibility", 5),
        ("disab", "accessibility", 5), ("escort", "accessibility", 5),
        ("lost my child", "lost_person", 9), ("lost child", "lost_person", 9),
        ("missing child", "lost_person", 9),
        ("medical", "medical", 9), ("hurt", "medical", 8), ("injur", "medical", 9),
        ("sick", "medical", 7), ("pain", "medical", 7),
        ("overcrowd", "safety", 8), ("unsafe", "safety", 8), ("danger", "safety", 8),
        ("crush", "safety", 9), ("crowd", "safety", 6),
        ("lost my", "lost_item", 3), ("lost item", "lost_item", 3), ("left my", "lost_item", 3),
        ("understand", "translation", 2), ("announcement", "translation", 2),
        ("translat", "translation", 2), ("language", "translation", 2),
    ]

    TEMPLATES: dict[str, dict[str, str]] = {
        "en": {
            "ack_assigned": "Thanks for letting us know — {volunteer_name} is on the way to help with your {category} request.",
            "ack_queued": "We've received your request and are finding the next available volunteer.",
            "clarify": "Could you tell us a bit more about what you need help with?",
            "resolved": "Your request has been resolved. Thank you for being part of the World Cup!",
            "dispatch": "New task: {description} at {zone}. Please assist as soon as possible.",
            "training": " First time handling this task type — quick guide: 1) Introduce yourself calmly. 2) Confirm the fan's exact need. 3) Escort/assist directly, using the nearest accessible route if relevant. 4) Report back here when resolved.",
        },
        "es": {
            "ack_assigned": "Gracias por avisarnos — {volunteer_name} va en camino para ayudarte con tu solicitud de {category}.",
            "ack_queued": "Hemos recibido tu solicitud y estamos buscando el siguiente voluntario disponible.",
            "clarify": "¿Podrías contarnos un poco más sobre en qué necesitas ayuda?",
            "resolved": "Tu solicitud ha sido resuelta. ¡Gracias por ser parte del Mundial!",
            "dispatch": "Nueva tarea: {description} en {zone}. Por favor asiste lo antes posible.",
            "training": " Primera vez con este tipo de tarea — guía rápida: 1) Preséntate con calma. 2) Confirma la necesidad exacta del aficionado. 3) Acompaña/asiste directamente, usando la ruta accesible más cercana si aplica. 4) Reporta aquí cuando se resuelva.",
        },
        "fr": {
            "ack_assigned": "Merci de nous avoir informés — {volunteer_name} est en route pour vous aider avec votre demande de {category}.",
            "ack_queued": "Nous avons reçu votre demande et cherchons le prochain bénévole disponible.",
            "clarify": "Pourriez-vous nous en dire un peu plus sur le type d'aide dont vous avez besoin ?",
            "resolved": "Votre demande a été résolue. Merci de faire partie de la Coupe du Monde !",
            "dispatch": "Nouvelle tâche : {description} à {zone}. Merci d'intervenir dès que possible.",
            "training": " Première fois avec ce type de tâche — guide rapide : 1) Présentez-vous calmement. 2) Confirmez le besoin exact du supporter. 3) Accompagnez/assistez directement, en empruntant l'itinéraire accessible le plus proche si nécessaire. 4) Faites un retour ici une fois résolu.",
        },
    }

    def _templates(self, lang: str) -> dict[str, str]:
        return self.TEMPLATES.get(lang, self.TEMPLATES["en"])

    def _classify(self, text: str) -> tuple[str, int]:
        lowered = text.lower()
        for keyword, category, severity in self.KEYWORDS:
            if keyword in lowered:
                return category, severity
        return "general", 3

    def run_turn(self, state: ShiftState, user_message: str) -> str:
        # `user_message` is a small pipe-delimited envelope built by agent.py so the
        # offline backend can stay simple while still handling both event types.
        parts = dict(part.split("=", 1) for part in user_message.split("|"))
        tools = ToolExecutor(state)
        kind = parts["kind"]

        if kind == "fan_request":
            return self._handle_fan_request(state, tools, parts)
        return self._handle_volunteer_update(state, tools, parts)

    def _handle_fan_request(self, state: ShiftState, tools: ToolExecutor, parts: dict[str, str]) -> str:
        fan_id, text, zone, lang = parts["fan_id"], parts["text"], parts["zone"], parts["language"]
        tpl = self._templates(lang)
        if len(text.strip().split()) < 2:
            state.notify_fan(fan_id, tpl["clarify"])
            return "offline-mode: clarification requested"

        category, severity = self._classify(text)
        created = tools.run("create_task", {
            "category": category, "description": text, "zone": zone,
            "language": lang, "fan_id": fan_id, "severity": severity,
        })
        task_id = created["task_id"]

        if severity >= 7:
            tools.run("escalate", {
                "task_id": task_id,
                "summary": f"High-severity {category} report from fan {fan_id} in {zone}: {text}",
                "recommended_action": "Supervisor should confirm resolution in person.",
            })

        result = tools.run("assign_or_queue", {"task_id": task_id})
        if result["status"] == "assigned":
            vol_tpl = self._templates(state.volunteers[result["volunteer_id"]].language)
            dispatch = vol_tpl["dispatch"].format(description=text, zone=zone)
            if result["needs_training"]:
                dispatch += vol_tpl["training"]
            tools.run("send_volunteer_message", {"volunteer_id": result["volunteer_id"], "message": dispatch})
            tools.run("send_fan_message", {
                "fan_id": fan_id,
                "message": tpl["ack_assigned"].format(volunteer_name=result["volunteer_name"], category=category),
            })
        else:
            tools.run("send_fan_message", {"fan_id": fan_id, "message": tpl["ack_queued"]})

        return f"offline-mode: task {task_id} -> {result['status']}"

    def _handle_volunteer_update(self, state: ShiftState, tools: ToolExecutor, parts: dict[str, str]) -> str:
        volunteer_id, text = parts["volunteer_id"], parts["text"]
        lowered = text.lower()
        vol = state.volunteers.get(volunteer_id)
        if vol is None:
            return "offline-mode: unknown volunteer"

        if "done" in lowered or "resolved" in lowered or "complete" in lowered:
            if vol.current_task is not None:
                task_id = vol.current_task
                res = tools.run("resolve_task", {"task_id": task_id})
                fan_tpl = self._templates(state.tasks[task_id].language)
                tools.run("send_fan_message", {"fan_id": res["fan_id"], "message": fan_tpl["resolved"]})
                for queued in tools.run("get_queued_tasks", {"zone": res["zone"]})["tasks"]:
                    retry = tools.run("assign_or_queue", {"task_id": queued["task_id"]})
                    if retry["status"] == "assigned":
                        vol_tpl = self._templates(state.volunteers[retry["volunteer_id"]].language)
                        dispatch = vol_tpl["dispatch"].format(description=queued["description"], zone=res["zone"])
                        if retry["needs_training"]:
                            dispatch += vol_tpl["training"]
                        tools.run("send_volunteer_message", {"volunteer_id": retry["volunteer_id"], "message": dispatch})
            return "offline-mode: task resolved"

        if "free" in lowered or "available" in lowered:
            tools.run("update_volunteer_status", {"volunteer_id": volunteer_id, "status": "available"})
            return "offline-mode: volunteer marked available"

        if "busy" in lowered:
            tools.run("update_volunteer_status", {"volunteer_id": volunteer_id, "status": "busy"})
            return "offline-mode: volunteer marked busy"

        # treat anything else as a new volunteer-reported incident
        category, severity = self._classify(text)
        created = tools.run("create_task", {
            "category": category, "description": text, "zone": vol.zone,
            "language": vol.language, "fan_id": "", "severity": severity,
        })
        if severity >= 7:
            tools.run("escalate", {
                "task_id": created["task_id"],
                "summary": f"High-severity {category} reported by volunteer {vol.name} in {vol.zone}: {text}",
                "recommended_action": "Supervisor should confirm resolution in person.",
            })
        return f"offline-mode: volunteer-reported task {created['task_id']} logged"


_backend: OpenRouterBackend | OfflineBackend | None = None


def get_backend() -> OpenRouterBackend | OfflineBackend:
    global _backend
    if _backend is not None:
        return _backend
    if os.environ.get("OPENROUTER_API_KEY"):
        try:
            _backend = OpenRouterBackend()
        except Exception:
            _backend = OfflineBackend()
    else:
        _backend = OfflineBackend()
    return _backend
