const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

async function api(path, options) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.detail || res.statusText);
  return body;
}

// ---- role-select landing ----------------------------------------------
function showPanel(id) {
  $$(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === id));
  $("#switch-role").hidden = id === "role-select";
}
$$(".role-card").forEach((card) => {
  card.addEventListener("click", () => showPanel(`tab-${card.dataset.role}`));
});
$("#switch-role").addEventListener("click", () => showPanel("role-select"));

// ---- shared helpers ------------------------------------------------------
function aiTag(usedAi) {
  return usedAi === undefined ? "" : `<span class="ai-tag ${usedAi ? "" : "offline"}">${usedAi ? "🤖 Live AI" : "⚙️ offline template"}</span>`;
}

function appendLog(containerId, text, usedAi, isError = false) {
  const container = $(containerId);
  const entry = document.createElement("div");
  entry.className = "log-entry" + (isError ? " error" : "");
  entry.innerHTML = `${text}${isError ? "" : aiTag(usedAi)}`;
  container.prepend(entry);
}

async function checkBackend() {
  try {
    const health = await api("/api/health");
    const badge = $("#backend-badge");
    if (health.backend === "OpenRouterBackend") {
      badge.textContent = `Live AI agent (${health.model || "OpenRouter"})`;
      badge.classList.add("live");
    } else {
      badge.textContent = "Offline demo mode (no OPENROUTER_API_KEY set)";
    }
  } catch (e) {
    $("#backend-badge").textContent = "Backend unreachable";
  }
}

async function loadVolunteers() {
  const { volunteers } = await api("/api/volunteers");
  const select = $("#volunteer-select");
  select.innerHTML = volunteers
    .map((v) => `<option value="${v.id}">${v.name} — ${v.zone} (${v.language})</option>`)
    .join("");
}

$$(".quick-picks button").forEach((btn) => {
  btn.addEventListener("click", () => {
    const form = btn.closest("form");
    form.querySelector("textarea").value = btn.dataset.fill;
  });
});

// ---- fan: request ---------------------------------------------------------
$("#fan-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const payload = Object.fromEntries(new FormData(e.target).entries());
  try {
    const result = await api("/api/fan/request", { method: "POST", body: JSON.stringify(payload) });
    if (result.messages.length) {
      result.messages.forEach((m) => appendLog("#fan-log", m, result.used_ai));
    } else {
      appendLog("#fan-log", "(no fan-facing message generated)", result.used_ai);
    }
  } catch (err) {
    appendLog("#fan-log", String(err.message || err), undefined, true);
  }
});

// ---- fan: find my seat -----------------------------------------------------
$("#seat-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fanForm = $("#fan-form");
  const payload = {
    fan_id: fanForm.fan_id.value,
    language: fanForm.language.value,
    from_zone: fanForm.zone.value,
    seat_text: e.target.seat_text.value,
  };
  try {
    const result = await api("/api/fan/find_seat", { method: "POST", body: JSON.stringify(payload) });
    appendLog("#seat-log", result.directions, result.used_ai);
  } catch (err) {
    appendLog("#seat-log", String(err.message || err), undefined, true);
  }
});

// ---- fan: find food nearby --------------------------------------------------
$("#food-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fanForm = $("#fan-form");
  const payload = { fan_id: fanForm.fan_id.value, language: fanForm.language.value, from_zone: fanForm.zone.value };
  try {
    const result = await api("/api/fan/find_food", { method: "POST", body: JSON.stringify(payload) });
    appendLog("#food-log", result.suggestions, result.used_ai);
  } catch (err) {
    appendLog("#food-log", String(err.message || err), undefined, true);
  }
});

// ---- volunteer: status update ------------------------------------------------
$("#volunteer-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const payload = {
    volunteer_id: $("#volunteer-select").value,
    text: e.target.text.value,
  };
  try {
    const result = await api("/api/volunteer/update", { method: "POST", body: JSON.stringify(payload) });
    if (result.messages.length) {
      result.messages.forEach((m) => appendLog("#volunteer-log", m, result.used_ai));
    } else {
      appendLog("#volunteer-log", "(no volunteer-facing message generated)", result.used_ai);
    }
  } catch (err) {
    appendLog("#volunteer-log", String(err.message || err), undefined, true);
  }
});

// ---- volunteer: where's my task ----------------------------------------------
$("#task-location-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const payload = { volunteer_id: $("#volunteer-select").value };
  try {
    const result = await api("/api/volunteer/find_task_location", { method: "POST", body: JSON.stringify(payload) });
    if (result.directions) {
      appendLog("#task-location-log", result.directions, result.used_ai);
    } else {
      appendLog("#task-location-log", result.detail || "No task currently assigned.", undefined);
    }
  } catch (err) {
    appendLog("#task-location-log", String(err.message || err), undefined, true);
  }
});

// ---- supervisor -------------------------------------------------------------
function renderSupervisorView(view) {
  const tasksBody = $("#tasks-table tbody");
  tasksBody.innerHTML = view.tasks.map((t) => `
    <tr>
      <td>${t.id}</td><td>${t.category}</td><td>${t.severity}</td>
      <td>${t.zone}</td><td>${t.status}</td><td>${t.assigned_volunteer || "—"}</td>
    </tr>`).join("") || `<tr><td colspan="6">No tasks yet.</td></tr>`;

  const volsBody = $("#volunteers-table tbody");
  volsBody.innerHTML = view.volunteers.map((v) => `
    <tr><td>${v.name}</td><td>${v.language}</td><td>${v.zone}</td><td>${v.status}</td></tr>
  `).join("");

  const escList = $("#escalations-list");
  escList.innerHTML = view.escalations.map((e) => `
    <li><strong>Task ${e.task_id}:</strong> ${e.brief.summary} — <em>${e.brief.recommended_action}</em></li>
  `).join("") || "<li>No escalations.</li>";

  const eventLog = $("#event-log");
  eventLog.innerHTML = view.event_log.slice().reverse().map((ev) => `
    <li>[${ev.kind}] ${ev.detail}</li>
  `).join("");
}

async function refreshSupervisorView() {
  const view = await api("/api/supervisor/view");
  renderSupervisorView(view);
}

$("#refresh-view").addEventListener("click", refreshSupervisorView);

$("#reset-shift").addEventListener("click", async () => {
  await api("/api/demo/reset", { method: "POST" });
  $("#demo-transcript").innerHTML = "";
  await refreshSupervisorView();
  await loadVolunteers();
});

$("#run-demo").addEventListener("click", async () => {
  const btn = $("#run-demo");
  btn.disabled = true;
  btn.textContent = "Running…";
  try {
    const { transcript } = await api("/api/demo/run_scenario", { method: "POST" });
    const container = $("#demo-transcript");
    container.innerHTML = transcript
      .filter((s) => s.step !== "final")
      .map((s) => `
        <div class="transcript-step">
          <h4>Step ${s.step} — ${s.actor}</h4>
          <p>${s.detail}</p>
          ${s.messages.map((m) => `<div class="msg">${m}</div>`).join("") || '<div class="msg">(no direct message)</div>'}
        </div>
      `).join("");
    const finalStep = transcript.find((s) => s.step === "final");
    if (finalStep) renderSupervisorView(finalStep.supervisor_view);
  } catch (err) {
    appendLog("#fan-log", String(err.message || err), undefined, true);
  } finally {
    btn.disabled = false;
    btn.textContent = "Run scripted demo";
  }
});

checkBackend();
loadVolunteers();
refreshSupervisorView();
