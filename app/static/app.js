let tasks = [];
let categories = [];
let activeFilter = "all";
const NEW_CATEGORY_VALUE = "__new__";

const listEl = document.getElementById("list");
const emptyEl = document.getElementById("empty");
const dialog = document.getElementById("taskDialog");
const form = document.getElementById("taskForm");
const deleteBtn = document.getElementById("deleteBtn");
const typeSelect = document.getElementById("type");
const newCategoryRow = document.getElementById("newCategoryRow");
const newCategoryInput = document.getElementById("newCategoryInput");
const filtersEl = document.getElementById("filters");
const editOnlyFields = document.getElementById("editOnlyFields");
const fileInput = document.getElementById("fileInput");
const attachmentListEl = document.getElementById("attachmentList");
const folderPathInput = document.getElementById("folderPath");
const summarizeBtn = document.getElementById("summarizeBtn");
const summaryStatusEl = document.getElementById("summaryStatus");
const summaryTextEl = document.getElementById("summaryText");

const bulkDialog = document.getElementById("bulkDialog");
const bulkCsvInput = document.getElementById("bulkCsvInput");
const bulkCsvSubmit = document.getElementById("bulkCsvSubmit");
const bulkAiInput = document.getElementById("bulkAiInput");
const bulkAiSubmit = document.getElementById("bulkAiSubmit");
const bulkResultEl = document.getElementById("bulkResult");

function formatLabel(name) {
  return name
    .split("_")
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

const CATEGORY_ICONS = {
  meeting: "🗓️",
  hackathon: "💻",
  course_deadline: "📚",
  exam: "📝",
  interview: "🎤",
  other: "📌",
};

function categoryIcon(type) {
  return CATEGORY_ICONS[type] || "🔖";
}

// --- Toasts ----------------------------------------------------------------

const toastStackEl = document.getElementById("toastStack");

function animateCount(el, target) {
  if (target === 0) {
    el.textContent = "0";
    return;
  }
  const duration = 500;
  const start = performance.now();
  function tick(now) {
    const progress = Math.min(1, (now - start) / duration);
    const eased = 1 - Math.pow(1 - progress, 3);
    el.textContent = Math.round(eased * target);
    if (progress < 1) requestAnimationFrame(tick);
  }
  requestAnimationFrame(tick);
}

function showToast(message) {
  const toast = document.createElement("div");
  toast.className = "toast";
  toast.textContent = message;
  toastStackEl.appendChild(toast);
  setTimeout(() => {
    toast.classList.add("leaving");
    toast.addEventListener("animationend", () => toast.remove(), { once: true });
  }, 2200);
}

async function fetchCategories() {
  const res = await fetch("/api/categories");
  categories = await res.json();
  populateTypeSelect();
  populateFilters();
}

function populateTypeSelect(selected) {
  typeSelect.innerHTML = "";
  categories.forEach((c) => {
    const opt = document.createElement("option");
    opt.value = c;
    opt.textContent = formatLabel(c);
    typeSelect.appendChild(opt);
  });
  const addOpt = document.createElement("option");
  addOpt.value = NEW_CATEGORY_VALUE;
  addOpt.textContent = "+ Add new category…";
  typeSelect.appendChild(addOpt);
  if (selected && categories.includes(selected)) typeSelect.value = selected;
}

function populateFilters() {
  filtersEl.innerHTML = '<button class="chip active" data-filter="all">All</button>';
  categories.forEach((c) => {
    const btn = document.createElement("button");
    btn.className = "chip";
    btn.dataset.filter = c;
    btn.textContent = `${categoryIcon(c)} ${formatLabel(c)}`;
    filtersEl.appendChild(btn);
  });
  const current = filtersEl.querySelector(`[data-filter="${activeFilter}"]`);
  if (current) {
    filtersEl.querySelectorAll(".chip").forEach((c) => c.classList.remove("active"));
    current.classList.add("active");
  } else {
    activeFilter = "all";
  }
}

typeSelect.addEventListener("change", () => {
  const isNew = typeSelect.value === NEW_CATEGORY_VALUE;
  newCategoryRow.classList.toggle("hidden", !isNew);
  if (isNew) newCategoryInput.focus();
});

async function fetchTasks() {
  const res = await fetch("/api/tasks");
  tasks = await res.json();
  render();
}

// Shared time-remaining -> color-tier mapping, used by both the task list
// countdown badges and the dashboard liquid bars so the meaning of
// red/orange/yellow/green is consistent everywhere in the app.
//   danger:  overdue, or due within 2 hours  — act now
//   warn:    due within 24 hours             — today
//   caution: due within 3 days               — this week
//   ok:      more than 3 days out            — plenty of time
function urgencyTier(remainingMs) {
  if (remainingMs <= 2 * 3600 * 1000) return "danger";
  if (remainingMs <= 24 * 3600 * 1000) return "warn";
  if (remainingMs <= 3 * 24 * 3600 * 1000) return "caution";
  return "ok";
}

function fmtCountdown(dueIso) {
  const due = new Date(dueIso);
  const now = new Date();
  const ms = due - now;
  const abs = Math.abs(ms);
  const mins = Math.round(abs / 60000);
  const hours = Math.round(abs / 3600000);
  const days = Math.round(abs / 86400000);

  let text;
  if (mins < 60) text = `${mins}m`;
  else if (hours < 48) text = `${hours}h`;
  else text = `${days}d`;

  const cls = urgencyTier(ms);
  if (ms < 0) return { text: `${text} overdue`, cls };
  return { text: `in ${text}`, cls };
}

function groupTasks(items) {
  const groups = new Map();
  for (const t of items) {
    const key = t.type;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(t);
  }
  return groups;
}

function render() {
  const filtered = tasks.filter(
    (t) => t.status === "pending" && (activeFilter === "all" || t.type === activeFilter)
  );

  listEl.innerHTML = "";
  emptyEl.classList.toggle("hidden", filtered.length > 0);

  if (activeFilter === "all") {
    const groups = groupTasks(filtered);
    for (const [type, items] of groups) {
      const label = document.createElement("div");
      label.className = "group-label";
      label.textContent = `${categoryIcon(type)} ${formatLabel(type)}`;
      listEl.appendChild(label);
      items.forEach((t) => listEl.appendChild(renderCard(t)));
    }
  } else {
    filtered.forEach((t) => listEl.appendChild(renderCard(t)));
  }
}

function renderCard(t) {
  const { text, cls } = fmtCountdown(t.due_date);
  const card = document.createElement("div");
  card.className = `card ${cls === "ok" ? "" : cls}`;
  card.innerHTML = `
    <button class="card-check" type="button" aria-label="Mark done">✓</button>
    <span class="priority-dot priority-${t.priority}"></span>
    <div class="card-main">
      <div class="card-title">${escapeHtml(t.title)}${t.recurrence ? ` <span class="type-badge">↻ ${t.recurrence}</span>` : ""}</div>
      <div class="card-meta">
        <span class="type-badge">${categoryIcon(t.type)} ${formatLabel(t.type)}</span>
        <span>${new Date(t.due_date).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })}</span>
      </div>
    </div>
    <span class="countdown ${cls}">${text}</span>
    <button class="card-delete" type="button" aria-label="Delete task">✕</button>
  `;
  card.addEventListener("click", () => openEdit(t));
  card.querySelector(".card-check").addEventListener("click", async (e) => {
    e.stopPropagation();
    const btn = e.currentTarget;
    btn.classList.add("checked");
    setTimeout(() => card.classList.add("removing"), 150);
    setTimeout(async () => {
      await markDone(t.id);
      showToast(`✓ ${t.title} done${t.recurrence ? " — next one queued up" : ""}`);
    }, 400);
  });
  card.querySelector(".card-delete").addEventListener("click", async (e) => {
    e.stopPropagation();
    if (!confirm(`Delete "${t.title}"?`)) return;
    card.classList.add("removing");
    setTimeout(async () => {
      await deleteTask(t.id);
      showToast(`Deleted "${t.title}"`);
    }, 250);
  });
  return card;
}

async function markDone(id) {
  await fetch(`/api/tasks/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status: "done" }),
  });
  await fetchTasks();
}

async function deleteTask(id) {
  await fetch(`/api/tasks/${id}`, { method: "DELETE" });
  await fetchTasks();
}

function escapeHtml(s) {
  const div = document.createElement("div");
  div.textContent = s;
  return div.innerHTML;
}

function toLocalInputValue(iso) {
  const d = new Date(iso);
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function openNew() {
  form.reset();
  document.getElementById("taskId").value = "";
  document.getElementById("formTitle").textContent = "New task";
  deleteBtn.classList.add("hidden");
  newCategoryRow.classList.add("hidden");
  newCategoryInput.value = "";
  editOnlyFields.classList.add("hidden");
  populateTypeSelect();
  const now = new Date(Date.now() + 3600000);
  document.getElementById("due_date").value = toLocalInputValue(now);
  dialog.showModal();
}

async function openEdit(t) {
  document.getElementById("taskId").value = t.id;
  document.getElementById("title").value = t.title;
  populateTypeSelect(t.type);
  document.getElementById("priority").value = t.priority;
  document.getElementById("due_date").value = toLocalInputValue(t.due_date);
  document.getElementById("recurrence").value = t.recurrence || "";
  document.getElementById("notes").value = t.notes || "";
  document.getElementById("formTitle").textContent = "Edit task";
  deleteBtn.classList.remove("hidden");
  newCategoryRow.classList.add("hidden");
  newCategoryInput.value = "";

  editOnlyFields.classList.remove("hidden");
  folderPathInput.value = t.folder_path || "";
  summaryStatusEl.textContent = "";
  if (t.ai_summary) {
    summaryTextEl.textContent = t.ai_summary;
    summaryTextEl.classList.remove("hidden");
  } else {
    summaryTextEl.textContent = "";
    summaryTextEl.classList.add("hidden");
  }
  await renderAttachments(t.id);

  dialog.showModal();
}

async function renderAttachments(taskId) {
  const res = await fetch(`/api/tasks/${taskId}/attachments`);
  const attachments = await res.json();
  attachmentListEl.innerHTML = "";
  attachments.forEach((a) => {
    const row = document.createElement("div");
    row.className = "attachment-row";
    row.innerHTML = `
      <a href="/api/attachments/${a.id}/download" target="_blank" rel="noopener">${escapeHtml(a.filename)}</a>
      <button type="button" aria-label="Remove attachment">✕</button>
    `;
    row.querySelector("button").addEventListener("click", async () => {
      await fetch(`/api/attachments/${a.id}`, { method: "DELETE" });
      await renderAttachments(taskId);
    });
    attachmentListEl.appendChild(row);
  });
}

fileInput.addEventListener("change", async () => {
  const taskId = document.getElementById("taskId").value;
  if (!taskId || !fileInput.files.length) return;
  const formData = new FormData();
  formData.append("file", fileInput.files[0]);
  await fetch(`/api/tasks/${taskId}/attachments`, { method: "POST", body: formData });
  fileInput.value = "";
  await renderAttachments(taskId);
});

summarizeBtn.addEventListener("click", async () => {
  const taskId = document.getElementById("taskId").value;
  if (!taskId) return;
  summaryStatusEl.textContent = "Generating…";
  summarizeBtn.disabled = true;
  try {
    const res = await fetch(`/api/tasks/${taskId}/ai-summary`, { method: "POST" });
    const data = await res.json();
    if (!res.ok) {
      summaryStatusEl.textContent = data.detail || "Failed to generate summary.";
      return;
    }
    summaryTextEl.textContent = data.summary;
    summaryTextEl.classList.remove("hidden");
    summaryStatusEl.textContent = "Updated just now";
    await fetchTasks();
  } catch (err) {
    summaryStatusEl.textContent = "Something went wrong.";
  } finally {
    summarizeBtn.disabled = false;
  }
});

document.getElementById("addBtn").addEventListener("click", openNew);
document.getElementById("fab").addEventListener("click", openNew);
document.getElementById("cancelBtn").addEventListener("click", () => dialog.close());

filtersEl.addEventListener("click", (e) => {
  const btn = e.target.closest(".chip");
  if (!btn) return;
  document.querySelectorAll(".chip").forEach((c) => c.classList.remove("active"));
  btn.classList.add("active");
  activeFilter = btn.dataset.filter;
  render();
});

form.addEventListener("submit", async (e) => {
  const id = document.getElementById("taskId").value;
  let type = typeSelect.value;
  if (type === NEW_CATEGORY_VALUE) {
    type = newCategoryInput.value.trim();
    if (!type) {
      e.preventDefault();
      newCategoryInput.focus();
      return;
    }
  }

  const payload = {
    title: document.getElementById("title").value.trim(),
    type,
    priority: document.getElementById("priority").value,
    due_date: new Date(document.getElementById("due_date").value).toISOString(),
    recurrence: document.getElementById("recurrence").value || null,
    notes: document.getElementById("notes").value.trim() || null,
    folder_path: folderPathInput.value.trim() || null,
  };
  if (!payload.title) {
    e.preventDefault();
    return;
  }

  if (id) {
    await fetch(`/api/tasks/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    showToast(`Saved "${payload.title}"`);
  } else {
    await fetch("/api/tasks", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    showToast(`✨ Created "${payload.title}"`);
  }
  await fetchCategories();
  await fetchTasks();
});

deleteBtn.addEventListener("click", async () => {
  const id = document.getElementById("taskId").value;
  if (!id) return;
  if (!confirm("Delete this task?")) return;
  await deleteTask(id);
  dialog.close();
});

// --- Tabs --------------------------------------------------------------

const tasksView = document.getElementById("tasksView");
const dashboardView = document.getElementById("dashboardView");

document.querySelectorAll(".tab").forEach((tabBtn) => {
  tabBtn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
    tabBtn.classList.add("active");
    const isDashboard = tabBtn.dataset.tab === "dashboard";
    tasksView.classList.toggle("hidden", isDashboard);
    dashboardView.classList.toggle("hidden", !isDashboard);
    if (isDashboard) renderDashboard();
  });
});

// --- Dashboard: stats + liquid bars -------------------------------------

const statsRowEl = document.getElementById("statsRow");
const barsRowEl = document.getElementById("barsRow");
const barsEmptyEl = document.getElementById("barsEmpty");
const routinesListEl = document.getElementById("routinesList");
const routinesEmptyEl = document.getElementById("routinesEmpty");
const gpsBtn = document.getElementById("gpsBtn");
const locationStatusEl = document.getElementById("locationStatus");
const weatherLineEl = document.getElementById("weatherLine");
const todayRecommendationEl = document.getElementById("todayRecommendation");

async function renderToday() {
  todayRecommendationEl.textContent = "Loading today's recommendation…";
  weatherLineEl.textContent = "";
  try {
    const data = await fetch("/api/today").then((r) => r.json());
    todayRecommendationEl.textContent = data.recommendation;
    if (data.weather) {
      const w = data.weather;
      weatherLineEl.textContent =
        `${w.location}: ${w.condition}, ${Math.round(w.temp_c)}°C ` +
        `(H:${Math.round(w.high_c)}° L:${Math.round(w.low_c)}°), ${w.precip_chance}% chance of rain`;
    } else if (data.weather_error) {
      weatherLineEl.textContent = data.weather_error;
    } else {
      weatherLineEl.textContent = "Tap 📍 above to include weather in today's recommendation.";
    }
  } catch (err) {
    todayRecommendationEl.textContent = "Couldn't load today's recommendation.";
  }
}

async function refreshLocationStatus() {
  const loc = await fetch("/api/settings/location").then((r) => r.json());
  locationStatusEl.textContent = loc ? `📍 ${loc.lat.toFixed(2)}, ${loc.lon.toFixed(2)}` : "Location not set";
}

gpsBtn.addEventListener("click", () => {
  if (!navigator.geolocation) {
    weatherLineEl.textContent = "Your browser doesn't support location access.";
    return;
  }
  gpsBtn.classList.add("locating");
  gpsBtn.disabled = true;
  navigator.geolocation.getCurrentPosition(
    async (pos) => {
      await fetch("/api/settings/location", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ lat: pos.coords.latitude, lon: pos.coords.longitude }),
      });
      gpsBtn.classList.remove("locating");
      gpsBtn.disabled = false;
      await refreshLocationStatus();
      await renderToday();
      showToast("📍 Location saved");
    },
    (err) => {
      gpsBtn.classList.remove("locating");
      gpsBtn.disabled = false;
      const messages = {
        1: "Location permission denied — allow it in your browser settings to see weather.",
        2: "Couldn't determine your location right now.",
        3: "Location request timed out.",
      };
      weatherLineEl.textContent = messages[err.code] || "Couldn't get your location.";
    },
    { enableHighAccuracy: false, timeout: 10000 }
  );
});

async function renderDashboard() {
  const [stats, taskList] = await Promise.all([
    fetch("/api/stats").then((r) => r.json()),
    fetch("/api/tasks").then((r) => r.json()),
  ]);
  renderRoutines();
  renderToday();

  statsRowEl.innerHTML = "";
  const cards = [
    { value: stats.total_pending, label: "Pending" },
    { value: stats.overdue, label: "Overdue" },
    { value: stats.due_within_24h, label: "Due in 24h" },
    { value: stats.completed, label: "Completed" },
  ];
  cards.forEach((c) => {
    const div = document.createElement("div");
    div.className = "stat-card";
    div.innerHTML = `<div class="stat-value">0</div><div class="stat-label">${c.label}</div>`;
    statsRowEl.appendChild(div);
    animateCount(div.querySelector(".stat-value"), c.value);
  });

  const pending = taskList.filter((t) => t.status === "pending");
  barsEmptyEl.classList.toggle("hidden", pending.length > 0);
  barsRowEl.innerHTML = "";
  pending
    .slice()
    .sort((a, b) => new Date(a.due_date) - new Date(b.due_date))
    .forEach((t) => barsRowEl.appendChild(renderHpBar(t)));
}

async function renderRoutines() {
  const routines = await fetch("/api/routines").then((r) => r.json());
  routinesEmptyEl.classList.toggle("hidden", routines.length > 0);
  routinesListEl.innerHTML = "";
  routines.forEach((r) => routinesListEl.appendChild(renderRoutineCard(r)));
}

function renderRoutineCard(r) {
  const card = document.createElement("div");
  card.className = "routine-card";
  const streakText = r.current_streak > 0 ? `🔥 ${r.current_streak}` : "—";
  const canComplete = Boolean(r.next_task_id);
  card.innerHTML = `
    <span class="routine-icon">${categoryIcon(r.type)}</span>
    <div class="routine-main">
      <div class="routine-title">${escapeHtml(r.title)}</div>
      <div class="routine-meta">${formatLabel(r.recurrence)} · ${Math.round(r.completion_rate * 100)}% completion · best ${r.longest_streak}</div>
    </div>
    <span class="routine-streak">${streakText}</span>
    <button class="routine-done-btn" type="button" ${canComplete ? "" : "disabled"}>Done today</button>
  `;
  const btn = card.querySelector(".routine-done-btn");
  btn.addEventListener("click", async () => {
    if (!canComplete) return;
    btn.disabled = true;
    await markDone(r.next_task_id);
    showToast(`🔥 ${r.title} streak now ${r.current_streak + 1}`);
    await renderRoutines();
    if (!dashboardView.classList.contains("hidden")) await renderDashboard();
  });
  return card;
}

// The bar's fill is normalized against this fixed window rather than each
// task's own created_at→due_date span. Using each task's own span meant a
// task due in 1 hour and one due in 3 months could both show "100%" right
// after creation, contradicting the (absolute) urgency color — confusing.
// A shared window makes fill % and color always tell the same story.
const HP_WINDOW_MS = 7 * 24 * 3600 * 1000;

function renderHpBar(t) {
  const due = new Date(t.due_date).getTime();
  const now = Date.now();
  const remaining = due - now;

  const tier = urgencyTier(remaining);
  const cls = tier === "ok" ? "" : tier;

  let pct = Math.max(0, Math.min(1, remaining / HP_WINDOW_MS));
  // Keep a thin visible sliver for anything still pending, rather than a
  // literal 0px fill that reads as an empty/broken tube.
  if (remaining > 0) pct = Math.max(pct, 0.04);

  const item = document.createElement("div");
  item.className = `hp-item ${remaining <= 0 ? "overdue" : ""}`;
  item.innerHTML = `
    <div class="hp-tube">
      <div class="hp-fill ${cls}" style="height: ${Math.round(pct * 100)}%"></div>
    </div>
    <div class="hp-pct">${remaining <= 0 ? "overdue" : Math.round(pct * 100) + "%"}</div>
    <div class="hp-title">${escapeHtml(t.title)}</div>
  `;
  item.addEventListener("click", () => openEdit(t));
  return item;
}

// --- Dashboard: AI chat --------------------------------------------------

const chatLogEl = document.getElementById("chatLog");
const chatForm = document.getElementById("chatForm");
const chatInput = document.getElementById("chatInput");
let chatGreeted = false;

function addChatMsg(role, text) {
  const div = document.createElement("div");
  div.className = `chat-msg ${role}`;
  div.textContent = text;
  chatLogEl.appendChild(div);
  chatLogEl.scrollTop = chatLogEl.scrollHeight;
}

chatForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const message = chatInput.value.trim();
  if (!message) return;
  addChatMsg("user", message);
  chatInput.value = "";
  try {
    const res = await fetch("/api/ai/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message }),
    });
    const data = await res.json();
    if (!res.ok) {
      addChatMsg("system", data.detail || "AI isn't available right now.");
      return;
    }
    addChatMsg("ai", data.reply);
  } catch (err) {
    addChatMsg("system", "Something went wrong reaching the AI.");
  }
});

// --- Bulk add ------------------------------------------------------------

document.getElementById("bulkAddBtn").addEventListener("click", () => {
  bulkResultEl.classList.add("hidden");
  bulkResultEl.innerHTML = "";
  bulkCsvInput.value = "";
  bulkAiInput.value = "";
  bulkDialog.showModal();
});
document.getElementById("bulkCloseBtn").addEventListener("click", () => bulkDialog.close());

document.querySelectorAll("[data-bulktab]").forEach((tabBtn) => {
  tabBtn.addEventListener("click", () => {
    document.querySelectorAll("[data-bulktab]").forEach((t) => t.classList.remove("active"));
    tabBtn.classList.add("active");
    const isAi = tabBtn.dataset.bulktab === "ai";
    document.getElementById("bulkCsvPanel").classList.toggle("hidden", isAi);
    document.getElementById("bulkAiPanel").classList.toggle("hidden", !isAi);
  });
});

function renderBulkResult(data) {
  bulkResultEl.classList.remove("hidden");
  const summary = `${data.created_count} task${data.created_count === 1 ? "" : "s"} created` +
    (data.error_count ? `, ${data.error_count} skipped` : "");
  let html = `<div class="result-summary">${escapeHtml(summary)}</div>`;
  if (data.errors && data.errors.length) {
    html += "<ul>" + data.errors.map((e) => `<li>Row ${e.row}: ${escapeHtml(e.reason)}</li>`).join("") + "</ul>";
  }
  bulkResultEl.innerHTML = html;
  if (data.created_count > 0) showToast(`🎉 ${summary}`);
}

function renderBulkError(message) {
  bulkResultEl.classList.remove("hidden");
  bulkResultEl.innerHTML = `<div class="result-summary">${escapeHtml(message)}</div>`;
}

bulkCsvSubmit.addEventListener("click", async () => {
  if (!bulkCsvInput.files.length) {
    renderBulkError("Choose a CSV file first.");
    return;
  }
  const formData = new FormData();
  formData.append("file", bulkCsvInput.files[0]);
  bulkCsvSubmit.disabled = true;
  try {
    const res = await fetch("/api/tasks/bulk-csv", { method: "POST", body: formData });
    const data = await res.json();
    if (!res.ok) {
      renderBulkError(data.detail || "Upload failed.");
      return;
    }
    renderBulkResult(data);
    await fetchCategories();
    await fetchTasks();
  } catch (err) {
    renderBulkError("Something went wrong uploading the file.");
  } finally {
    bulkCsvSubmit.disabled = false;
  }
});

bulkAiSubmit.addEventListener("click", async () => {
  const prompt = bulkAiInput.value.trim();
  if (!prompt) {
    renderBulkError("Describe the tasks you want to create first.");
    return;
  }
  bulkAiSubmit.disabled = true;
  bulkResultEl.classList.remove("hidden");
  bulkResultEl.innerHTML = '<div class="result-summary">Thinking…</div>';
  try {
    const res = await fetch("/api/tasks/bulk-from-prompt", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prompt, local_now: new Date().toString() }),
    });
    const data = await res.json();
    if (!res.ok) {
      renderBulkError(data.detail || "Couldn't generate tasks from that description.");
      return;
    }
    renderBulkResult(data);
    await fetchCategories();
    await fetchTasks();
  } catch (err) {
    renderBulkError("Something went wrong reaching the AI.");
  } finally {
    bulkAiSubmit.disabled = false;
  }
});

(async function init() {
  await fetchCategories();
  await fetchTasks();
  await refreshLocationStatus();
  await renderDashboard();
  const status = await fetch("/api/ai/status").then((r) => r.json());
  if (!status.enabled && !chatGreeted) {
    chatGreeted = true;
    addChatMsg("system", status.message);
  }
})();
setInterval(() => render(), 60000);
