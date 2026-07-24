# ShiftMind for Prompt_Wars

An agentic GenAI coordination layer connecting fans and volunteers at FIFA World Cup 2026 stadiums. Built for the *GenAI Virtual Prompt Wars* hackathon.

## Table of contents

- [Overview](#overview)
- [Key features](#key-features)
- [How it works](#how-it-works)
- [GenAI usage](#genai-usage-mandatory-requirement)
- [Getting started](#getting-started)
- [Using the app](#using-the-app)
- [The scripted demo](#the-scripted-demo)
- [Deployment](#deployment)
- [Testing](#testing)
- [Project structure](#project-structure)
- [Scope & limitations](#scope--limitations)
- [Roadmap](#roadmap)

## Overview

Each World Cup 2026 host stadium runs on a temporary, multilingual volunteer workforce coordinating in real time, while fans — many first-time visitors, non-English speakers, or people needing accessibility support — have no low-friction way to signal a need and know it's actually being handled.

The tools that exist today only solve half of this. Fan-facing concierge chatbots, including FIFA's own official app, can answer questions but can't dispatch help. Volunteer tools treat volunteers as passive recipients of a static suggestion list, with no memory of what's happening in the shift. Nothing closes the loop between "a fan needs something" and "a volunteer resolved it."

ShiftMind is a single stateful agent that fans and volunteers both talk to, so a request and its resolution are two sides of the same conversation instead of two disconnected systems.

This is deliberately *not* another fan-concierge chatbot bolted onto a separate volunteer dashboard — see [`outputs/hackathon-strategy.md`](outputs/hackathon-strategy.md) for the competitive research (an existing GitHub entry and FIFA's own app already cover that ground) that led to this closed-loop, single-agent design instead.

## Key features

The app opens by asking who you are — Fan/Attendee, Volunteer, or Supervisor — and routes you straight into the relevant experience.

From there, a fan can describe a need in their own language, and the same agent that handles that request triages it, dispatches a translated instruction to the nearest available volunteer, and sends the fan a translated confirmation once it's resolved. Volunteer status updates (busy, free, done) feed into that same live shift graph, so a task that got queued because everyone was busy is dispatched the moment someone reports being free again.

A few things worth calling out specifically:

- **Just-in-time training.** The first time a volunteer gets a task type they haven't handled this shift, the agent writes a short translated how-to card alongside the dispatch, rather than assuming they already know what to do.
- **Automatic escalation.** High-severity reports go to a human supervisor with a structured brief, in parallel with normal dispatch — the agent doesn't wait for a person to notice.
- **AI-generated wayfinding.** Fans can ask ShiftMind to find their seat or the nearest food stalls; volunteers can ask where their assigned task actually is. These are generated on the fly from a small seeded stadium layout (`app/venue.py`), not hardcoded copy.
- **Honest about what's AI.** Every AI-generated message is tagged in the UI as either 🤖 Live AI or ⚙️ offline template, and the header badge names the exact model in use.

If a real AI call fails — rate limit, network blip — the app falls back to deterministic offline logic for that one request instead of just crashing. And there's no local model weights, no bundled datasets, and no frontend build step, so the whole repo stays well under the 10MB hackathon submission limit without anyone having to think about it.

## How it works

```mermaid
flowchart LR
    subgraph Fans & Volunteers
        F["Fan"]
        V["Volunteer"]
    end

    F -- "request (any language)" --> O
    V -- "status update / incident" --> O

    O["Orchestrator Agent<br/>(tool-use loop)"] <--> S[("Shift State<br/>tasks · roster · escalations")]
    O -- "tool calls" --> T["Tools<br/>create_task · assign_or_queue<br/>escalate · resolve_task · ..."]
    T --> S

    O -- "translated dispatch" --> V
    O -- "translated confirmation" --> F
    O -- "structured brief" --> Sup["Supervisor"]
```

A fan or volunteer event gets handed to the orchestrator as a single message, and the model decides — turn by turn, via tool calls — whether to create a task, assign or queue it, escalate it, and what to say to whom, in which language. Every decision reads and writes the same shift-state graph, which is the whole point: later dispatch decisions depend on everything that's happened so far in the shift, not just whatever message just came in.

## GenAI usage (mandatory requirement)

The orchestrator (`app/llm.py`, `OpenRouterBackend`) runs a genuine LLM tool-use loop against [OpenRouter](https://openrouter.ai)'s OpenAI-compatible endpoint. The default model is `poolside/laguna-m.1:free`, configurable via `OPENROUTER_MODEL` — OpenRouter is a routing gateway, not a model itself, so any tool-calling-capable model listed there will work here.

The model receives the incoming event (a fan request or volunteer update) along with a set of tools:

| Tool | Purpose |
|---|---|
| `create_task` | Turn a triaged request into a task in the shift graph |
| `assign_or_queue` | Match a task to an available volunteer, or queue it |
| `escalate` | Send a structured brief to the supervisor for high-severity tasks |
| `send_fan_message` / `send_volunteer_message` | Write a translated message to the relevant party |
| `update_volunteer_status` | Record a volunteer going busy/available |
| `resolve_task` | Close out a task and surface the originating fan/zone/language |
| `get_queued_tasks` | Check what's dispatchable in a zone after a volunteer frees up |

It decides, turn by turn, which of these to call and in what order — including writing the translated fan/volunteer-facing messages itself (see `app/tools.py` for the full schemas). That's the multi-step, stateful agentic reasoning the hackathon's GenAI-mandatory requirement is really asking for, as opposed to a single prompt-in, response-out wrapper around an LLM call.

The wayfinding features (`app/wayfinding.py`) are a second, simpler GenAI surface — single-turn calls that turn structured venue facts into natural-language directions.

**Run with `OPENROUTER_API_KEY` set to exercise this real GenAI path.** That's the actual submission being evaluated.

### Offline demo mode

If no `OPENROUTER_API_KEY` is set, the app falls back to a deterministic, keyword-based `OfflineBackend` (and matching templates in `app/wayfinding.py`) that calls the exact same tools and logic in a fixed sequence. This exists purely so anyone cloning the repo can try the demo in seconds without any setup — it's clearly not GenAI, and it's labeled as such in the UI. Please run the app with a real key for the actual demo or evaluation.

## Getting started

### Prerequisites

- Python 3.11+
- An [OpenRouter](https://openrouter.ai) API key — optional, but required for the real GenAI path

### Installation

```bash
git clone https://github.com/ZenithRizz/ShiftMind.git
cd ShiftMind

python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### Configuration

```bash
cp .env.example .env
```

Then fill in `.env`:

```dotenv
OPENROUTER_API_KEY=sk-or-...
OPENROUTER_MODEL=poolside/laguna-m.1:free   # optional, this is the default
OPENROUTER_SITE_URL=                        # optional, shown on OpenRouter's leaderboards
OPENROUTER_SITE_NAME=                       # optional, shown on OpenRouter's leaderboards
```

Without `OPENROUTER_API_KEY` set, the app still runs — just in offline demo mode.

### Run it

```bash
uvicorn app.main:app --reload
```

Then open **http://127.0.0.1:8000**.

## Using the app

The app opens on a "Who are you?" screen. Pick a role — you can switch later from the header:

| Role | What you can do |
|---|---|
| **Fan / Attendee** | Submit a help request in any language from any gate · find your seat (type any ticket text, e.g. `Section 134, Row 12, Seat 5`) · find nearby food stalls |
| **Volunteer** | Report status/incidents as one of three seeded volunteers (Jordan · English · Gate C, Lucia · Spanish · Gate A, Amara · French · Gate B) · ask "Where's my task?" once dispatched something |
| **Supervisor** | Live shift-state view (tasks, roster, escalations, event log) · a "Run scripted demo" button that plays a fixed 5-step scenario end-to-end · a reset button |

State persists to a local `shiftmind.db` (SQLite) between restarts. Delete that file, or use "Reset shift" in the UI, to start over.

## The scripted demo

One button in the Supervisor view (`app/scenario.py`) replays a fixed, narratable scenario that hits every success metric from the PRD:

1. **Maria** (fan, Spanish, Gate C) requests a wheelchair escort. It's triaged and dispatched to Jordan with a first-time training card, and Maria gets a Spanish acknowledgment.
2. **Diego** (fan, French, Gate B) reports a dangerous crowd crush. High severity, so it's auto-escalated to the supervisor *and* dispatched to Amara.
3. **Tom** (fan, English, Gate A) reports a lost wallet, and it's dispatched to Lucia — a Spanish-speaking volunteer, so translation happens independently on each side of the conversation.
4. **Sofia** (fan, Spanish, Gate C) reports a medical emergency, but every volunteer is busy by this point, so the task queues instead of getting dropped.
5. **Jordan** reports finishing Maria's task. He's freed up, Maria gets a translated resolution message, and Sofia's queued medical task is immediately assigned to Jordan — which is the part that actually proves the agent's decisions are driven by accumulated shift state, not just whatever message came in last.

Across those five steps you get three languages, a closed request-to-resolution loop, an automatic escalation, and a state-dependent dispatch decision, all in one run.

## Deployment

The repo includes a `render.yaml` for deploying to [Render](https://render.com), which offers a free web service tier with no credit card required:

1. Push the repo to GitHub (already done here).
2. On Render, create a new **Blueprint** and point it at this repo — it'll pick up `render.yaml` and configure the build/start commands automatically.
3. Set `OPENROUTER_API_KEY` in the service's environment variables (left blank in `render.yaml` on purpose, so it's never committed).
4. Deploy. Render gives you an HTTPS URL once the build finishes.

A couple of things worth knowing about the free tier: the service spins down after 15 minutes of no traffic and takes about a minute to wake back up on the next request, and the SQLite state file doesn't persist across redeploys or restarts — both are fine for a demo link, but see [Scope & limitations](#scope--limitations) if that matters for your use case.

Any other host that runs a standard Python web service (Railway, Fly.io, PythonAnywhere, etc.) works too — the app just needs `pip install -r requirements.txt` and a start command of `uvicorn app.main:app --host 0.0.0.0 --port $PORT`, plus `OPENROUTER_API_KEY` set as an environment variable.

## Testing

```bash
pip install -r requirements-dev.txt
pytest tests/
```

`tests/test_scenario.py` runs the scripted demo against a fresh, isolated state and checks the closed loop, the auto-escalation, and — the thing this whole design rests on — that Sofia's medical task actually moves from `queued` to `assigned` once Jordan frees up. It runs entirely offline, no API key needed.

## Project structure

```
app/
  state.py      — shift-state graph (tasks, volunteers, escalations, event log), persisted via db.py
  db.py         — minimal SQLite persistence (single JSON blob, see Scope & limitations)
  tools.py      — tool schemas + executors the orchestrator agent acts through
  llm.py        — OpenRouterBackend (real tool-use loop + single-turn generate_text) and OfflineBackend
  agent.py      — turns a fan/volunteer event into a backend call, reads back the resulting messages
  venue.py      — small seeded stadium layout (zones, section-to-gate mapping, food stalls)
  wayfinding.py — seat finder / food finder / task-location finder (AI-generated directions)
  scenario.py   — the scripted 5-step demo
  main.py       — FastAPI app (endpoints + static file serving)
static/         — plain HTML/CSS/JS frontend: role-select landing + Fan/Volunteer/Supervisor views
outputs/        — hackathon-strategy.md and prd.md (planning artifacts behind this build)
tests/          — pytest suite
```

## Scope & limitations

This is a hackathon MVP, and the scope was chosen on purpose, not just run out of time:

Everything is single stadium, single shift — there's no multi-shift or multi-stadium history. Persistence is intentionally simple: state gets written to a local SQLite file (`shiftmind.db`, gitignored) as one JSON blob rewritten after every mutation, rather than a proper relational schema, because the actual requirement was "survives a restart," not "queryable history." There are 3 seeded volunteers covering English, Spanish, and French; other languages route through the real LLM path, or fall back to English with a note when running offline. Wayfinding runs on a small hand-authored venue layout rather than real geodata.

Explicitly out of scope: real IoT/CV crowd sensors, production authentication, native mobile apps, real SMS/telephony integration, and multi-stadium support.

See [`outputs/prd.md`](outputs/prd.md) for the full MoSCoW breakdown and rationale. One caveat: the PRD predates the wayfinding features and the role-select flow, both added afterward at the user's request, so this README's Project Structure and Scope sections are the more current source of truth.

## Roadmap

- Voice/SMS channel for fans and volunteers without a data connection or a dedicated app
- Multi-stadium, multi-shift persistence with a queryable history
- Real geodata-backed wayfinding
- Supervisor-initiated manual reassignment and override actions
