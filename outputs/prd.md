# ShiftMind — Product Requirements Document

**Input source:** `outputs/hackathon-strategy.md` (Selected Project + Build Constraints sections), as revised after the user asked to broaden scope from volunteers-only to fans-and-volunteers together.

**Post-build addendum:** after the initial build, the user reviewed it and asked for four changes not in the original scope below: (1) a role-select landing screen ("are you a fan, volunteer, or supervisor?") instead of always-visible tabs, (2) an AI-generated seat finder for fans, (3) an AI-generated food/amenity finder for fans, (4) an AI-generated task-location finder for volunteers, and (5) SQLite persistence so shift state survives a restart (the original MVP scope deliberately chose in-memory-only). These are implemented in `app/venue.py`, `app/wayfinding.py`, `app/db.py`, and the reworked `static/` frontend — this PRD body below reflects the original plan and is kept as historical record rather than rewritten; the README's Architecture/Scope Notes sections are the source of truth for current scope.

---

## 1. Product Vision

**Mission:** Give every FIFA World Cup 2026 stadium a shared, real-time nervous system that connects a fan's need to a volunteer's action — in any language — without either side waiting on a human dispatcher to bridge the gap.

**Goals:**
- Prove a genuinely agentic (stateful, multi-step) GenAI loop, not a collection of isolated prompt→response features.
- Demonstrate closed-loop coordination: fan request → triage → dispatch → resolution → translated follow-up.
- Ship a working, demoable scenario inside a GitHub repo under 10MB, with no local model weights.

**Problem statement:** During the FIFA World Cup 2026, each host stadium runs on a temporary, multilingual volunteer workforce coordinating in real time under match-day pressure — while fans (many first-time visitors, non-English speakers, or needing accessibility support) have no low-friction way to signal a need and know it's being handled. Fan-facing concierge chatbots (FIFA's own app, and a competing hackathon entry) answer questions but cannot dispatch help. Volunteer tools that exist treat volunteers as passive recipients of a capped suggestion list with no memory of shift state. Nothing closes the loop between "a fan needs something" and "a volunteer resolved it."

**Target users:** Stadium-attending fans (any language, any accessibility need) and volunteers/shift supervisors coordinating live at a World Cup venue.

**Personas:**

1. **Maria, 62** — traveling from Mexico City to her first FIFA World Cup match in the US. Speaks only Spanish, uses a wheelchair. Pain point: she doesn't know who to ask for an accessible-entrance escort, doesn't want to navigate an English-only app, and has no way to know help is actually coming.
2. **Jordan, 19** — a first-time local volunteer assigned to wayfinding/gate duty for a single match. Speaks English only. Pain point: has never handled an accessibility-escort request before and has no supervisor immediately reachable to ask how.
3. **Aisha** — shift supervisor overseeing ~30 volunteers across one stadium zone during a live match. Pain point: too many routine status pings to read individually; needs only the incidents that actually require her judgment, with enough context to act in seconds.

**Value proposition:** One agent, one shared live state — a fan's request and a volunteer's status update both feed the same shift graph, so dispatch decisions reflect what's actually happening right now, in every language involved, and fans get closure instead of silence.

**User stories (Must Have, Given/When/Then):**

- **US1.** As Maria (a fan), I want to submit a help request in Spanish by scanning a QR code, so that I don't need to speak English or download an app.
  *Given* a fan scans the stadium QR code and selects/types a request in Spanish, *when* they submit it, *then* the system creates a structured task, acknowledges receipt in Spanish, and begins dispatch within the demo's simulated time budget.

- **US2.** As Jordan (a volunteer), I want to receive a dispatch message in my own language telling me exactly what to do, so that I can act immediately without asking a supervisor.
  *Given* the orchestrator has matched an open task to Jordan, *when* the dispatch message is generated, *then* it is in Jordan's configured language, names the task, location, and any special handling needed (e.g., accessibility), and — if this task type is new to Jordan — includes an auto-generated micro-training card.

- **US3.** As Maria (a fan), I want to know my request is being handled, so that I'm not left wondering if anyone saw it.
  *Given* a volunteer has been dispatched to Maria's task, *when* the task's status changes (assigned → en route → resolved), *then* Maria receives a translated status update at each meaningful transition.

- **US4.** As Aisha (a supervisor), I want to be notified only when a situation needs my judgment, so that I'm not flooded with routine traffic.
  *Given* an incoming task or status report, *when* the orchestrator's severity classification crosses the escalation threshold, *then* a structured brief (what/where/who/why-escalated/recommended action) is sent to Aisha and not to volunteers generally.

- **US5.** As Jordan (a volunteer), I want my status updates to actually change what the system asks of me next, so that the agent doesn't ignore what I just told it.
  *Given* Jordan reports "gate C is now clear" or "I'm currently occupied with another task," *when* a new task is being matched, *then* the orchestrator's assignment decision reflects that updated state (proving statefulness, not single-shot Q&A).

**Success metrics / KPIs (demo-oriented, from the strategy handoff):**
1. A scripted scenario shows a non-English fan request triaged, dispatched, and resolved with a translated follow-up (closed loop).
2. A volunteer status update visibly changes a later dispatch decision (state carries across turns).
3. At least 3 languages demonstrated across fan requests and volunteer/supervisor messages.
4. At least one severity-based auto-escalation to a supervisor occurs without being manually triggered.
5. Final repo size is under 10MB with no committed model weights.

---

## 2. Functional Requirements

**F1 — Fan Request Intake**
*Purpose:* Let a fan report a need with minimal friction, in any language.
*Description:* A lightweight entry point (simulating a stadium QR code → web form/chat) where a fan types free text (or picks from quick-select categories: accessibility, lost person/item, medical, translation/wayfinding help, safety/crowd concern) and an optional seat/gate zone identifier.
*Inputs:* free-text request, optional structured category, zone/seat identifier, fan's language (auto-detected from text or explicitly selected).
*Outputs:* an acknowledgment message in the fan's language; a structured task object appended to shift state.
*Business rules:* every submission must produce a task with a category, a severity estimate, and a zone, even if the fan's text is vague — the agent must ask at most one clarifying question before proceeding, never loop indefinitely.
*Dependencies:* F3 (orchestrator), language detection/translation capability.
*Priority:* P0.
*Edge cases:* empty/gibberish input → ask one clarifying question, then default to a generic "general assistance" task rather than blocking; extremely long input → truncate and summarize before classification; profanity/abuse → log and route as low-severity, no special handling needed for a hackathon demo; duplicate submissions from the same fan within a short window → merge into the existing open task rather than creating a second one.
*Validation:* reject only fully empty submissions; everything else is accepted and triaged.
*Error handling:* if the LLM call fails or times out, retry once, then fall back to creating an "unclassified — needs human triage" task rather than dropping the request silently.

**F2 — Volunteer Status & Reporting Interface**
*Purpose:* Let a volunteer report availability, completion, or a new incident, and receive dispatches.
*Description:* A chat-style interface where a volunteer sends free-text updates ("free now," "done with task #4," "gate C looks overcrowded") and receives incoming dispatch messages.
*Inputs:* free-text status/incident report, volunteer ID, language preference.
*Outputs:* updated volunteer state (available/busy/zone), and any new dispatch message addressed to them.
*Business rules:* a volunteer can only be assigned one active task at a time in the MVP; reporting "free" must make them immediately eligible for the next dispatch decision.
*Dependencies:* F3, F4.
*Priority:* P0.
*Edge cases:* volunteer reports status for a task that doesn't exist → acknowledge gracefully, no crash; volunteer goes silent mid-task → out of scope for MVP (see Won't Have — no timeout/no-response handling required for the demo).
*Validation:* volunteer ID must match a known seeded volunteer for the scenario.
*Error handling:* same retry-once-then-flag pattern as F1.

**F3 — Orchestrator Agent Core (stateful loop)**
*Purpose:* The central agentic loop: classify → decide → generate → route, holding live shift state across turns.
*Description:* Maintains an in-memory (or lightweight persisted) shift graph: open tasks, volunteer roster with status/zone/language, resolved-task history, escalation log. On every new fan request or volunteer update, it re-evaluates state and decides the next action(s) via LLM tool-calling/function-calling rather than a single fixed prompt.
*Inputs:* structured events from F1/F2.
*Outputs:* task creations/updates, dispatch decisions, escalation triggers, fan follow-up triggers.
*Business rules:* state must persist across the whole scripted demo session (not reset per request) — this is the feature that most directly proves "agentic" over "chatbot."
*Dependencies:* none (this is the core); everything else depends on it.
*Priority:* P0.
*Edge cases:* two fan requests arrive for the same zone simultaneously → process sequentially, second decision must reflect the first's effect on volunteer availability; no volunteers available in a zone → task remains open/queued and is surfaced to the supervisor view rather than silently dropped.
*Validation:* every state mutation must be logged with a timestamp and triggering event for demo traceability.
*Error handling:* if the underlying LLM call errors, the state graph itself must not corrupt — failed decisions leave the task in its prior status rather than a partial/inconsistent one.

**F4 — Task Dispatch & Translation**
*Purpose:* Turn a triaged task into a role-appropriate, translated instruction for the matched volunteer.
*Description:* Given an open task and current volunteer roster, selects an eligible volunteer (available, matching zone) and generates a dispatch message translated into that volunteer's language, including any special handling notes (e.g., "fan uses a wheelchair — use the ramp entrance at Gate C").
*Inputs:* task object, volunteer roster/state.
*Outputs:* a translated dispatch message; a task status update to "assigned."
*Business rules:* prefer the nearest/most-idle matching volunteer in the same zone; if none, escalate to "queued — awaiting availability" rather than assigning cross-zone in the MVP.
*Dependencies:* F3.
*Priority:* P0.
*Edge cases:* no eligible volunteer exists at all → surface as an unassigned task on the supervisor view (F8) rather than looping retries.
*Validation:* dispatch message must include task ID for traceability back to F1's originating request.
*Error handling:* translation failure → fall back to the source language with a flagged note, never block dispatch entirely.

**F5 — Just-in-Time Multilingual Micro-Training (Should Have)**
*Purpose:* Generate a short, translated how-to card the first time a volunteer is dispatched to a task type they haven't handled in this shift.
*Description:* Tracks per-volunteer task-type history; on a new type, generates a 3–5 step card (e.g., "How to guide a wheelchair user to the Gate C accessible entrance") in the volunteer's language, attached to the dispatch message.
*Inputs:* task category, volunteer's task-type history.
*Outputs:* an inline training card.
*Priority:* P1.
*Edge cases:* volunteer already saw this task type earlier in the shift → suppress the card to avoid noise.

**F6 — Escalation Engine**
*Purpose:* Route high-severity situations to a human supervisor with enough context to act immediately.
*Description:* Every triaged task/report gets a 1–10 severity score from the orchestrator; scores above a fixed threshold (e.g., ≥7 — medical, safety/crowd danger, lost child) generate a structured brief (what/where/who/why/recommended action) sent to the supervisor view, separate from routine dispatch traffic.
*Inputs:* task/report plus its severity score.
*Outputs:* a structured escalation entry.
*Business rules:* escalation does not replace dispatch — a high-severity task is both escalated to the supervisor and dispatched to the nearest volunteer in parallel, since a supervisor may not respond in demo time.
*Dependencies:* F3.
*Priority:* P0.
*Edge cases:* severity score borderline (6–7) → still escalate; false negatives are worse than false positives for this feature's purpose.
*Validation:* every escalation must reference the originating task ID.
*Error handling:* if brief generation fails, escalate with the raw report text rather than suppressing the escalation.

**F7 — Fan Resolution Follow-Up**
*Purpose:* Close the loop back to the fan in their language as their task progresses.
*Description:* On each meaningful status transition (assigned → en route → resolved), generate a short translated update to the fan.
*Inputs:* task status transition, fan's language.
*Outputs:* translated status message.
*Priority:* P0.
*Edge cases:* task ultimately can't be resolved in the demo window → send an honest translated "still in progress" update rather than a false "resolved."

**F8 — Minimal Supervisor View (Should Have)**
*Purpose:* Give Aisha visibility into open tasks, volunteer roster state, and escalations.
*Description:* A read-mostly view listing current tasks by status, the volunteer roster with availability, and an escalation feed.
*Priority:* P1.
*Edge cases:* out of scope for MVP: supervisor-initiated reassignment (view-only for the demo; see Won't Have).

---

## 3. Non-Functional Requirements

- **Performance:** for the hackathon, dispatch/translation/follow-up generation should complete within a few seconds per step so a live scripted demo doesn't stall; no formal SLA needed pre-launch.
- **Scalability:** MVP holds shift state for a single stadium/single shift in memory or a single lightweight DB file; multi-stadium/multi-shift scaling is explicitly post-hackathon.
- **Accessibility:** the fan intake and follow-up messages are the accessibility surface for this MVP (serves fans who can't use a full app); rich accessibility UI (screen-reader-optimized flows, high-contrast themes) is a post-hackathon concern — for the demo, plain, clear text output is the bar.
- **Localization:** at least 3 languages must work end-to-end for the demo (e.g., English, Spanish, one more); full FIFA-scale language coverage is post-hackathon.
- **Availability:** demo-grade only — a single run must complete reliably; no uptime guarantees.
- **Security/Privacy:** no real personal data — the demo runs on fictitious fans/volunteers; do not collect or log anything resembling real PII. Post-hackathon, this would need real data-handling and consent review before touching real attendee data.
- **Reliability:** state mutations must be logged (see F3) so a demo run's behavior is explainable/reproducible; retry-once-then-flag is the standard error posture across F1–F7.
- **Compliance:** out of scope for the hackathon; flagged as a pre-production requirement in Open Questions.

---

## 4. MVP Scope (MoSCoW)

**Must Have**
- F1 Fan Request Intake
- F2 Volunteer Status & Reporting Interface
- F3 Orchestrator Agent Core (stateful loop)
- F4 Task Dispatch & Translation
- F6 Escalation Engine
- F7 Fan Resolution Follow-Up
- A scripted demo scenario exercising all success metrics end-to-end
- Repo under 10MB, no local model weights, `.gitignore` covering build artifacts/dependencies

**Should Have**
- F5 Just-in-Time Multilingual Micro-Training
- F8 Minimal Supervisor View

**Could Have**
- Voice/SMS channel (no-app-needed access) for fans and volunteers
- True geolocation-based nearest-volunteer matching (vs. zone-based)
- Multi-agent split (separate dispatcher/translator/trainer sub-agents) instead of one orchestrator
- Persistent multi-session storage (vs. single in-memory demo run)

**Won't Have (this build)**
- Real IoT/computer-vision crowd sensors or camera integration
- Production authentication/user accounts for fans or volunteers
- Native mobile app (web/chat surface only)
- Real SMS/telephony integration (simulated in-app for the demo)
- Multi-stadium/multi-tenant support
- Ticketing/payment integration
- Supervisor-initiated manual reassignment or override actions
- Volunteer no-response/timeout handling

---

## 5. Feature Breakdown

| Feature | Sub-feature | Depends on | Complexity | Est. effort |
|---|---|---|---|---|
| F1 Fan Intake | Quick-select category + free-text form | — | S | 2h |
| F1 Fan Intake | Language auto-detect/select | F1 form | S | 1h |
| F1 Fan Intake | Clarifying-question fallback for vague input | F3 | M | 2h |
| F2 Volunteer Interface | Status/report chat surface | — | S | 2h |
| F2 Volunteer Interface | Dispatch message display | F4 | S | 1h |
| F3 Orchestrator Core | Shift state graph (tasks, roster, log) | — | M | 4h |
| F3 Orchestrator Core | LLM tool-calling loop (classify/decide/act) | F3 state graph | L | 6h |
| F3 Orchestrator Core | Severity scoring | F3 loop | M | 2h |
| F4 Dispatch & Translation | Volunteer matching (zone/availability) | F3 | M | 3h |
| F4 Dispatch & Translation | Translated dispatch message generation | F3, F4 matching | M | 2h |
| F6 Escalation Engine | Threshold check + structured brief generation | F3 severity scoring | S | 2h |
| F6 Escalation Engine | Supervisor feed delivery | F8 (or console/log for MVP) | S | 1h |
| F7 Fan Follow-Up | Status-transition-triggered translated messages | F3, F4 | S | 2h |
| F5 Micro-Training (P1) | Per-volunteer task-type history tracking | F3 | S | 1h |
| F5 Micro-Training (P1) | Translated how-to card generation | F5 history | M | 2h |
| F8 Supervisor View (P1) | Read-only task/roster/escalation feed | F3, F6 | M | 3h |
| Demo Scenario | Scripted multi-turn scenario covering all 5 success metrics | all Must Have | M | 3h |
| Packaging | `.gitignore`, dependency trim, size check <10MB | all | S | 1h |

*Total Must Have estimate: ~29h — scoped for a solo/small builder within a short async window, per Build Constraints.*

---

## 6. App Flow

**Screen 1 — Fan Request (Must Have)**
*Purpose:* entry point for a fan to submit a need.
*Displayed data:* language selector (default: auto-detect), category quick-picks, free-text box, zone/gate identifier (pre-filled if via QR code simulation).
*Buttons/forms:* category buttons, text input, submit.
*Navigation:* on submit → confirmation/acknowledgment screen (in-line, same view).
*States:* empty (prompt to describe need), loading (submitting), success (acknowledgment + task ID shown), error (retry prompt if submission fails).
*Microinteractions:* acknowledgment appears in the fan's language within the demo's response budget.
*API interactions:* POST request → F1 → F3.

**Screen 2 — Fan Status View (Must Have)**
*Purpose:* shows the fan their request's live status.
*Displayed data:* current status (submitted/assigned/en route/resolved), translated follow-up messages as they arrive.
*States:* polling/loading, updated, resolved, "still in progress" fallback.
*API interactions:* polls or receives push updates from F7.

**Screen 3 — Volunteer Chat (Must Have)**
*Purpose:* volunteer reports status and receives dispatches.
*Displayed data:* message history (their reports + incoming dispatch messages, including any attached training card).
*Buttons/forms:* free-text input, quick "free"/"done" buttons.
*States:* idle (no active task), assigned (task details shown), error (failed report, retry).
*API interactions:* POST status → F2 → F3; receives dispatch → F4.

**Screen 4 — Supervisor View (Should Have)**
*Purpose:* Aisha's read-only oversight.
*Displayed data:* open tasks by status, volunteer roster with availability/zone, escalation feed with structured briefs.
*States:* empty (no escalations), populated, live-updating during the scripted demo.

**User Journey (primary persona: Maria):** scans QR code (Screen 1) → types request in Spanish → sees acknowledgment → orchestrator triages and dispatches to Jordan (Screen 3, who gets a translated dispatch + training card since it's his first accessibility task) → Maria's status view (Screen 2) updates to "assigned," then "en route" → Jordan marks task done → Maria receives translated "resolved" message. **Wow moment:** Maria sees a real-time, correctly-translated confirmation that a specific volunteer is on the way — proving the loop actually closes, not just that a chatbot answered a question.

```mermaid
flowchart TD
    A[Fan scans QR code / opens intake] --> B[Fan submits request in own language]
    B --> C{Orchestrator: classify & score severity}
    C -->|Clear| D[Create task in shift state]
    C -->|Vague| E[Ask one clarifying question] --> D
    D --> F{Severity >= threshold?}
    F -->|Yes| G[Escalate structured brief to Supervisor]
    F -->|No| H[Match nearest available volunteer]
    G --> H
    H --> I[Generate translated dispatch message + training card if new task type]
    I --> J[Volunteer receives dispatch, acts]
    J --> K[Volunteer reports status update]
    K --> L[Orchestrator updates shift state]
    L --> M{Task resolved?}
    M -->|No| N[Send translated interim update to fan] --> K
    M -->|Yes| O[Send translated resolution message to fan]
```

**Navigation / screen map:**
- Screen 1 (Fan Request) → Screen 2 (Fan Status View) — automatic after submission.
- Screen 3 (Volunteer Chat) — independent entry point, linked to Screen 1/2 only through shared orchestrator state, not direct navigation.
- Screen 4 (Supervisor View) — independent entry point, read-only, reflects state changes from all of the above.

---

## 7. Open Questions / PM Notes

- **Concept concern (flagged, not fixed):** the strategy handoff's "Should Have" item F8 (Supervisor View) and "Could Have" voice/SMS channel are both strong differentiators for judge demo impact; if time allows only one stretch item, F8 is recommended over voice/SMS since it's lower integration risk and still visibly proves the closed-loop/escalation story.
- **Assumption:** "zone" is treated as a simple label (e.g., "Gate C") rather than real geodata; true geolocation matching is explicitly deferred (Could Have).
- **Assumption:** the demo runs as a single scripted session with seeded fans/volunteers rather than open real-world signup — appropriate for a hackathon demo, not for production.
- **Risk noticed:** F3's LLM tool-calling loop is the single most important feature for judge-visible differentiation (it's what separates this from the discovered competing repo's single-shot-per-module pattern) — if time runs short, protect F3's statefulness over adding F5/F8, since a working stateful core beats more shallow surface area.
- **Deferred to engineering:** choice of LLM provider/SDK, backend framework, and whether state is in-memory vs. SQLite — the strategy doc recommends avoiding local model weights to respect the 10MB constraint, but the specific stack is intentionally left open for the build phase.
- **Deferred to engineering:** exact severity-scoring rubric (what maps to 1–10) — F6 specifies behavior and threshold logic but not the scoring model itself.
- **Compliance note:** real deployment would require data-privacy/consent review (handling real fans' language, accessibility needs, and location) before touching production data; explicitly out of scope for this hackathon build.
