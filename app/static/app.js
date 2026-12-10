const state = {
  subscriptions: [],
  selectedId: null,
  briefings: [],
  selectedBriefingId: null,
  pollTimer: null,
};

const $ = (id) => document.getElementById(id);

function setMessage(text, isError = false) {
  const element = $("form-message");
  element.textContent = text;
  element.classList.toggle("error", isError);
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  if (response.status === 204) return null;
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail.map((item) => item.msg).join("; ")
      : data.detail || `Request failed (${response.status})`;
    throw new Error(detail);
  }
  return data;
}

function splitTags(value) {
  return [...new Set(value.split(/[,;\n]/).map((item) => item.trim()).filter(Boolean))];
}

function formatTime(value) {
  if (!value) return "Unknown time";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function clearPoll() {
  if (state.pollTimer) {
    clearTimeout(state.pollTimer);
    state.pollTimer = null;
  }
}

async function loadHealth() {
  try {
    const health = await api("/api/health");
    $("health").textContent = health.model_configured ? "Model ready" : "OPENAI_API_KEY required";
  } catch (error) {
    $("health").textContent = "API unavailable";
  }
}

async function loadSubscriptions(preferredId = null) {
  state.subscriptions = await api("/api/subscriptions");
  renderSubscriptions();
  const target = preferredId || state.selectedId || state.subscriptions[0]?.id || null;
  if (target) await selectSubscription(target);
  else resetForm();
}

function renderSubscriptions() {
  const container = $("subscription-list");
  container.replaceChildren();
  if (!state.subscriptions.length) {
    const empty = document.createElement("p");
    empty.className = "empty-state";
    empty.textContent = "No profiles yet.";
    container.append(empty);
    return;
  }
  for (const item of state.subscriptions) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = `subscription-item${item.id === state.selectedId ? " active" : ""}`;
    const title = document.createElement("strong");
    title.textContent = item.name;
    const meta = document.createElement("span");
    meta.textContent = `${item.daily_time} / ${item.timezone} / ${item.active ? "active" : "paused"}`;
    button.append(title, meta);
    button.addEventListener("click", () => selectSubscription(item.id));
    container.append(button);
  }
}

function fillForm(item) {
  $("subscription-id").value = item.id;
  $("name").value = item.name;
  $("email").value = item.email || "";
  $("daily-time").value = item.daily_time;
  $("timezone").value = item.timezone;
  $("delivery-channel").value = item.delivery_channel;
  $("webhook-url").value = item.webhook_url || "";
  $("topics").value = item.topics.join(", ");
  $("keywords").value = item.keywords.join(", ");
  $("active").checked = item.active;
}

function resetForm() {
  state.selectedId = null;
  state.briefings = [];
  state.selectedBriefingId = null;
  $("subscription-form").reset();
  $("subscription-id").value = "";
  $("daily-time").value = "08:00";
  $("timezone").value = "Asia/Shanghai";
  $("active").checked = true;
  $("editor-state").textContent = "Unsaved";
  $("run-now").disabled = true;
  $("delete-subscription").disabled = true;
  $("refresh-history").disabled = true;
  $("briefing-list").replaceChildren();
  $("briefing-detail").innerHTML = '<p class="empty-state">Select a saved briefing to inspect its content and tool trace.</p>';
  renderSubscriptions();
}

async function selectSubscription(id) {
  const item = state.subscriptions.find((subscription) => subscription.id === id);
  if (!item) return;
  state.selectedId = id;
  fillForm(item);
  renderSubscriptions();
  $("editor-state").textContent = "Saved";
  $("run-now").disabled = false;
  $("delete-subscription").disabled = false;
  $("refresh-history").disabled = false;
  setMessage("");
  await loadBriefings();
}

function formPayload() {
  return {
    name: $("name").value.trim(),
    email: $("email").value.trim() || null,
    topics: splitTags($("topics").value),
    keywords: splitTags($("keywords").value),
    daily_time: $("daily-time").value,
    timezone: $("timezone").value.trim(),
    delivery_channel: $("delivery-channel").value,
    webhook_url: $("webhook-url").value.trim() || null,
    active: $("active").checked,
  };
}

async function saveProfile(event) {
  event.preventDefault();
  const id = Number($("subscription-id").value || 0);
  const payload = formPayload();
  try {
    const saved = id
      ? await api(`/api/subscriptions/${id}`, { method: "PUT", body: JSON.stringify(payload) })
      : await api("/api/subscriptions", { method: "POST", body: JSON.stringify(payload) });
    setMessage(id ? "Profile updated." : "Profile created.");
    await loadSubscriptions(saved.id);
  } catch (error) {
    setMessage(error.message, true);
  }
}

async function runNow() {
  if (!state.selectedId) return;
  clearPoll();
  try {
    setMessage("Agent run queued...");
    await api(`/api/subscriptions/${state.selectedId}/run`, { method: "POST" });
    await loadBriefings();
    schedulePoll();
  } catch (error) {
    setMessage(error.message, true);
  }
}

async function deleteProfile() {
  if (!state.selectedId || !window.confirm("Delete this subscription and its briefing history?")) return;
  try {
    await api(`/api/subscriptions/${state.selectedId}`, { method: "DELETE" });
    state.selectedId = null;
    await loadSubscriptions();
  } catch (error) {
    setMessage(error.message, true);
  }
}

async function loadBriefings() {
  if (!state.selectedId) return;
  state.briefings = await api(`/api/subscriptions/${state.selectedId}/briefings?limit=30`);
  renderBriefings();
  const current = state.briefings.find((item) => item.id === state.selectedBriefingId);
  if (current) renderBriefing(current);
  else if (state.briefings.length) await openBriefing(state.briefings[0].id);
  else {
    $("briefing-detail").innerHTML = '<p class="empty-state">No briefings yet. Run the agent to create one.</p>';
  }
  const running = state.briefings.some((item) => item.status === "running");
  if (!running) clearPoll();
}

function renderBriefings() {
  const container = $("briefing-list");
  container.replaceChildren();
  if (!state.briefings.length) {
    const empty = document.createElement("p");
    empty.className = "empty-state";
    empty.textContent = "No runs yet.";
    container.append(empty);
    return;
  }
  for (const item of state.briefings) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = `briefing-item${item.id === state.selectedBriefingId ? " active" : ""}`;
    const title = document.createElement("strong");
    title.textContent = item.title || "Generating...";
    const meta = document.createElement("span");
    meta.className = `status-${item.status}`;
    meta.textContent = `${item.status} / ${formatTime(item.created_at)}`;
    button.append(title, meta);
    button.addEventListener("click", () => openBriefing(item.id));
    container.append(button);
  }
}

async function openBriefing(id) {
  try {
    const briefing = await api(`/api/briefings/${id}`);
    state.selectedBriefingId = id;
    renderBriefings();
    renderBriefing(briefing);
  } catch (error) {
    setMessage(error.message, true);
  }
}

function renderBriefing(item) {
  const root = $("briefing-detail");
  root.replaceChildren();
  const title = document.createElement("h3");
  title.textContent = item.title || "Generating...";
  const meta = document.createElement("p");
  meta.className = `briefing-meta status-${item.status}`;
  meta.textContent = `${item.status} / ${formatTime(item.created_at)}`;
  root.append(title, meta);

  if (item.status === "failed") {
    const error = document.createElement("p");
    error.className = "status-failed";
    error.textContent = item.error || "The run failed.";
    root.append(error);
  } else if (item.status === "completed") {
    if (item.summary) {
      const summary = document.createElement("p");
      summary.className = "summary-box";
      summary.textContent = item.summary;
      root.append(summary);
    }
    const markdown = document.createElement("pre");
    markdown.className = "markdown";
    markdown.textContent = item.content;
    root.append(markdown);
  } else {
    const running = document.createElement("p");
    running.className = "status-running";
    running.textContent = "The agent is selecting tools and building this briefing.";
    root.append(running);
  }

  if (item.sources?.length) {
    const sources = document.createElement("div");
    sources.className = "sources";
    const heading = document.createElement("strong");
    heading.textContent = "Sources";
    sources.append(heading);
    for (const source of item.sources) {
      if (!source.url) continue;
      const link = document.createElement("a");
      link.href = source.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = source.title || source.url;
      sources.append(link);
    }
    root.append(sources);
  }

  if (item.trace?.length) {
    const details = document.createElement("details");
    const summary = document.createElement("summary");
    summary.textContent = `Tool trace (${item.trace.length} calls)`;
    const trace = document.createElement("pre");
    trace.className = "trace";
    trace.textContent = JSON.stringify(item.trace, null, 2);
    details.append(summary, trace);
    root.append(details);
  }
}

function schedulePoll() {
  clearPoll();
  state.pollTimer = setTimeout(async () => {
    try {
      await loadBriefings();
      if (state.briefings.some((item) => item.status === "running")) schedulePoll();
    } catch (error) {
      setMessage(error.message, true);
    }
  }, 2500);
}

$("new-subscription").addEventListener("click", resetForm);
$("subscription-form").addEventListener("submit", saveProfile);
$("run-now").addEventListener("click", runNow);
$("delete-subscription").addEventListener("click", deleteProfile);
$("refresh-history").addEventListener("click", loadBriefings);

Promise.all([loadHealth(), loadSubscriptions()]).catch((error) => setMessage(error.message, true));
