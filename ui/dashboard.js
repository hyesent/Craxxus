/* ============================================================
   Craxxus dashboard — hash router + page renderers
   ============================================================ */

const API = "";
const contentEl = document.getElementById("dash-content");
const crumbsEl = document.getElementById("dash-crumbs");
const actionsEl = document.getElementById("dash-actions");
const statusDot = document.getElementById("dash-status-dot");
const statusText = document.getElementById("dash-status-text");

/* ============================================================
   utils
   ============================================================ */

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

function icon(id, cls = "icon") {
  return `<svg class="${cls}"><use href="#${id}"/></svg>`;
}

function escapeHtml(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

function formatBytes(n) {
  if (!n && n !== 0) return "";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  if (n < 1024 * 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`;
  return `${(n / 1024 / 1024 / 1024).toFixed(2)} GB`;
}

function formatTime(ts) {
  if (!ts) return "";
  const d = new Date(ts * 1000);
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function formatDateTime(ts) {
  if (!ts) return "";
  const d = new Date(ts * 1000);
  return d.toLocaleString([], {
    year: "numeric", month: "short", day: "numeric",
    hour: "2-digit", minute: "2-digit",
  });
}

function relativeTime(ts) {
  if (!ts) return "";
  const secs = Math.floor(Date.now() / 1000 - ts);
  if (secs < 60) return "just now";
  if (secs < 3600) return `${Math.floor(secs / 60)}m ago`;
  if (secs < 86400) return `${Math.floor(secs / 3600)}h ago`;
  if (secs < 604800) return `${Math.floor(secs / 86400)}d ago`;
  return new Date(ts * 1000).toLocaleDateString();
}

async function api(path, opts) {
  const res = await fetch(`${API}${path}`, opts);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

function toast(msg) {
  const el = document.createElement("div");
  el.className = "dash-toast";
  el.textContent = msg;
  document.body.appendChild(el);
  setTimeout(() => el.remove(), 2400);
}

/* ============================================================
   shared renders
   ============================================================ */

function renderLoading() {
  contentEl.innerHTML = `
    <div class="dash-loading">
      ${icon("d-loading", "icon spin")}
      <span>loading…</span>
    </div>`;
}

function renderEmpty(title, sub, iconId = "d-file-type-file") {
  contentEl.innerHTML = `
    <div class="dash-empty">
      ${icon(iconId, "icon empty-icon")}
      <div class="empty-title">${escapeHtml(title)}</div>
      <div class="empty-sub">${escapeHtml(sub || "")}</div>
    </div>`;
}

function renderPageHeader(title, sub) {
  return `
    <div class="dash-page-head">
      <h1 class="dash-page-title">${escapeHtml(title)}</h1>
      ${sub ? `<p class="dash-page-sub">${escapeHtml(sub)}</p>` : ""}
    </div>`;
}

function setCrumbs(parts) {
  crumbsEl.innerHTML = parts
    .map((p, i) => {
      const isLast = i === parts.length - 1;
      if (isLast) return `<span class="crumb-current">${escapeHtml(p.label)}</span>`;
      const href = p.href || "#/";
      return `<a href="${href}">${escapeHtml(p.label)}</a>
              <span class="crumb-sep">/</span>`;
    })
    .join("");
}

function setActions(actions) {
  actionsEl.innerHTML = "";
  for (const a of actions) {
    const el = document.createElement(a.href ? "a" : "button");
    if (a.href) el.href = a.href;
    else el.type = "button";
    el.innerHTML = `${icon(a.icon || "d-refresh")}<span>${escapeHtml(a.label)}</span>`;
    if (a.onClick) el.addEventListener("click", a.onClick);
    actionsEl.appendChild(el);
  }
}

function statusIcon(status) {
  if (status === "completed") return "d-check-circle";
  if (status === "failed") return "d-x-circle";
  if (status === "cancelled") return "d-clock";
  return "d-loading";
}

function statusClass(status) {
  if (status === "completed") return "ok";
  if (status === "failed") return "fail";
  if (status === "cancelled") return "warn";
  return "";
}

/* ============================================================
   OVERVIEW
   ============================================================ */

async function pageOverview() {
  renderLoading();
  setCrumbs([{ label: "Overview" }]);
  setActions([
    { label: "Refresh", icon: "d-refresh", onClick: () => renderRoute(true) },
  ]);

  let data;
  try {
    data = await api("/api/overview");
  } catch (e) {
    renderEmpty("Failed to load", String(e), "d-error");
    return;
  }

  let recentRuns = [];
  try {
    const runsData = await api("/api/runs?limit=5");
    recentRuns = runsData.runs || [];
  } catch {}

  const act = data.activity_7d || {};

  let context = {};
  try { context = await api("/api/dashboard/context"); } catch {}

  contentEl.innerHTML = `
    ${renderPageHeader("Overview", "Everything Craxxus has been up to.")}
    ${renderDashboardContext(context)}

    <div class="dash-cards">
      ${card("Chats", data.chats || 0, "conversations")}
      ${card("Files", data.files || 0, formatBytes(data.file_bytes || 0))}
      ${card("Tools", data.tools || 0, "available")}
      ${card("Memory", (data.memory || {}).count || 0, "indexed chunks")}
      ${card("Runs (7d)", act.runs || 0, "turns")}
      ${card("Tool calls (7d)", act.tool_calls || 0, "invocations")}
      ${card("Errors (7d)", act.errors || 0, "failures")}
      ${card("Artifacts", (data.artifacts || {}).count || 0, formatBytes((data.artifacts || {}).total_bytes || 0))}
    </div>

    <div class="dash-section">
      <div class="dash-section-title">
        <span>Recent runs</span>
        <a class="link" href="#/runs">View all</a>
      </div>
      <div id="recent-runs"></div>
    </div>

    <div class="dash-section">
      <div class="dash-section-title"><span>Status</span></div>
      <div class="dash-cards">
        ${card("Model", data.model || "—", "active")}
        ${card("Routing", data.smart_routing ? "Smart" : "All tools", "per turn")}
      </div>
    </div>
  `;

  const recentEl = document.getElementById("recent-runs");
  if (!recentRuns.length) {
    recentEl.innerHTML = `
      <div class="dash-empty" style="padding:30px">
        <div class="empty-title">No runs yet</div>
        <div class="empty-sub">Start a chat and every turn will show up here.</div>
      </div>`;
  } else {
    for (const r of recentRuns) recentEl.appendChild(runRow(r));
  }
  bindWeatherLocationControls();
}

async function bindWeatherLocationControls() {
  const form = document.getElementById("weather-location-form");
  const input = document.getElementById("weather-location-input");
  const autoBtn = document.getElementById("weather-location-auto");
  const resetBtn = document.getElementById("weather-location-reset");
  const status = document.getElementById("weather-location-status");
  if (!form || !input || !autoBtn || !resetBtn) return;

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const value = input.value.trim();
    if (!value) return;
    status.textContent = "Finding location…";
    try {
      const res = await api("/api/weather/location/manual", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ location: value }),
      });
      if (!res.ok) throw new Error(res.error || "Location not found");
      localStorage.setItem("craxxus_weather_location_attempted", "1");
      status.textContent = `Using ${res.name}${res.country ? ", " + res.country : ""}`;
      await renderRoute(true);
    } catch (err) {
      status.textContent = String(err.message || err);
    }
  });

  autoBtn.addEventListener("click", () => detectWeatherLocation(true));
  resetBtn.addEventListener("click", async () => {
    try {
      await api("/api/weather/location/reset", { method: "POST" });
      localStorage.removeItem("craxxus_weather_location_attempted");
      status.textContent = "Using configured default; trying auto-detection…";
      await detectWeatherLocation(true);
    } catch (err) {
      status.textContent = String(err.message || err);
    }
  });
}

async function detectWeatherLocation(force = false) {
  const status = document.getElementById("weather-location-status");
  if (!navigator.geolocation) {
    if (status) status.textContent = "Browser location is unavailable; using the configured city.";
    return false;
  }
  if (!force && localStorage.getItem("craxxus_weather_location_attempted") === "1") return false;
  localStorage.setItem("craxxus_weather_location_attempted", "1");
  if (status) status.textContent = "Requesting approximate location permission…";
  return new Promise((resolve) => {
    navigator.geolocation.getCurrentPosition(async (pos) => {
      try {
        const res = await api("/api/weather/location/auto", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ latitude: pos.coords.latitude, longitude: pos.coords.longitude }),
        });
        if (!res.ok) throw new Error(res.error || "Auto-detection failed");
        if (status) status.textContent = `Auto: ${res.name}${res.country ? ", " + res.country : ""}`;
        await renderRoute(true);
        resolve(true);
      } catch (err) {
        if (status) status.textContent = "Auto-detection failed; using the configured city.";
        resolve(false);
      }
    }, () => {
      if (status) status.textContent = "Location permission unavailable; using the configured city.";
      resolve(false);
    }, { enableHighAccuracy: false, timeout: 8000, maximumAge: 15 * 60 * 1000 });
  });
}

function renderDashboardContext(ctx) {
  const w = ctx.weather || {};
  const cur = w.current || {};
  const today = (w.daily || [])[0] || {};
  const sys = ctx.system || {};
  const net = ctx.network || {};
  const interfaces = Object.entries(net.interfaces || {});
  const events = (ctx.calendar || {}).events || [];
  const timers = (ctx.timers || {}).timers || [];
  const esc = escapeHtml;

  const eventRows = events.length ? events.map(e => `
    <div class="context-list-row">
      <span class="context-list-main">${esc(e.SUMMARY || "Untitled event")}</span>
      <span class="context-list-meta">${esc(formatCalendarStamp(e.DTSTART))}</span>
    </div>`).join("") : `<div class="context-empty">No calendar events found.</div>`;
  const timerRows = timers.length ? timers.slice(0, 5).map(t => `
    <div class="context-list-row">
      <span class="context-list-main">${esc(t.message || "Timer")}</span>
      <span class="context-list-meta">${esc(new Date((t.fire_at || 0) * 1000).toLocaleString([], {hour:"2-digit", minute:"2-digit"}))}</span>
    </div>`).join("") : `<div class="context-empty">No pending timers.</div>`;
  const netRows = interfaces.length ? interfaces.slice(0, 6).map(([name, v]) => `
    <div class="context-list-row">
      <span class="context-list-main"><span class="net-dot ${v.up ? "up" : "down"}"></span>${esc(name)}</span>
      <span class="context-list-meta">${esc((v.ipv4 || []).slice(0,2).join(", ") || "No IPv4")}</span>
    </div>`).join("") : `<div class="context-empty">Network information unavailable.</div>`;

  return `
    <div class="dashboard-context-grid">
      <section class="context-panel weather-panel">
        <div class="context-panel-head"><span>Weather</span><span class="context-source">${esc(w.source || "Open-Meteo")}</span></div>
        <div class="weather-location-row">
          <strong>${esc(w.location?.name || "Configured location")}</strong>
          <span class="context-muted">${esc(w.location?.country || "")}</span>
        </div>
        <form id="weather-location-form" class="weather-location-form">
          <input id="weather-location-input" type="text" placeholder="City or place" value="${esc(w.location?.name || "")}" autocomplete="off">
          <button type="submit">Set</button>
          <button type="button" id="weather-location-auto">Auto</button>
          <button type="button" id="weather-location-reset" title="Return to configured default">Reset</button>
        </form>
        <div id="weather-location-status" class="context-muted weather-location-status">${esc(w.location?.mode === "auto" ? "Auto-detected" : w.location?.mode === "manual" ? "Manual location" : "Configured default")}</div>
        <div class="weather-main">
          <div><span class="weather-big">${cur.temperature_c != null ? Math.round(cur.temperature_c) + "°" : "—"}</span><span class="weather-unit">C</span></div>
          <div><strong>${esc(cur.condition || "Unavailable")}</strong><div class="context-muted">Feels like ${cur.feels_like_c != null ? Math.round(cur.feels_like_c) + "°C" : "—"}</div></div>
        </div>
        <div class="weather-metrics">
          <span>💧 ${cur.humidity_percent ?? "—"}%</span><span>💨 ${cur.wind_kmh != null ? Math.round(cur.wind_kmh) : "—"} km/h</span><span>🌧️ ${today.precipitation_probability ?? "—"}% rain</span>
        </div>
        <div class="weather-range">Today ${today.low_c ?? "—"}° / ${today.high_c ?? "—"}° · ${esc(today.condition || "—")}</div>
        <div class="clothing-suggestion"><span class="clothing-label">👕 Clothing</span><span>${esc(w.clothing_suggestion || "No suggestion available yet.")}</span></div>
      </section>

      <section class="context-panel">
        <div class="context-panel-head"><span>System</span><span class="context-source">Live</span></div>
        <div class="mini-metric-grid">
          ${miniMetric("CPU", sys.cpu_percent != null ? Math.round(sys.cpu_percent) + "%" : "—")}
          ${miniMetric("Memory", sys.memory_percent != null ? Math.round(sys.memory_percent) + "%" : "—")}
          ${miniMetric("Disk", sys.disk_percent != null ? Math.round(sys.disk_percent) + "%" : "—")}
          ${miniMetric("Battery", sys.battery_percent != null ? Math.round(sys.battery_percent) + "%" : "—")}
        </div>
      </section>

      <section class="context-panel">
        <div class="context-panel-head"><span>Network</span><span class="context-source">Live</span></div>
        <div class="context-list">${netRows}</div>
      </section>

      <section class="context-panel">
        <div class="context-panel-head"><span>Schedule</span><span class="context-source">Upcoming</span></div>
        <div class="context-list">${eventRows}${timerRows}</div>
      </section>
    </div>`;
}

function miniMetric(label, value) {
  return `<div class="mini-metric"><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`;
}

function formatCalendarStamp(value) {
  if (!value) return "";
  const m = String(value).match(/^(\d{4})(\d{2})(\d{2})T?(\d{2})?(\d{2})?/);
  if (!m) return value;
  const d = new Date(Date.UTC(Number(m[1]), Number(m[2])-1, Number(m[3]), Number(m[4] || 0), Number(m[5] || 0)));
  return d.toLocaleString([], {month:"short", day:"numeric", hour:"2-digit", minute:"2-digit"});
}

function card(label, value, sub) {
  return `
    <div class="dash-card">
      <div class="card-head">
        <span class="card-label">${escapeHtml(label)}</span>
        <span class="card-value">${escapeHtml(String(value))}</span>
      </div>
      <div class="card-sub">${escapeHtml(sub || "")}</div>
    </div>`;
}

function runRow(r) {
  const el = document.createElement("a");
  el.className = "dash-row run-row";
  el.href = `#/runs/${encodeURIComponent(r.run_id)}`;
  el.innerHTML = `
    <span class="row-status ${statusClass(r.status)}">
      ${icon(statusIcon(r.status), "icon status-icon")}
    </span>
    <span class="row-label">${escapeHtml(r.label || "(empty)")}</span>
    <span class="row-meta">
      <span class="meta-tools">${r.tool_count || 0} tools</span>
      <span class="meta-duration">${(r.duration || 0).toFixed(1)}s</span>
      <span class="meta-time">${relativeTime(r.ts)}</span>
    </span>
    <span class="row-chevron">${icon("d-chevron-right")}</span>
  `;
  return el;
}

/* ============================================================
   RUNS LIST
   ============================================================ */

async function pageRuns() {
  renderLoading();
  setCrumbs([{ label: "Runs" }]);
  setActions([
    { label: "Refresh", icon: "d-refresh", onClick: () => renderRoute(true) },
    { label: "Clear old…", icon: "d-trash", onClick: async () => {
      const days = prompt("Delete runs older than how many days? (0 = all)", "30");
      if (days === null) return;
      const n = parseInt(days, 10);
      if (isNaN(n) || n < 0) return;
      if (!confirm(`Delete runs older than ${n === 0 ? "all" : n + " days"}?`)) return;
      await api("/api/runs/clear", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ older_than_days: n }),
      });
      toast("Runs cleared");
      renderRoute(true);
    }},
  ]);

  let data;
  try {
    data = await api("/api/runs?limit=200");
  } catch (e) {
    renderEmpty("Failed to load runs", String(e), "d-error");
    return;
  }

  const runs = data.runs || [];
  if (!runs.length) {
    contentEl.innerHTML = renderPageHeader("Runs", "");
    contentEl.innerHTML += `
      <div class="dash-empty">
        ${icon("d-runs", "icon empty-icon")}
        <div class="empty-title">No runs yet</div>
        <div class="empty-sub">Every turn Craxxus takes will appear here.</div>
      </div>`;
    return;
  }

  contentEl.innerHTML = renderPageHeader("Runs", `${runs.length} recorded`);
  const list = document.createElement("div");
  for (const r of runs) list.appendChild(runRow(r));
  contentEl.appendChild(list);
}

/* ============================================================
   RUN INSPECTOR
   ============================================================ */

async function pageRunDetail(runId) {
  renderLoading();
  setCrumbs([
    { label: "Runs", href: "#/runs" },
    { label: runId },
  ]);

  let run;
  try {
    run = await api(`/api/runs/${encodeURIComponent(runId)}`);
  } catch (e) {
    renderEmpty("Run not found", String(e), "d-error");
    return;
  }
  if (!run.ok) {
    renderEmpty("Run not found", run.error || "", "d-error");
    return;
  }

  setActions([
    { label: "Back", icon: "d-back", onClick: () => location.hash = "#/runs" },
    { label: "Delete", icon: "d-trash", onClick: async () => {
      if (!confirm("Delete this run?")) return;
      await fetch(`${API}/api/runs/${encodeURIComponent(runId)}`, { method: "DELETE" });
      toast("Run deleted");
      location.hash = "#/runs";
    }},
  ]);

  const events = run.events || [];
  const toolCalls = run.tool_calls || [];
  const errors = run.errors || [];
  const files = run.files || [];

  contentEl.innerHTML = `
    ${renderPageHeader(run.label || runId, "")}
    <div class="dash-cards" style="grid-template-columns: repeat(auto-fill, minmax(160px, 1fr))">
      ${card("Status", run.status, "")}
      ${card("Duration", `${(run.duration || 0).toFixed(1)}s`, "")}
      ${card("Tool calls", toolCalls.length, "")}
      ${card("Errors", errors.length, "")}
      ${card("Events", events.length, "")}
      ${card("Started", formatTime(run.started_at), "")}
    </div>

    <div class="run-tabs" id="run-tabs">
      <button class="run-tab active" data-tab="timeline">Timeline</button>
      <button class="run-tab" data-tab="tools">Tool Calls</button>
      <button class="run-tab" data-tab="events">Events</button>
      <button class="run-tab" data-tab="files">Files</button>
      <button class="run-tab" data-tab="errors">Errors</button>
      <button class="run-tab" data-tab="output">Output</button>
    </div>

    <div id="run-tab-content"></div>
  `;

  const tabContent = document.getElementById("run-tab-content");
  const tabs = $$("#run-tabs .run-tab");

  function showTab(name) {
    tabs.forEach((t) => t.classList.toggle("active", t.dataset.tab === name));
    if (name === "timeline")   renderTimeline(events, tabContent);
    if (name === "tools")      renderToolCalls(toolCalls, tabContent);
    if (name === "events")     renderEvents(events, tabContent);
    if (name === "files")      renderFiles(files, tabContent);
    if (name === "errors")     renderErrors(errors, tabContent);
    if (name === "output")     renderOutput(run.output_text || "", tabContent);
  }

  tabs.forEach((t) => t.addEventListener("click", () => showTab(t.dataset.tab)));
  showTab("timeline");
}

function renderTimeline(events, root) {
  if (!events.length) {
    root.innerHTML = `<div class="dash-empty"><div class="empty-title">No events</div></div>`;
    return;
  }
  const wrap = document.createElement("div");
  wrap.className = "run-events";
  let t0 = events[0].ts;
  for (const e of events) {
    const rel = ((e.ts - t0) * 1000).toFixed(0);
    const row = document.createElement("div");
    row.className = `run-event kind-${e.kind}`;
    const body = summarizeEvent(e);
    row.innerHTML = `
      <span class="event-time">+${rel}ms</span>
      <span class="event-kind">${escapeHtml(e.kind)}</span>
      <span class="event-body">${escapeHtml(body)}</span>
    `;
    wrap.appendChild(row);
  }
  root.innerHTML = "";
  root.appendChild(wrap);
}

function summarizeEvent(e) {
  const d = e.data || {};
  switch (e.kind) {
    case "start":       return d.user_input || "";
    case "route":       return `${d.mode} · ${(d.groups || []).join(", ") || "—"} (${d.source})`;
    case "plan":        return (d.text || "").slice(0, 200);
    case "recall":      return (d.text || "").slice(0, 200);
    case "tool_call":   return `${d.name} ${JSON.stringify(d.args || {}).slice(0, 160)}`;
    case "tool_result": return `${d.name} · ${d.ok ? "ok" : "fail"} · ${d.elapsed}s\n${(d.summary || "").slice(0, 300)}`;
    case "token":       return d.text || "";
    case "error":       return d.error || "";
    case "route_retry": return d.reason || "";
    case "effort": return `level ${d.level ?? "?"} · ${(d.reasons || []).join(", ")}`;
    case "memory_search": return `${d.stage || "search"} · ${d.detail || ""}${d.elapsed != null ? ` · ${d.elapsed}s` : ""}`;
    case "think_start": return "";
    case "think_end":   return `elapsed ${d.elapsed}s`;
    case "cancelled":   return "";
    case "finish":      return d.status || "";
    default:            return JSON.stringify(d).slice(0, 200);
  }
}

function renderToolCalls(calls, root) {
  if (!calls.length) {
    root.innerHTML = `<div class="dash-empty"><div class="empty-title">No tool calls</div></div>`;
    return;
  }
  const wrap = document.createElement("div");
  wrap.className = "run-events";
  for (const c of calls) {
    const row = document.createElement("div");
    row.className = "run-event kind-tool_call";
    row.innerHTML = `
      <span class="event-time">${formatTime(c.ts)}</span>
      <span class="event-kind">${escapeHtml(c.name || "")}</span>
      <span class="event-body">${escapeHtml(JSON.stringify(c.args || {}, null, 2))}</span>
    `;
    wrap.appendChild(row);
  }
  root.innerHTML = "";
  root.appendChild(wrap);
}

function renderEvents(events, root) {
  if (!events.length) {
    root.innerHTML = `<div class="dash-empty"><div class="empty-title">No events</div></div>`;
    return;
  }
  const wrap = document.createElement("div");
  wrap.className = "run-events";
  for (const e of events) {
    const row = document.createElement("div");
    row.className = `run-event kind-${e.kind}`;
    row.innerHTML = `
      <span class="event-time">${formatTime(e.ts)}</span>
      <span class="event-kind">${escapeHtml(e.kind)}</span>
      <span class="event-body">${escapeHtml(JSON.stringify(e.data || {}, null, 2))}</span>
    `;
    wrap.appendChild(row);
  }
  root.innerHTML = "";
  root.appendChild(wrap);
}

function renderFiles(files, root) {
  if (!files.length) {
    root.innerHTML = `<div class="dash-empty"><div class="empty-title">No files touched</div></div>`;
    return;
  }
  const wrap = document.createElement("div");
  wrap.className = "run-events";
  for (const f of files) {
    const row = document.createElement("div");
    row.className = "run-event";
    row.innerHTML = `
      <span class="event-time"></span>
      <span class="event-kind">file</span>
      <span class="event-body">${escapeHtml(f)}</span>
    `;
    wrap.appendChild(row);
  }
  root.innerHTML = "";
  root.appendChild(wrap);
}

function renderErrors(errors, root) {
  if (!errors.length) {
    root.innerHTML = `<div class="dash-empty"><div class="empty-title">No errors</div></div>`;
    return;
  }
  const wrap = document.createElement("div");
  wrap.className = "run-events";
  for (const e of errors) {
    const row = document.createElement("div");
    row.className = "run-event kind-error";
    row.innerHTML = `
      <span class="event-time">${formatTime(e.ts)}</span>
      <span class="event-kind">${escapeHtml(e.name || "error")}</span>
      <span class="event-body">${escapeHtml(e.summary || "")}</span>
    `;
    wrap.appendChild(row);
  }
  root.innerHTML = "";
  root.appendChild(wrap);
}

function renderOutput(text, root) {
  if (!text) {
    root.innerHTML = `<div class="dash-empty"><div class="empty-title">No output captured</div></div>`;
    return;
  }
  root.innerHTML = `<pre style="white-space:pre-wrap;font-family:var(--font-mono);font-size:12.5px;background:var(--bg-3);padding:16px;border-radius:var(--r-md);border:1px solid var(--line);color:var(--fg-dim)">${escapeHtml(text)}</pre>`;
}

/* ============================================================
   PROJECTS
   ============================================================ */

async function pageProjects() {
  renderLoading();
  setCrumbs([{ label: "Projects" }]);
  setActions([
    { label: "New project", icon: "d-plus", onClick: async () => {
      const name = prompt("Project name?");
      if (!name) return;
      const res = await api("/api/projects", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      });
      if (res.ok) { toast("Created"); renderRoute(true); }
    }},
  ]);

  let data;
  try {
    data = await api("/api/projects");
  } catch (e) {
    renderEmpty("Failed to load projects", String(e), "d-error");
    return;
  }

  const projects = data.projects || [];
  contentEl.innerHTML = renderPageHeader("Projects",
    projects.length ? `${projects.length} project${projects.length > 1 ? "s" : ""}` : "");

  if (!projects.length) {
    const empty = document.createElement("div");
    empty.className = "dash-empty";
    empty.innerHTML = `
      ${icon("d-projects", "icon empty-icon")}
      <div class="empty-title">No projects yet</div>
      <div class="empty-sub">Projects group chats and files by topic.</div>`;
    contentEl.appendChild(empty);
    return;
  }

  const grid = document.createElement("div");
  grid.className = "projects-grid";
  for (const p of projects) grid.appendChild(projectCard(p));
  contentEl.appendChild(grid);
}

function projectCard(p) {
  const el = document.createElement("a");
  el.className = "project-card";
  el.href = `#/projects/${encodeURIComponent(p.id)}`;
  el.innerHTML = `
    <div class="project-card-head">
      ${icon("d-projects")}
      <span class="project-name">${escapeHtml(p.name || "Untitled")}</span>
    </div>
    <div class="project-desc">${escapeHtml(p.description || "")}</div>
    <div class="project-meta">
      <span class="meta-chats">${(p.chat_ids || []).length} chats</span>
      <span class="meta-files">${(p.file_paths || []).length} files</span>
    </div>
  `;
  return el;
}

async function pageProjectDetail(pid) {
  renderLoading();
  setCrumbs([
    { label: "Projects", href: "#/projects" },
    { label: "…" },
  ]);

  let p;
  try {
    const data = await api(`/api/projects/${encodeURIComponent(pid)}`);
    if (!data.ok) throw new Error("not found");
    p = data.project;
  } catch (e) {
    renderEmpty("Project not found", String(e), "d-error");
    return;
  }

  setCrumbs([
    { label: "Projects", href: "#/projects" },
    { label: p.name || pid },
  ]);
  setActions([
    { label: "Back", icon: "d-back", onClick: () => location.hash = "#/projects" },
    { label: "Rename", icon: "d-copy", onClick: async () => {
      const name = prompt("Rename project:", p.name);
      if (!name) return;
      await api(`/api/projects/${encodeURIComponent(pid)}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      });
      renderRoute(true);
    }},
    { label: "Delete", icon: "d-trash", onClick: async () => {
      if (!confirm("Delete this project? Chats and files are kept.")) return;
      await fetch(`${API}/api/projects/${encodeURIComponent(pid)}`, { method: "DELETE" });
      toast("Project deleted");
      location.hash = "#/projects";
    }},
  ]);

  contentEl.innerHTML = `
    ${renderPageHeader(p.name || pid, p.description || "")}
    <div class="dash-cards">
      ${card("Chats", (p.chat_ids || []).length, "")}
      ${card("Files", (p.file_paths || []).length, "")}
      ${card("Created", relativeTime(p.created_at), "")}
    </div>
    <div class="dash-section">
      <div class="dash-section-title"><span>Chats</span></div>
      <div id="proj-chats"></div>
    </div>
    <div class="dash-section">
      <div class="dash-section-title"><span>Files</span></div>
      <div id="proj-files"></div>
    </div>
  `;

  const chatEl = document.getElementById("proj-chats");
  if (!(p.chat_ids || []).length) {
    chatEl.innerHTML = `<div class="dash-empty" style="padding:20px"><div class="empty-sub">No chats assigned yet.</div></div>`;
  } else {
    for (const cid of p.chat_ids) {
      const el = document.createElement("a");
      el.className = "dash-row";
      el.href = `#/chats/${encodeURIComponent(cid)}`;
      el.innerHTML = `
        <span class="row-status">${icon("d-chat", "icon status-icon")}</span>
        <span class="row-label">${escapeHtml(cid)}</span>
        <span class="row-chevron">${icon("d-chevron-right")}</span>
      `;
      chatEl.appendChild(el);
    }
  }

  const fileEl = document.getElementById("proj-files");
  if (!(p.file_paths || []).length) {
    fileEl.innerHTML = `<div class="dash-empty" style="padding:20px"><div class="empty-sub">No files assigned yet.</div></div>`;
  } else {
    for (const fp of p.file_paths) {
      const el = document.createElement("div");
      el.className = "dash-row";
      el.innerHTML = `
        <span class="row-status">${icon("d-file-type-file", "icon status-icon")}</span>
        <span class="row-label">${escapeHtml(fp)}</span>
      `;
      fileEl.appendChild(el);
    }
  }
}

/* ============================================================
   RESEARCH
   ============================================================ */

async function pageResearch() {
  renderLoading();
  setCrumbs([{ label: "Research" }]);
  setActions([
    { label: "Refresh", icon: "d-refresh", onClick: () => renderRoute(true) },
    { label: "Clear", icon: "d-trash", onClick: async () => {
      if (!confirm("Clear all research sources?")) return;
      await api("/api/research/clear", { method: "POST" });
      toast("Cleared");
      renderRoute(true);
    }},
  ]);

  let stats, sources;
  try {
    stats = await api("/api/research/stats");
    sources = await api("/api/research/sources?limit=200");
  } catch (e) {
    renderEmpty("Failed to load research", String(e), "d-error");
    return;
  }

  const src = sources.sources || [];
  contentEl.innerHTML = `
    ${renderPageHeader("Research", "Every source Craxxus has read.")}
    <div class="dash-cards">
      ${card("Sources", stats.count || 0, "")}
      ${card("Domains", Object.keys(stats.domains || {}).length, "")}
    </div>
    <div class="dash-section">
      <div class="dash-section-title"><span>Recent sources</span></div>
      <div id="sources-list"></div>
    </div>
  `;

  const listEl = document.getElementById("sources-list");
  if (!src.length) {
    listEl.innerHTML = `
      <div class="dash-empty" style="padding:30px">
        <div class="empty-title">No sources yet</div>
        <div class="empty-sub">Every search, fetch, crawl, or PDF read shows up here.</div>
      </div>`;
    return;
  }

  for (const s of src) {
    const el = document.createElement("a");
    el.className = "dash-row source-row";
    if (s.url) {
      el.href = s.url;
      el.target = "_blank";
      el.rel = "noopener";
    } else {
      el.href = "javascript:void(0)";
    }
    el.innerHTML = `
      <span class="row-status">${icon("d-globe", "icon status-icon")}</span>
      <span class="row-label">
        <span class="source-title">${escapeHtml(s.title || s.url || s.path || "(untitled)")}</span>
        <span class="source-domain">${escapeHtml(s.domain || "")}</span>
      </span>
      <span class="row-chevron">${icon("d-external")}</span>
    `;
    listEl.appendChild(el);
  }
}

/* ============================================================
   ARTIFACTS
   ============================================================ */

async function pageArtifacts() {
  renderLoading();
  setCrumbs([{ label: "Artifacts" }]);
  setActions([
    { label: "Refresh", icon: "d-refresh", onClick: () => renderRoute(true) },
  ]);

  let data;
  try {
    data = await api("/api/artifacts?limit=200");
  } catch (e) {
    renderEmpty("Failed to load artifacts", String(e), "d-error");
    return;
  }

  const arts = data.artifacts || [];
  contentEl.innerHTML = renderPageHeader("Artifacts",
    arts.length ? `${arts.length} generated` : "");

  if (!arts.length) {
    contentEl.innerHTML += `
      <div class="dash-empty">
        ${icon("d-artifacts", "icon empty-icon")}
        <div class="empty-title">No artifacts yet</div>
        <div class="empty-sub">SVGs, charts, screenshots, and scripts Craxxus makes show up here.</div>
      </div>`;
    return;
  }

  const grid = document.createElement("div");
  grid.className = "artifacts-grid";
  for (const a of arts) grid.appendChild(artifactCard(a));
  contentEl.appendChild(grid);
}

function artifactCard(a) {
  const el = document.createElement("div");
  el.className = "artifact-card";
  const iconMap = {
    svg: "d-file-type-image",
    image: "d-file-type-image",
    code: "d-file-type-code",
    pdf: "d-file-type-pdf",
    archive: "d-file-type-archive",
    sheet: "d-file-type-sheet",
    text: "d-file-type-text",
    other: "d-file-type-file",
  };
  const iconId = iconMap[a.type] || "d-file-type-file";

  let thumb = `<svg class="icon artifact-icon"><use href="#${iconId}"/></svg>`;
  if (a.type === "image" || a.type === "svg") {
    // attempt to render inline; file may be outside served root, fallback to icon
    thumb = `<img src="/file?path=${encodeURIComponent(a.path)}" alt=""
                  onerror="this.replaceWith(document.createRange().createContextualFragment('<svg class=\\'icon artifact-icon\\'><use href=\\'#${iconId}\\'/></svg>'))">`;
  }

  el.innerHTML = `
    <div class="artifact-thumb">${thumb}</div>
    <div class="artifact-name">${escapeHtml(a.name || "")}</div>
    <div class="artifact-meta">${a.type} · ${formatBytes(a.size)}</div>
  `;
  el.addEventListener("click", () => {
    window.open(`/file?path=${encodeURIComponent(a.path)}`, "_blank");
  });
  return el;
}

/* ============================================================
   FILES
   ============================================================ */

async function pageFiles(path = "") {
  renderLoading();
  setCrumbs([
    { label: "Files", href: "#/files" },
    ...(path ? [{ label: path }] : []),
  ]);
  setActions([
    { label: "Root", icon: "d-back", onClick: () => location.hash = "#/files" },
    { label: "Refresh", icon: "d-refresh", onClick: () => renderRoute(true) },
  ]);

  let data;
  try {
    data = await api(`/fs/tree?path=${encodeURIComponent(path)}&depth=1`);
  } catch (e) {
    renderEmpty("Failed to load", String(e), "d-error");
    return;
  }
  if (!data.ok) {
    renderEmpty("Not found", data.error || "", "d-error");
    return;
  }

  const tree = data.tree;
  const rel = path.replace(/^.*[\\/]/, "");

  // breadcrumbs
  const crumbs = path ? path.split(/[\\/]/).filter(Boolean) : [];

  contentEl.innerHTML = renderPageHeader("Files", "");

  const bc = document.createElement("div");
  bc.className = "fs-breadcrumbs";
  let accum = "";
  bc.innerHTML = `<a href="#/files">root</a>`;
  for (const part of crumbs) {
    accum += (accum ? "/" : "") + part;
    bc.innerHTML += ` <span>/</span> <a href="#/files/${encodeURIComponent(accum)}">${escapeHtml(part)}</a>`;
  }
  contentEl.appendChild(bc);

  const list = document.createElement("div");
  list.className = "fs-list";

  if (!tree.children || !tree.children.length) {
    list.innerHTML = `<div class="dash-empty" style="padding:30px"><div class="empty-sub">Empty folder</div></div>`;
  } else {
    for (const child of tree.children) {
      const row = document.createElement("div");
      row.className = `fs-row ${child.type === "dir" ? "dir" : "file"}`;
      const iconId = child.type === "dir"
        ? "d-files"
        : iconForFileType(child.file_type || "other");
      row.innerHTML = `
        ${icon(iconId)}
        <span class="fs-row-name">${escapeHtml(child.name)}</span>
        <span class="fs-row-size">${child.type === "file" ? formatBytes(child.size) : ""}</span>
      `;
      row.addEventListener("click", () => {
        if (child.type === "dir") {
          const rel2 = child.path.replace(/\\/g, "/").split("files/").pop();
          location.hash = `#/files/${encodeURIComponent(rel2)}`;
        } else {
          window.open(`/file?path=${encodeURIComponent(child.path)}`, "_blank");
        }
      });
      list.appendChild(row);
    }
  }
  contentEl.appendChild(list);
}

function iconForFileType(t) {
  const map = {
    svg: "d-file-type-image", image: "d-file-type-image",
    code: "d-file-type-code", pdf: "d-file-type-pdf",
    archive: "d-file-type-archive", sheet: "d-file-type-sheet",
    text: "d-file-type-text",
  };
  return map[t] || "d-file-type-file";
}

/* ============================================================
   MEMORY
   ============================================================ */

async function pageMemory() {
  renderLoading();
  setCrumbs([{ label: "Memory" }]);
  setActions([
    { label: "Add file…", icon: "d-plus", onClick: async () => {
      const path = prompt("Path to file or folder to index:");
      if (!path) return;
      const res = await api("/api/memory/add", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path }),
      });
      toast(res.ok ? `Indexed ${res.chunks_added || 0} chunks` : `Failed: ${res.error}`);
      renderRoute(true);
    }},
    { label: "Rebuild", icon: "d-trash", onClick: async () => {
      if (!confirm("Clear the entire memory index?")) return;
      await api("/api/memory/rebuild", { method: "POST" });
      toast("Index cleared");
      renderRoute(true);
    }},
  ]);

  let stats;
  try {
    stats = await api("/api/memory/stats");
  } catch (e) {
    renderEmpty("Failed to load memory", String(e), "d-error");
    return;
  }

  const count = stats.count || 0;

  contentEl.innerHTML = `
    ${renderPageHeader("Memory", "Semantic index of chats and files.")}
    <div class="dash-cards">
      ${card("Chunks", count, "")}
      ${card("Model", stats.model || "—", "")}
      ${card("Built", stats.built_at ? relativeTime(stats.built_at) : "—", "")}
    </div>

    <div class="dash-section">
      <div class="dash-section-title"><span>Search memory</span></div>
      <div class="memory-searchbar">
        <input id="memory-q" type="text" placeholder="Search what Craxxus remembers…" />
        <button id="memory-search-btn">Search</button>
      </div>
      <div id="memory-results"></div>
    </div>
  `;

  if (count === 0) {
    const res = document.getElementById("memory-results");
    res.innerHTML = `
      <div class="dash-empty" style="padding:30px">
        <div class="empty-title">Memory is empty</div>
        <div class="empty-sub">Index a folder or turn on INDEX_TURNS in Settings to populate it.</div>
      </div>`;
  }

  const q = document.getElementById("memory-q");
  const btn = document.getElementById("memory-search-btn");
  const resultsEl = document.getElementById("memory-results");

  async function search() {
    const query = q.value.trim();
    if (!query) return;
    resultsEl.innerHTML = `<div class="dash-loading">${icon("d-loading", "icon spin")}<span>searching…</span></div>`;
    try {
      const res = await api(`/api/memory/search?q=${encodeURIComponent(query)}&k=10`);
      if (!res.ok) {
        resultsEl.innerHTML = `<div class="dash-empty"><div class="empty-title">${escapeHtml(res.error || "failed")}</div></div>`;
        return;
      }
      if (!res.results.length) {
        resultsEl.innerHTML = `<div class="dash-empty"><div class="empty-title">No matches</div></div>`;
        return;
      }
      resultsEl.innerHTML = "";
      for (const r of res.results) {
        const el = document.createElement("div");
        el.className = "memory-result";
        el.innerHTML = `
          <div class="memory-result-head">
            <span>${escapeHtml(r.source || "")}</span>
            <span class="memory-result-score">${(r.score || 0).toFixed(3)}</span>
          </div>
          <div class="memory-result-body">${escapeHtml(r.text || "")}</div>
        `;
        resultsEl.appendChild(el);
      }
    } catch (e) {
      resultsEl.innerHTML = `<div class="dash-empty"><div class="empty-title">${escapeHtml(String(e))}</div></div>`;
    }
  }

  btn.addEventListener("click", search);
  q.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); search(); }
  });
}

/* ============================================================
   TOOLS
   ============================================================ */

async function pageTools() {
  renderLoading();
  setCrumbs([{ label: "Tools" }]);
  setActions([
    { label: "Refresh", icon: "d-refresh", onClick: () => renderRoute(true) },
  ]);

  let data;
  try {
    data = await api("/api/tools");
  } catch (e) {
    renderEmpty("Failed to load tools", String(e), "d-error");
    return;
  }

  const tools = data.tools || [];
  contentEl.innerHTML = renderPageHeader("Tools", `${tools.length} registered`);

  const list = document.createElement("div");
  for (const t of tools) {
    const el = document.createElement("a");
    el.className = "dash-row tool-row";
    el.href = `#/tools/${encodeURIComponent(t.name)}`;
    el.innerHTML = `
      <span class="row-status">${icon("d-tools", "icon status-icon")}</span>
      <span class="row-label">
        <span class="tool-name">${escapeHtml(t.name)}</span>
        <span class="tool-desc">${escapeHtml(t.description || "")}</span>
      </span>
      <span class="row-chevron">${icon("d-chevron-right")}</span>
    `;
    list.appendChild(el);
  }
  contentEl.appendChild(list);
}

async function pageToolDetail(name) {
  renderLoading();
  setCrumbs([
    { label: "Tools", href: "#/tools" },
    { label: name },
  ]);

  let data;
  try {
    data = await api("/api/tools");
  } catch (e) {
    renderEmpty("Failed to load", String(e), "d-error");
    return;
  }
  const tool = (data.tools || []).find((t) => t.name === name);
  if (!tool) {
    renderEmpty("Tool not found", name, "d-error");
    return;
  }

  setActions([
    { label: "Back", icon: "d-back", onClick: () => location.hash = "#/tools" },
  ]);

  const params = tool.parameters || {};
  const props = params.properties || {};
  const required = params.required || [];

  const rows = Object.entries(props).map(([key, p]) => `
    <div class="run-event">
      <span class="event-time">${required.includes(key) ? "req" : "opt"}</span>
      <span class="event-kind">${escapeHtml(key)}</span>
      <span class="event-body">${escapeHtml(p.type || "")} — ${escapeHtml(p.description || "")}</span>
    </div>
  `).join("");

  contentEl.innerHTML = `
    ${renderPageHeader(name, tool.description || "")}
    <div class="dash-section">
      <div class="dash-section-title"><span>Parameters</span></div>
      <div class="run-events">${rows || `<div class="dash-empty" style="padding:20px"><div class="empty-sub">No parameters</div></div>`}</div>
    </div>
  `;
}

/* ============================================================
   ACTIVITY
   ============================================================ */

async function pageActivity() {
  renderLoading();
  setCrumbs([{ label: "Activity" }]);
  setActions([
    { label: "Refresh", icon: "d-refresh", onClick: () => renderRoute(true) },
    { label: "Clear old…", icon: "d-trash", onClick: async () => {
      const days = prompt("Delete activity older than how many days? (0 = all)", "30");
      if (days === null) return;
      const n = parseInt(days, 10);
      if (isNaN(n) || n < 0) return;
      if (!confirm(`Delete activity older than ${n === 0 ? "all" : n + " days"}?`)) return;
      await api("/api/activity/clear", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ older_than_days: n }),
      });
      toast("Activity cleared");
      renderRoute(true);
    }},
  ]);

  let data;
  try {
    data = await api("/api/activity?limit=300");
  } catch (e) {
    renderEmpty("Failed to load activity", String(e), "d-error");
    return;
  }

  const rows = data.activity || [];
  contentEl.innerHTML = renderPageHeader("Activity",
    rows.length ? `${rows.length} events` : "");

  if (!rows.length) {
    contentEl.innerHTML += `
      <div class="dash-empty">
        ${icon("d-activity", "icon empty-icon")}
        <div class="empty-title">No activity yet</div>
        <div class="empty-sub">Everything Craxxus does across all chats appears here.</div>
      </div>`;
    return;
  }

  const list = document.createElement("div");
  for (const r of rows) {
    const el = document.createElement("a");
    el.className = "dash-row activity-row";
    el.href = `#/runs/${encodeURIComponent(r.run_id)}`;
    el.innerHTML = `
      <span class="row-status ${statusClass(r.status)}">
        ${icon(statusIcon(r.status), "icon status-icon")}
      </span>
      <span class="row-label">${escapeHtml(r.label || "(empty)")}</span>
      <span class="row-meta">
        <span class="meta-tools">${r.tool_count || 0} tools</span>
        <span class="meta-duration">${(r.duration || 0).toFixed(1)}s</span>
        <span class="meta-time">${relativeTime(r.ts)}</span>
      </span>
    `;
    list.appendChild(el);
  }
  contentEl.appendChild(list);
}

/* ============================================================
   SETTINGS
   ============================================================ */

const SETTING_DESCS = {
  MODEL: "Ollama model name (e.g. qwen2.5:1.5b)",
  OLLAMA_HOST: "Ollama server URL",
  SMART_ROUTING: "Route tools per turn (on = much faster)",
  ROUTER_HISTORY_TURNS: "How many past turns the router sees",
  ROUTER_LOG: "Write every routing decision to router_log.jsonl",
  ROUTER_UNDER_ROUTE_RETRY: "Retry with all tools if the reply says 'I can't'",
  MAX_HISTORY_TURNS: "Recent turns loaded into each reply's context",
  MAX_TOOL_STEPS: "Max tool calls per user turn",
  MAX_TOOL_RESULT: "Truncate tool results to this many chars",
  MAX_FILE_READ: "Truncate fs_read results to this many chars",
  AUTO_RECALL: "Search past chats for relevant context each turn",
  INDEX_TURNS: "Auto-index every message (slower, better memory)",
  AUTO_TITLE: "Generate chat titles after the first reply",
  MAX_UPLOAD_BYTES: "Max size per upload in bytes",
  CAPTURE_RUNS: "Record every turn to the Runs page",
  RUN_RETENTION_DAYS: "Auto-delete runs older than N days (0 = keep)",
  TRACK_ARTIFACTS: "Tag generated files as artifacts",
  TRACK_RESEARCH: "Extract sources from web tools",
  BACKUP_WARN_OVER_MB: "Warn before exporting over this many MB",
  UI_PORT: "Server port",
  AGENT_NAME: "Display name",
};

async function pageSettings() {
  renderLoading();
  setCrumbs([{ label: "Settings" }]);
  setActions([
    { label: "Reset all", icon: "d-trash", onClick: async () => {
      if (!confirm("Reset ALL settings to defaults?")) return;
      await api("/api/settings/reset", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      toast("Reset");
      renderRoute(true);
    }},
  ]);

  let data;
  try {
    data = await api("/api/settings");
  } catch (e) {
    renderEmpty("Failed to load settings", String(e), "d-error");
    return;
  }

  const effective = data.effective || {};
  const overrides = data.overrides || {};
  const editable = data.editable || {};

  contentEl.innerHTML = renderPageHeader("Settings",
    "Changes are written to ~/.myai/settings.json and apply on next restart.");

  // group keys by category
  const groups = {
    "Model":       ["MODEL", "OLLAMA_HOST", "AGENT_NAME", "UI_PORT"],
    "Performance": ["SMART_ROUTING", "ROUTER_HISTORY_TURNS", "ROUTER_LOG",
                    "ROUTER_UNDER_ROUTE_RETRY", "MAX_HISTORY_TURNS",
                    "MAX_TOOL_STEPS", "MAX_TOOL_RESULT", "MAX_FILE_READ"],
    "Memory":      ["AUTO_RECALL", "INDEX_TURNS", "AUTO_TITLE"],
    "Uploads":     ["MAX_UPLOAD_BYTES"],
    "Logging":     ["CAPTURE_RUNS", "RUN_RETENTION_DAYS",
                    "TRACK_ARTIFACTS", "TRACK_RESEARCH"],
    "Backups":     ["BACKUP_WARN_OVER_MB"],
  };

  for (const [groupName, keys] of Object.entries(groups)) {
    const wrap = document.createElement("div");
    wrap.className = "settings-group";
    wrap.innerHTML = `<div class="settings-group-head">${escapeHtml(groupName)}</div>`;
    for (const key of keys) {
      if (!editable[key]) continue;
      const spec = editable[key];
      const current = effective[key];
      const isOverride = key in overrides;

      const row = document.createElement("div");
      row.className = "setting-row";
      row.innerHTML = `
        <div class="setting-info">
          <div class="setting-name">${escapeHtml(key)}${isOverride ? " *" : ""}</div>
          <div class="setting-desc">${escapeHtml(SETTING_DESCS[key] || "")}</div>
        </div>
        <div class="setting-control"></div>
      `;

      const controlEl = row.querySelector(".setting-control");

      if (spec.type === "bool") {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = `setting-toggle ${current ? "on" : ""}`;
        btn.addEventListener("click", async () => {
          const next = !btn.classList.contains("on");
          btn.classList.toggle("on", next);
          const res = await api("/api/settings", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ patch: { [key]: next } }),
          });
          if (!res.ok) { toast("Failed"); return; }
          toast("Saved — restart to apply");
        });
        controlEl.appendChild(btn);
      } else if (spec.type === "int") {
        const inp = document.createElement("input");
        inp.type = "number";
        inp.value = String(current);
        if (spec.min != null) inp.min = spec.min;
        if (spec.max != null) inp.max = spec.max;
        inp.addEventListener("change", async () => {
          const val = parseInt(inp.value, 10);
          const res = await api("/api/settings", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ patch: { [key]: val } }),
          });
          if (!res.ok) toast("Invalid");
          else toast("Saved — restart to apply");
        });
        controlEl.appendChild(inp);
      } else {
        const inp = document.createElement("input");
        inp.type = "text";
        inp.value = String(current);
        inp.addEventListener("change", async () => {
          const res = await api("/api/settings", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ patch: { [key]: inp.value } }),
          });
          if (!res.ok) toast("Invalid");
          else toast("Saved — restart to apply");
        });
        controlEl.appendChild(inp);
      }

      wrap.appendChild(row);
    }
    contentEl.appendChild(wrap);
  }

  // backup/restore block
  const bk = document.createElement("div");
  bk.className = "settings-group";
  bk.innerHTML = `<div class="settings-group-head">Backup & Restore</div>`;
  const bkRow = document.createElement("div");
  bkRow.className = "setting-row";
  bkRow.innerHTML = `
    <div class="setting-info">
      <div class="setting-name">Export</div>
      <div class="setting-desc">Full backup of ~/.myai</div>
    </div>
    <div class="setting-control">
      <button class="dash-btn" id="bk-json">JSON</button>
      <button class="dash-btn" id="bk-zip">ZIP</button>
    </div>`;
  bk.appendChild(bkRow);

  const rsRow = document.createElement("div");
  rsRow.className = "setting-row";
  rsRow.innerHTML = `
    <div class="setting-info">
      <div class="setting-name">Restore</div>
      <div class="setting-desc">Replaces all chats and files</div>
    </div>
    <div class="setting-control"><button class="dash-btn" id="bk-restore">Choose file…</button></div>`;
  bk.appendChild(rsRow);
  contentEl.appendChild(bk);

  document.getElementById("bk-json").addEventListener("click", () => {
    window.location.href = "/backup/export?format=json";
  });
  document.getElementById("bk-zip").addEventListener("click", () => {
    window.location.href = "/backup/export?format=zip";
  });
  document.getElementById("bk-restore").addEventListener("click", () => {
    const inp = document.createElement("input");
    inp.type = "file";
    inp.accept = ".json,.zip";
    inp.addEventListener("change", async () => {
      if (!inp.files[0]) return;
      if (!confirm("Restore? This replaces all current chats and files.")) return;
      const fd = new FormData();
      fd.append("file", inp.files[0]);
      try {
        const res = await fetch("/backup/import", { method: "POST", body: fd });
        const data = await res.json();
        toast(data.ok ? `Restored ${data.chats_restored} chats` : `Failed: ${data.error}`);
      } catch (e) {
        toast(`Error: ${e}`);
      }
    });
    inp.click();
  });
}

/* ============================================================
   router
   ============================================================ */

function parseHash() {
  const h = (location.hash || "#/").replace(/^#/, "");
  const parts = h.split("/").filter(Boolean);
  return parts;
}

async function renderRoute(force = false) {
  const parts = parseHash();
  const [section, id, ...rest] = parts;

  // highlight active sidebar item
  const current = "#/" + (section || "");
  $$(".dash-nav-item").forEach((el) => {
    el.classList.toggle("active", el.dataset.route === (section ? current : "/"));
  });

  try {
    if (!section)                return await pageOverview();
    if (section === "runs" && !id) return await pageRuns();
    if (section === "runs" && id)  return await pageRunDetail(decodeURIComponent(id));
    if (section === "projects" && !id) return await pageProjects();
    if (section === "projects" && id)  return await pageProjectDetail(decodeURIComponent(id));
    if (section === "research")  return await pageResearch();
    if (section === "artifacts") return await pageArtifacts();
    if (section === "files")     return await pageFiles(id ? decodeURIComponent(id) : "");
    if (section === "memory")    return await pageMemory();
    if (section === "tools" && !id) return await pageTools();
    if (section === "tools" && id)  return await pageToolDetail(decodeURIComponent(id));
    if (section === "activity")  return await pageActivity();
    if (section === "settings")  return await pageSettings();

    renderEmpty("Not found", `#/${parts.join("/")}`, "d-error");
  } catch (e) {
    console.error(e);
    renderEmpty("Page error", String(e), "d-error");
  }
}

window.addEventListener("hashchange", () => renderRoute());
window.addEventListener("load", () => renderRoute());

/* ============================================================
   health indicator
   ============================================================ */

async function checkHealth() {
  try {
    const data = await api("/health");
    if (!data.ollama) {
      statusDot.classList.add("offline");
      statusText.textContent = "offline";
    } else if (!data.model_available) {
      statusDot.classList.add("offline");
      statusText.textContent = "no model";
    } else {
      statusDot.classList.remove("offline");
      statusText.textContent = "idle";
    }
  } catch {
    statusDot.classList.add("offline");
    statusText.textContent = "offline";
  }
}

checkHealth();
setInterval(checkHealth, 15000);