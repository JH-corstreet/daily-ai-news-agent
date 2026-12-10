const state = {
  subscriptions: [],
  selectedId: null,
  briefings: [],
  selectedBriefingId: null,
  pollTimer: null,
  modelConfigured: null,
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
      : data.detail || window.i18n.t("requestFailed", { status: response.status });
    throw new Error(detail);
  }
  return data;
}

function splitTags(value) {
  return [...new Set(value.split(/[,;\n]/).map((item) => item.trim()).filter(Boolean))];
}

function formatTime(value) {
  if (!value) return window.i18n.t("unknownTime");
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleString(window.i18n.getLanguage() === "zh" ? "zh-CN" : "en-US");
}

function emptyState(key) {
  const element = document.createElement("p");
  element.className = "empty-state";
  element.textContent = window.i18n.t(key);
  return element;
}

function displayTitle(item) {
  if (!item.title || item.title === "Generating briefing...") return window.i18n.t("generating");
  return item.title;
}

function resetEmptyDetail() {
  $("briefing-detail").replaceChildren(emptyState("selectBriefing"));
}

function clearPoll() {
  if (state.pollTimer) {
    clearTimeout(state.pollTimer);
    state.pollTimer = null;
  }
}

function updateHealth() {
  const element = $("health");
  if (state.modelConfigured === true) {
    element.dataset.i18n = "healthConfigured";
    element.textContent = window.i18n.t("healthConfigured");
  } else if (state.modelConfigured === false) {
    element.dataset.i18n = "healthNeedsKey";
    element.textContent = window.i18n.t("healthNeedsKey");
  } else {
    element.dataset.i18n = "healthUnavailable";
    element.textContent = window.i18n.t("healthUnavailable");
  }
}

async function loadHealth() {
  try {
    const health = await api("/api/health");
    state.modelConfigured = health.model_configured;
    updateHealth();
  } catch (error) {
    state.modelConfigured = null;
    updateHealth();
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
    container.append(emptyState("noProfiles"));
    return;
  }
  for (const item of state.subscriptions) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = `subscription-item${item.id === state.selectedId ? " active" : ""}`;
    const title = document.createElement("strong");
    title.textContent = item.name;
    const meta = document.createElement("span");
    const stateLabel = item.active ? window.i18n.t("active") : window.i18n.t("paused");
    meta.textContent = `${item.daily_time} / ${item.timezone} / ${stateLabel}`;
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

function setEditorState(key) {
  const element = $("editor-state");
  element.dataset.i18n = key;
  element.textContent = window.i18n.t(key);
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
  setEditorState("unsaved");
  $("run-now").disabled = true;
  $("delete-subscription").disabled = true;
  $("refresh-history").disabled = true;
  $("briefing-list").replaceChildren();
  resetEmptyDetail();
  renderSubscriptions();
}

async function selectSubscription(id) {
  const item = state.subscriptions.find((subscription) => subscription.id === id);
  if (!item) return;
  state.selectedId = id;
  fillForm(item);
  renderSubscriptions();
  setEditorState("saved");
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
    setMessage(window.i18n.t(id ? "profileUpdated" : "profileCreated"));
    await loadSubscriptions(saved.id);
  } catch (error) {
    setMessage(window.i18n.localizeError(error), true);
  }
}

async function runNow() {
  if (!state.selectedId) return;
  clearPoll();
  try {
    setMessage(window.i18n.t("runQueued"));
    await api(`/api/subscriptions/${state.selectedId}/run`, { method: "POST" });
    await loadBriefings();
    schedulePoll();
  } catch (error) {
    setMessage(window.i18n.localizeError(error), true);
  }
}

async function deleteProfile() {
  if (!state.selectedId || !window.confirm(window.i18n.t("confirmDelete"))) return;
  try {
    await api(`/api/subscriptions/${state.selectedId}`, { method: "DELETE" });
    state.selectedId = null;
    await loadSubscriptions();
  } catch (error) {
    setMessage(window.i18n.localizeError(error), true);
  }
}

async function loadBriefings() {
  if (!state.selectedId) return;
  state.briefings = await api(`/api/subscriptions/${state.selectedId}/briefings?limit=30`);
  renderBriefings();
  const current = state.briefings.find((item) => item.id === state.selectedBriefingId);
  if (current) renderBriefing(current);
  else if (state.briefings.length) await openBriefing(state.briefings[0].id);
  else resetEmptyDetail();
  const running = state.briefings.some((item) => ["running", "saved"].includes(item.status));
  if (!running) clearPoll();
}

function renderBriefings() {
  const container = $("briefing-list");
  container.replaceChildren();
  if (!state.briefings.length) {
    container.append(emptyState("noRuns"));
    return;
  }
  for (const item of state.briefings) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = `briefing-item${item.id === state.selectedBriefingId ? " active" : ""}`;
    const title = document.createElement("strong");
    title.textContent = displayTitle(item);
    const meta = document.createElement("span");
    meta.className = `status-${item.status}`;
    meta.textContent = `${window.i18n.statusLabel(item.status)} / ${formatTime(item.created_at)}`;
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
    setMessage(window.i18n.localizeError(error), true);
  }
}

function renderBriefing(item) {
  const root = $("briefing-detail");
  root.replaceChildren();
  const title = document.createElement("h3");
  title.textContent = displayTitle(item);
  const meta = document.createElement("p");
  meta.className = `briefing-meta status-${item.status}`;
  meta.textContent = `${window.i18n.statusLabel(item.status)} / ${formatTime(item.created_at)}`;
  root.append(title, meta);

  if (item.status === "failed") {
    const error = document.createElement("p");
    error.className = "status-failed";
    error.textContent = item.error
      ? window.i18n.localizeError(new Error(item.error))
      : window.i18n.t("runFailed");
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
    running.textContent = window.i18n.t(item.status === "saved" ? "savingText" : "runningText");
    root.append(running);
  }

  if (item.sources?.length) {
    const sources = document.createElement("div");
    sources.className = "sources";
    const heading = document.createElement("strong");
    heading.textContent = window.i18n.t("sources");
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
    summary.textContent = window.i18n.t("toolTrace", { count: item.trace.length });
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
      setMessage(window.i18n.localizeError(error), true);
    }
  }, 2500);
}

window.addEventListener("languagechange", () => {
  updateHealth();
  renderSubscriptions();
  renderBriefings();
  const current = state.briefings.find((item) => item.id === state.selectedBriefingId);
  if (current) renderBriefing(current);
  else if (!state.briefings.length) resetEmptyDetail();
});

$("new-subscription").addEventListener("click", resetForm);
$("subscription-form").addEventListener("submit", saveProfile);
$("run-now").addEventListener("click", runNow);
$("delete-subscription").addEventListener("click", deleteProfile);
$("refresh-history").addEventListener("click", loadBriefings);

Promise.all([loadHealth(), loadSubscriptions()]).catch((error) =>
  setMessage(window.i18n.localizeError(error), true),
);
