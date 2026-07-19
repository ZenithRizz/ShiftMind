# ShiftMind

**An agentic GenAI coordination layer connecting fans and volunteers at FIFA World Cup 2026 stadiums.**

Built for the *GenAI Virtual Prompt Wars* hackathon (theme: enhance stadium operations and tournament experience using Generative AI — navigation, crowd management, accessibility, transportation, sustainability, multilingual assistance, operational intelligence, or real-time decision support).

## The problem

Each World Cup 2026 host stadium runs on a temporary, multilingual volunteer workforce coordinating in real time — while fans (many first-time visitors, non-English speakers, or needing accessibility support) have no low-friction way to signal a need and know it's being handled. Fan-facing concierge chatbots (including FIFA's own app) answer questions but can't dispatch help. Volunteer tools that exist treat volunteers as passive recipients of static suggestion lists with no memory of shift state. Nothing closes the loop between *"a fan needs something"* and *"a volunteer resolved it."*

## The idea

ShiftMind is a single **stateful agent** that fans and volunteers both talk to. The app opens by asking who you are — **Fan/Attendee**, **Volunteer**, or **Supervisor** — and routes you into the right experience. A fan submits a request in their own language (simulating a stadium QR-code entry point); the same orchestrator agent triages it, dispatches a translated instruction to the nearest available volunteer (with a just-in-time translated training card if it's a task type that volunteer hasn't handled yet in this shift), escalates automatically to a human supervisor if severity is high, and — when the volunteer marks it resolved — sends the fan a translated confirmation. Volunteer status updates (busy/free/done) update the same live shift state, so a task that was queued because everyone was busy gets dispatched the moment someone reports being free again.

Beyond the core coordination loop, fans and volunteers also get **AI-generated wayfinding**: fans can ask ShiftMind to find their seat or the nearest food stalls, and volunteers can ask where their currently-assigned task is — all generated from a small seeded stadium layout (`app/venue.py`) rather than hardcoded copy, so directions change with wherever the person actually is and wherever the task actually got dispatched.

This is deliberately **not** another fan-concierge chatbot layered next to a separate volunteer dashboard — see `outputs/hackathon-strategy.md` for the competitive research (an existing GitHub entry and FIFA's own official app already cover that ground) that led to this closed-loop, single-agent design instead.

## GenAI usage (mandatory requirement)

The orchestrator (`app/llm.py`, `OpenRouterBackend`) runs a genuine LLM **tool-use loop** against [OpenRouter](https://openrouter.ai)'s OpenAI-compatible endpoint (default model: `poolside/laguna-m.1:free`, configurable via `OPENROUTER_MODEL` — OpenRouter is a routing gateway, not a model itself, so any tool-calling-capable model listed there works). The model receives the incoming event (a fan request or volunteer update) plus a set of tools (`create_task`, `assign_or_queue`, `escalate`, `send_fan_message`, `send_volunteer_message`, `update_volunteer_status`, `resolve_task`, `get_queued_tasks` — see `app/tools.py`) and decides, turn by turn, which tools to call and in what order, including writing the translated fan/volunteer-facing messages itself. This is the multi-step, stateful agentic reasoning the hackathon's GenAI-mandatory requirement is built around — not a single prompt-in/response-out wrapper. The wayfinding features (`app/wayfinding.py`) are a second, simpler GenAI surface: single-turn calls that turn structured venue facts into natural-language directions.

**Run with `OPENROUTER_API_KEY` set to exercise this real GenAI path** — that is the actual submission being evaluated. Every AI-generated message in the UI is tagged **🤖 Live AI** or **⚙️ offline template** so it's never ambiguous which one produced a given response, and the header badge shows the exact model in use.

### Offline demo mode

If no `OPENROUTER_API_KEY` is set, the app falls back to a deterministic, keyword-based `OfflineBackend` (and matching templates in `app/wayfinding.py`) that calls the exact same tools/logic in a fixed sequence, purely so anyone cloning the repo can try the demo in seconds with zero setup. It is clearly not GenAI — it exists for convenience, not for grading, and is visibly labeled as such in the UI. **Please run the app with a real key for the actual demo/evaluation.**

## Running it

```bash
python -m venv .venv
source .venv/bin/activate   # or .venv\Scripts\activate on Windows
pip install -r requirements.txt

# optional — for the real GenAI path:
cp .env.example .env        # then fill in OPENROUTER_API_KEY (get one at https://openrouter.ai)
export $(cat .env | xargs)  # or use a tool like python-dotenv / your shell's env loading

uvicorn app.main:app --reload
```

Then open `http://127.0.0.1:8000`. It opens on a **"Who are you?"** screen — pick a role (use "Switch role" in the header to change later):
- **Fan / Attendee** — submit a help request in any language from any gate, find your seat (type any ticket text, e.g. "Section 134, Row 12, Seat 5"), or find nearby food stalls.
- **Volunteer** — report status/incidents as one of the three seeded volunteers (Jordan/English/Gate C, Lucia/Spanish/Gate A, Amara/French/Gate B), and ask "Where's my task?" once you've been dispatched something.
- **Supervisor** — live shift-state view (tasks, roster, escalations, event log), a **"Run scripted demo"** button that plays a fixed 5-step scenario end-to-end (see below), and a reset button.

State now persists to a local `shiftmind.db` (SQLite) between restarts — delete that file (or use "Reset shift") to start over.

## The scripted demo (`app/scenario.py`)

One button reproduces a fixed, narratable scenario that exercises every success metric from the PRD:

1. Maria (fan, Spanish, Gate C) requests a wheelchair escort → triaged, dispatched to Jordan with a first-time training card, Maria gets a Spanish acknowledgment.
2. Diego (fan, French, Gate B) reports a dangerous crowd crush → high severity → auto-escalated to the supervisor **and** dispatched to Amara.
3. Tom (fan, English, Gate A) reports a lost wallet → dispatched to Lucia (a Spanish-speaking volunteer — translation happens independently for each side).
4. Sofia (fan, Spanish, Gate C) reports a medical emergency → every volunteer is now busy, so the task **queues**.
5. Jordan reports finishing Maria's task → Jordan is freed, Maria gets a translated resolution message, **and** Sofia's queued medical task is immediately assigned to Jordan — proving the agent's decisions are driven by accumulated shift state, not just the latest message.

Across these 5 steps: 3 languages (Spanish/French/English), a closed fan-request→resolution loop, an automatic escalation, and a state-dependent dispatch decision are all demonstrated.

## Tests

```bash
pip install -r requirements-dev.txt
pytest tests/
```

`tests/test_scenario.py` runs the scripted demo against a fresh in-memory state and asserts the closed loop, the auto-escalation, and — the key claim of this design — that Sofia's medical task moves from `queued` to `assigned` once Jordan frees up, without needing an API key.

## Architecture

```
app/
  state.py      — shift-state graph (tasks, volunteers, escalations, event log), persisted via db.py
  db.py         — minimal SQLite persistence (single JSON blob, see "Scope notes" below)
  tools.py      — tool schemas + executors the orchestrator agent acts through
  llm.py        — OpenRouterBackend (real tool-use loop + single-turn generate_text) and OfflineBackend
  agent.py      — turns a fan/volunteer event into a backend call, reads back the resulting messages
  venue.py      — small seeded stadium layout (zones, section-to-gate mapping, food stalls)
  wayfinding.py — seat finder / food finder / task-location finder (AI-generated directions)
  scenario.py   — the scripted 5-step demo
  main.py       — FastAPI app (endpoints + static file serving)
static/         — plain HTML/CSS/JS frontend: role-select landing + Fan/Volunteer/Supervisor views
outputs/        — hackathon-strategy.md and prd.md (planning artifacts behind this build)
```

No local model weights, no bundled datasets, no frontend build artifacts — the repo stays well under the 10MB submission limit by construction.

## Scope notes

Single stadium, single shift. State persists to a local SQLite file (`shiftmind.db`, gitignored) as a single JSON blob rewritten after every mutation — deliberately simple rather than a normalized relational schema, since the actual requirement is "survives a restart," not multi-shift/multi-stadium history (that remains post-hackathon scope). 3 seeded volunteers; English/Spanish/French fully supported in offline mode (other languages route through the real OpenRouter/LLM path or fall back to English with a note). Wayfinding runs on a small hand-authored venue layout, not real geodata. Real IoT/CV crowd sensors, production auth, native mobile apps, real SMS/telephony, and multi-stadium support are explicitly out of scope — see `outputs/prd.md` for the full MoSCoW breakdown and rationale (note: the PRD predates the wayfinding features and the role-select flow, added afterward at the user's request; the architecture section above is the source of truth for current scope).
