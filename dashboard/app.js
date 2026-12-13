/* LiDAR tailgating project tracker – polls /api/status every 60 s. */
"use strict";
const REFRESH_S = 60;
let countdown = REFRESH_S;
let fileFilter = "All";
let last = null;

const $ = (s) => document.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtT = (iso) => (iso ? new Date(iso).toLocaleTimeString([], { hour12: false }) : "—");
const fmtDT = (iso) => (iso ? new Date(iso).toLocaleString([], { hour12: false }) : "—");
const fmtDur = (s) => {
  if (s == null || isNaN(s)) return "—";
  s = Math.max(0, Math.round(s));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  return h ? `${h}h ${m}m ${sec}s` : m ? `${m}m ${sec}s` : `${sec}s`;
};
const fmtBytes = (b) => {
  if (b == null) return "—";
  const u = ["B", "KB", "MB", "GB"]; let i = 0;
  while (b >= 1024 && i < u.length - 1) { b /= 1024; i++; }
  return `${b.toFixed(i ? 1 : 0)} ${u[i]}`;
};
const fmtNum = (v) => (typeof v === "number" ? (Number.isInteger(v) ? v.toLocaleString() : v.toLocaleString(undefined, { maximumFractionDigits: 3 })) : esc(v));
const badge = (st, label) => `<span class="status-badge st-${esc(st)}">${esc(label ?? st.replace("_", " "))}</span>`;
const pill = (st, label) => `<span class="pill st-${esc(st)}">${esc(label ?? st.replace("_", " "))}</span>`;
const STATUS_ICON = { COMPLETED: "✔", IN_PROGRESS: "●", FAILED: "✖", BLOCKED: "⛔", NOT_STARTED: "○" };

/* ------------------------------------------------------------ tooltip */
const tip = $("#tooltip");
document.addEventListener("mousemove", (e) => {
  const t = e.target.closest("[data-tip]");
  if (!t) { tip.hidden = true; return; }
  tip.textContent = t.getAttribute("data-tip");
  tip.hidden = false;
  tip.style.left = Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8) + "px";
  tip.style.top = e.clientY + 14 + "px";
});

/* ------------------------------------------------------------- charts */
function hbar(container, entries, opts = {}) {
  // entries: [[label, value]], single series -> one colour, no legend, value labels on bar ends
  if (!entries.length) { container.innerHTML = `<div class="empty">${esc(opts.empty || "No data yet")}</div>`; return; }
  const max = Math.max(...entries.map((e) => e[1]), 1);
  const rowH = 26, lab = 120, W = 560, H = entries.length * rowH + 8;
  let s = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(opts.title || "bar chart")}">`;
  entries.forEach(([k, v], i) => {
    const y = 4 + i * rowH, w = Math.max(2, ((W - lab - 60) * v) / max);
    s += `<text x="${lab - 8}" y="${y + 15}" text-anchor="end">${esc(k)}</text>`;
    s += `<rect class="mark ${opts.cls ? opts.cls(k) : ""}" x="${lab}" y="${y + 3}" width="${w}" height="${rowH - 8}" rx="4" data-tip="${esc(k)}: ${v}"/>`;
    s += `<text class="val" x="${lab + w + 6}" y="${y + 15}">${fmtNum(v)}</text>`;
  });
  container.innerHTML = s + "</svg>";
}

function histogram(container, edges, counts, xlabel) {
  if (!counts || !counts.length) { container.innerHTML = `<div class="empty">No data yet</div>`; return; }
  const W = 560, H = 180, pl = 34, pb = 30, pt = 8;
  const max = Math.max(...counts, 1);
  const bw = (W - pl - 8) / counts.length;
  let s = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(xlabel)} histogram">`;
  for (let g = 0; g <= 4; g++) {
    const y = pt + ((H - pb - pt) * g) / 4;
    s += `<line class="grid" x1="${pl}" x2="${W - 8}" y1="${y}" y2="${y}"/><text x="${pl - 4}" y="${y + 4}" text-anchor="end">${Math.round(max * (1 - g / 4))}</text>`;
  }
  counts.forEach((c, i) => {
    const h = ((H - pb - pt) * c) / max, x = pl + i * bw;
    s += `<rect class="mark" x="${x + 1}" y="${H - pb - h}" width="${Math.max(1, bw - 2)}" height="${h}" rx="2" data-tip="${edges[i]}–${edges[i + 1]}: ${c}"/>`;
    if (i % Math.ceil(counts.length / 8) === 0) s += `<text x="${x}" y="${H - pb + 14}">${edges[i]}</text>`;
  });
  s += `<text x="${W / 2}" y="${H - 2}" text-anchor="middle">${esc(xlabel)}</text>`;
  container.innerHTML = s + "</svg>";
}

/* ------------------------------------------------------------ render */
function effectiveStatus(d) {
  // The server may run older code: derive "agents working" here as well.
  const ov = d.overall_status;
  const tasks = Object.values((d.status.tasks || {}).tasks || {});
  const working = tasks.filter((t) => t.status === "IN_PROGRESS" && t.agent !== "ORCH");
  if (ov === "IDLE" && working.length) return "AGENTS_WORKING";
  return ov;
}
function renderOverview(d) {
  const s = d.status, ov = effectiveStatus(d);
  $("#proj-name").textContent = s.project?.name || "LiDAR Vehicle Detection and Tailgating Analysis";
  $("#ov-status").outerHTML = `<div id="ov-status" class="status-badge st-${esc(ov)}">${esc(ov)}</div>`;
  const pr = s.progress || {};
  $("#ov-pct").textContent = pr.percent ?? 0;
  $("#ov-bar").style.width = (pr.percent ?? 0) + "%";
  $("#ov-basis").textContent = `${pr.completed_phases ?? 0} of ${pr.total_phases ?? 16} phases completed and validated`;
  const phases = Object.values(s.phases || {}).sort((a, b) => a.id - b.id);
  const cur = s.current;
  let curPhase = cur ? phases.find((p) => p.id === cur.phase) : phases.find((p) => p.status === "IN_PROGRESS") || phases.find((p) => p.status !== "COMPLETED");
  $("#ov-phase").textContent = curPhase ? `${curPhase.id}. ${curPhase.name}` : "All phases complete";
  $("#ov-start").textContent = fmtDT(s.project?.start_time);
  $("#ov-updated").textContent = fmtDT(s.last_update);
  let total = 0;
  phases.forEach((p) => Object.values(p.script_runs || {}).forEach((r) => (total += r.duration_s || 0)));
  if (cur?.start) total += (Date.now() - new Date(cur.start)) / 1000;
  $("#ov-elapsed").textContent = fmtDur(total);
  $("#ov-last").innerHTML = s.last_success ? `<span class="mono">${esc(s.last_success.script)}</span> — ${esc(s.last_success.msg)} <span class="muted small">(${fmtDT(s.last_success.t)})</span>` : "—";
}

function renderCurrent(d) {
  const act = Object.values(d.status.active || {});
  const list = act.length ? act : (d.status.current ? [d.status.current] : []);
  if (list.length > 1) {
    $("#cur-state").outerHTML = `<span id="cur-state" class="status-badge st-RUNNING">RUNNING · ${list.length} scripts in parallel</span>`;
    const saved = d.status.current;
    $("#cur-body").innerHTML = list.map((c, i) => `<div id="cur-slot-${i}" class="cur-slot" style="border-top:1px solid var(--border);margin-top:10px"></div>`).join("");
    list.forEach((c, i) => {
      const one = { ...d, status: { ...d.status, current: c, active: {} } };
      renderCurrentOne(one, $(`#cur-slot-${i}`));
    });
    d.status.current = saved;
    return;
  }
  renderCurrentOne({ ...d, status: { ...d.status, current: list[0] || null } }, $("#cur-body"), true);
}

function renderCurrentOne(d, body, setBadge) {
  const cur = d.status.current;
  const st = cur ? "RUNNING" : d.overall_status;
  if (setBadge) $("#cur-state").outerHTML = `<span id="cur-state" class="status-badge st-${esc(st)}">${esc(st)}</span>`;
  if (!cur) {
    const phases = Object.values(d.status.phases || {}).sort((a, b) => a.id - b.id);
    const next = phases.find((p) => p.status !== "COMPLETED");
    body.innerHTML = `<div class="idle-msg">No pipeline script is executing right now.</div>
      <div class="cur-grid"><div class="tile wide"><div class="tile-label">Next planned activity</div><div class="tile-val">${next ? `Phase ${next.id}: ${esc(next.name)} — <span class="mono">${esc(next.scripts.join(", "))}</span>${next.status === "FAILED" ? " (re-run after fixing the error)" : ""}` : "None — project complete"}</div></div>
      <div class="tile wide"><div class="tile-label">Last event</div><div class="tile-val">${esc(d.status.events?.slice(-1)[0]?.msg || "—")}</div></div></div>`;
    return;
  }
  const pr = cur.progress;
  const elapsed = (Date.now() - new Date(cur.start)) / 1000;
  const hbAge = (Date.now() - new Date(cur.heartbeat)) / 1000;
  const progHtml = pr && pr.percent != null
    ? `<div class="bar" style="margin-top:10px"><div class="bar-fill" style="width:${pr.percent}%"></div></div><div class="muted small">${fmtNum(pr.done)} / ${fmtNum(pr.total)} (${pr.percent}%) — reported by the script</div>`
    : `<div class="muted small" style="margin-top:8px">RUNNING — INTERNAL PROGRESS NOT AVAILABLE</div>`;
  body.innerHTML = `
    <div class="cur-title">Phase ${esc(cur.phase)}: ${esc(cur.phase_name)}</div>
    <div class="cur-script">${esc(cur.script)} <span class="muted">· pid ${esc(cur.pid)}</span></div>
    <div class="cur-grid">
      <div class="tile wide"><div class="tile-label">Activity</div><div class="tile-val">${esc(cur.activity)}</div></div>
      <div class="tile"><div class="tile-label">Task start</div><div class="tile-val">${fmtT(cur.start)}</div></div>
      <div class="tile"><div class="tile-label">Task duration</div><div class="tile-val">${fmtDur(elapsed)}</div></div>
      <div class="tile wide"><div class="tile-label">Input</div><div class="tile-val mono">${esc((cur.inputs || []).join(", ") || "—")}</div></div>
      <div class="tile wide"><div class="tile-label">Output</div><div class="tile-val mono">${esc((cur.outputs || []).join(", ") || "—")}</div></div>
      <div class="tile"><div class="tile-label">Last heartbeat</div><div class="tile-val">${fmtT(cur.heartbeat)} <span class="muted small">(${fmtDur(hbAge)} ago)</span></div></div>
    </div>
    ${progHtml}
    <div class="cur-msg">${esc(cur.message || "")}</div>`;
}

function renderPhases(d) {
  const phases = Object.values(d.status.phases || {}).sort((a, b) => a.id - b.id);
  $("#ph-legend").innerHTML = ["NOT_STARTED", "IN_PROGRESS", "COMPLETED", "FAILED", "BLOCKED"].map((s) => pill(s, `${STATUS_ICON[s]} ${s.replace("_", " ")}`)).join(" ");
  $("#ph-table tbody").innerHTML = phases.map((p) => {
    const checks = p.checks || [];
    const nOk = checks.filter((c) => c.ok).length;
    const det = (p.outputs?.length || checks.length)
      ? `<details><summary>${p.outputs?.length || 0} outputs · ${nOk}/${checks.length} checks passed</summary>
          ${checks.map((c) => `<div class="${c.ok ? "check-ok" : "check-bad"} small">${c.ok ? "✔" : "✖"} ${esc(c.name)} <span class="muted">${esc(c.detail)}</span></div>`).join("")}
          ${(p.outputs || []).map((o) => `<div class="mono muted">${esc(o)}</div>`).join("")}</details>`
      : `<span class="muted small mono">${esc(p.scripts.join(", "))}</span>`;
    return `<tr><td>${p.id}</td><td>${esc(p.name)}${p.message ? `<div class="muted small">${esc(p.message)}</div>` : ""}</td>
      <td>${pill(p.status, `${STATUS_ICON[p.status] || ""} ${p.status.replace("_", " ")}`)}</td>
      <td class="small">${fmtT(p.start)}</td><td class="small">${fmtT(p.end)}</td><td class="small">${fmtDur(p.duration_s)}</td><td>${det}</td></tr>`;
  }).join("");
}

function renderActivity(d) {
  const ev = (d.status.events || []).slice(-50).reverse();
  $("#act-list").innerHTML = ev.length ? ev.map((e) => `<li class="lv-${esc(e.level)}"><span class="t" title="${esc(e.t)}">${fmtT(e.t)}</span><span><span class="m">${esc(e.msg)}</span><br><span class="src">${esc(e.source)}</span></span></li>`).join("")
    : `<li class="empty">No events recorded yet</li>`;
}

const RESULT_KEYS = [
  ["frames_decoded", "Frames decoded"], ["points_total", "Total points"], ["points_per_frame_avg", "Avg points / frame"],
  ["frames_processed", "Frames processed"], ["detections_total", "Objects detected"], ["tracks_total", "Unique tracks"],
  ["tracks_confirmed", "Confirmed vehicle tracks"], ["count_direction_A", "Direction A count"], ["count_direction_B", "Direction B count"],
];
function renderResults(d) {
  const st = d.status.stats || {};
  const tiles = RESULT_KEYS.filter(([k]) => st[k] != null).map(([k, l]) => `<div class="tile"><div class="tile-label">${esc(l)}</div><div class="num-val">${fmtNum(st[k])}</div></div>`);
  $("#res-tiles").innerHTML = tiles.length ? tiles.join("") : `<div class="empty">No detection/tracking outputs yet — values appear when the pipeline produces them.</div>`;
  if (st.direction_labels) $("#res-tiles").insertAdjacentHTML("beforeend", `<div class="tile" style="grid-column:1/-1"><div class="tile-label">Direction definitions</div><div class="tile-val small">A: ${esc(st.direction_labels.A)}<br>B: ${esc(st.direction_labels.B)}</div></div>`);
  const cats = st.category_counts ? Object.entries(st.category_counts) : [];
  hbar($("#res-cat"), cats, { title: "vehicle categories", empty: "Size classification not run yet" });
  const shown = new Set([...RESULT_KEYS.map((k) => k[0]), "category_counts", "tailgating", "direction_labels", "_updated"]);
  const other = Object.entries(st).filter(([k]) => !shown.has(k));
  $("#res-other").innerHTML = other.length ? `<table class="tbl"><tbody>${other.map(([k, v]) => `<tr><td class="mono">${esc(k)}</td><td class="num">${typeof v === "object" ? `<span class="mono small">${esc(JSON.stringify(v)).slice(0, 300)}</span>` : fmtNum(v)}</td></tr>`).join("")}</tbody></table>` : `<div class="empty">—</div>`;
}

function renderTailgating(d) {
  const tg = (d.status.stats || {}).tailgating;
  const el = $("#tg-body");
  if (!tg) { el.innerHTML = `<div class="empty">Tailgating analysis (phase 14) has not produced results yet.</div>`; return; }
  const tag = tg.preliminary ? `<span class="tag prelim">preliminary</span>` : `<span class="tag measured">measured</span>`;
  const tiles = [["Tracked vehicles", tg.tracked_vehicles], ["Following pairs analysed", tg.n_pairs], ["Potential tailgating events", tg.n_events]]
    .concat(Object.entries(tg.vehicles_per_direction || {}).map(([k, v]) => [`Vehicles dir ${k}`, v]))
    .filter((t) => t[1] != null).map(([l, v]) => `<div class="tile"><div class="tile-label">${esc(l)}</div><div class="num-val">${fmtNum(v)}</div></div>`).join("");
  let html = `<div class="tiles">${tiles}</div><div class="small muted" style="margin-top:8px">${tag} ${esc(tg.note || "")}</div>`;
  if (tg.thresholds) html += `<div class="small muted">Thresholds: <span class="mono">${esc(JSON.stringify(tg.thresholds))}</span></div>`;
  html += `<h3>Time-headway distribution (s)</h3><div id="tg-hw" class="chart"></div>`;
  if (tg.spacing_stats) html += `<h3>Inter-vehicle distance</h3><table class="tbl"><tbody>${Object.entries(tg.spacing_stats).map(([k, v]) => `<tr><td>${esc(k)}</td><td class="num">${fmtNum(v)}</td></tr>`).join("")}</tbody></table>`;
  const evs = tg.events || [];
  html += `<h3>Potential tailgating events (${evs.length})</h3>` + (evs.length ? `<div style="max-height:260px;overflow:auto"><table class="tbl"><thead><tr><th>Time</th><th>Lead</th><th>Follow</th><th>Dir</th><th class="num">Gap m</th><th class="num">Headway s</th><th class="num">Dur s</th><th>Conf.</th></tr></thead><tbody>${evs.slice(0, 100).map((e) => `<tr title="${esc(e.reason)}"><td class="small">${esc(e.time)}</td><td>${esc(e.lead)}</td><td>${esc(e.follow)}</td><td>${esc(e.direction)}</td><td class="num">${fmtNum(e.gap_m)}</td><td class="num">${fmtNum(e.headway_s)}</td><td class="num">${fmtNum(e.duration_s)}</td><td>${esc(e.confidence)}</td></tr>`).join("")}</tbody></table></div>` : `<div class="empty">No events flagged with current thresholds.</div>`);
  el.innerHTML = html;
  if (tg.headway_hist) histogram($("#tg-hw"), tg.headway_hist.edges, tg.headway_hist.counts, "time headway (s)");
}

function renderProcs(d) {
  const ps = d.live.processes || [];
  $("#proc-table tbody").innerHTML = ps.length ? ps.map((p) => `<tr><td class="mono">${p.pid}</td><td>${esc(p.role)}</td><td class="mono">${esc(p.script)}</td><td>${esc(p.status)}</td><td>${fmtDur(p.running_s)}</td><td class="num">${p.cpu_percent}%</td><td class="num">${p.rss_mb} MB</td></tr>`).join("")
    : `<tr><td colspan="7" class="empty">No pipeline processes running</td></tr>`;
  const g = d.live.gpu || {};
  $("#gpu").innerHTML = g.available
    ? g.gpus.map((x) => `<div class="tile"><div class="tile-label">${esc(x.name)} <span class="muted">(nvidia-smi)</span></div><div class="tile-val">Utilisation ${x.util_percent}% · VRAM ${x.mem_used_mb} / ${x.mem_total_mb} MB · ${x.temp_c} °C</div><div class="bar" style="margin-top:6px"><div class="bar-fill" style="width:${(100 * x.mem_used_mb) / x.mem_total_mb}%"></div></div></div>`).join("")
    : `<div class="empty">${esc(g.reason || "GPU monitoring unavailable")}</div>`;
}

function renderErrors(d) {
  const s = d.status;
  const open = (s.errors || []).filter((e) => !e.resolved);
  const resolved = (s.errors || []).filter((e) => e.resolved).slice(-5);
  const blocked = Object.values(s.phases || {}).filter((p) => p.status === "BLOCKED" || p.status === "FAILED");
  const notes = d.live.notes || [];
  const warns = (s.warnings || []).slice(-8).reverse();
  let h = "";
  if (!open.length && !blocked.length && !notes.length) h += `<div class="pill pill-ok">✔ No open errors or blocked phases</div>`;
  notes.forEach((n) => (h += `<div class="err ${n.level === "warning" ? "warn" : ""}"><b>Live check:</b> ${esc(n.msg)}</div>`));
  open.forEach((e) => (h += `<div class="err"><b>${esc(e.script)}</b> (phase ${esc(e.phase)}) · ${fmtDT(e.t)}<div>${esc(e.error)}</div><div class="sug">Recommended action: ${esc(e.suggestion)}</div>${e.traceback ? `<details><summary>traceback</summary><pre>${esc(e.traceback)}</pre></details>` : ""}</div>`));
  blocked.forEach((p) => (h += `<div class="err warn"><b>Phase ${p.id} ${esc(p.name)}</b> — ${esc(p.status)}${p.message ? `: ${esc(p.message)}` : ""}</div>`));
  if (warns.length) h += `<h3>Warnings</h3>` + warns.map((w) => `<div class="err warn small">${fmtT(w.t)} · ${esc(w.msg)}</div>`).join("");
  if (resolved.length) h += `<h3>Resolved</h3>` + resolved.map((e) => `<div class="err resolved small">${esc(e.script)}: ${esc(e.error)} <span class="muted">(resolved ${fmtT(e.resolved)})</span></div>`).join("");
  $("#err-body").innerHTML = h;
}

function renderFiles(d) {
  const f = d.live.files || {};
  const files = f.files || [];
  const cats = ["All", ...Object.keys(f.counts || {}).sort()];
  $("#files-meta").textContent = f.scanned ? `(${f.total_files} files, scanned ${fmtT(f.scanned)}; metadata only)` : "(first scan pending)";
  $("#file-filters").innerHTML = cats.map((c) => `<button type="button" aria-pressed="${c === fileFilter}" data-cat="${esc(c)}">${esc(c)}${c !== "All" ? ` · ${f.counts[c].files}` : ""}</button>`).join("");
  const shown = files.filter((x) => fileFilter === "All" || x.category === fileFilter).slice(0, 150);
  $("#file-table tbody").innerHTML = shown.map((x) => `<tr><td class="mono">${esc(x.name)}${x.new_since_monitor_start ? ' <span class="tag">new</span>' : ""}</td><td class="mono muted">${esc(x.dir)}</td><td class="small">${esc(x.category)}</td><td class="small">${fmtDT(x.mtime)}</td><td class="num">${fmtBytes(x.size)}</td><td>${x.state === "complete" ? '<span class="check-ok small">✔ complete</span>' : '<span class="small" style="color:var(--warning)">● being written</span>'}</td></tr>`).join("")
    || `<tr><td colspan="6" class="empty">No files</td></tr>`;
  const ip = d.live.input_pcap;
  if (ip) $("#file-table tbody").insertAdjacentHTML("afterbegin", `<tr><td class="mono">${esc(ip.path.split(/[\\/]/).pop())} <span class="tag">input · read-only</span></td><td class="mono muted">../ (workspace root)</td><td class="small">Raw input</td><td class="small">${fmtDT(ip.mtime)}</td><td class="num">${fmtBytes(ip.size)}</td><td class="small muted">not scanned</td></tr>`);
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("#file-filters button");
  if (b) { fileFilter = b.dataset.cat; if (last) renderFiles(last); }
});

const AGENT_STATE = { WORKING: "IN_PROGRESS", DONE: "COMPLETED", BLOCKED: "BLOCKED", IDLE: "NOT_STARTED" };
function renderAgents(d) {
  const reg = (d.status.agents || {}).agents || {};
  const tasks = Object.values((d.status.tasks || {}).tasks || {});
  const ids = Object.keys(reg);
  if (!ids.length) { $("#ag-cards").innerHTML = `<div class="empty">No agents registered</div>`; return; }
  const working = ids.filter((a) => reg[a].state === "WORKING");
  $("#ag-meta").textContent = `(${ids.length} registered · ${working.length} working now: ${working.join(", ") || "none"})`;
  $("#ag-cards").innerHTML = ids.map((a) => {
    const g = reg[a], st = AGENT_STATE[g.state] || "NOT_STARTED";
    return `<div class="tile"><div class="tile-label">${esc(a)} · ${esc(g.name || "")}</div>
      <div style="margin:6px 0">${pill(st, `${STATUS_ICON[st] || ""} ${g.state || "IDLE"}`)}</div>
      <div class="small">${g.tasks_completed ?? 0}/${g.tasks_total ?? 0} tasks done</div>
      ${g.current && g.state === "WORKING" ? `<div class="small">▶ ${esc(g.current)}</div>` : ""}
      ${g.last_note ? `<div class="small muted">${esc(g.last_note).slice(0, 160)}</div>` : ""}
      <div class="small muted">seen ${fmtT(g.last_seen)}</div></div>`;
  }).join("");
  const tstate = (s) => (s === "ASSIGNED" ? "NOT_STARTED" : s);
  $("#task-table tbody").innerHTML = tasks.map((t) => `<tr><td class="mono">${esc(t.id)}</td><td class="mono">${esc(t.agent)}</td><td>${esc(t.title)}</td>
    <td class="mono small">${esc((t.depends_on || []).join(", "))}</td><td>${pill(tstate(t.status), t.status)}</td>
    <td class="small">${fmtT(t.start)}</td><td class="small">${fmtT(t.end)}</td>
    <td class="small">${t.error ? `<span class="check-bad">${esc(t.error)}</span><br>` : ""}${esc(t.note || "")}${t.next_action ? `<br><span class="muted">next: ${esc(t.next_action)}</span>` : ""}</td></tr>`).join("");
}

function render(d) {
  last = d;
  for (const fn of [renderOverview, renderCurrent, renderAgents, renderPhases, renderActivity, renderResults, renderTailgating, renderProcs, renderErrors, renderFiles]) {
    try { fn(d); } catch (err) { console.error(fn.name, err); }
  }
}

async function refresh() {
  countdown = REFRESH_S;
  try {
    const r = await fetch("/api/status", { cache: "no-store" });
    if (!r.ok) throw new Error(r.status);
    render(await r.json());
    $("#conn").className = "pill pill-ok";
    $("#conn").textContent = "● live · " + new Date().toLocaleTimeString([], { hour12: false });
  } catch (e) {
    $("#conn").className = "pill pill-bad";
    $("#conn").textContent = "✖ server unreachable — retrying";
  }
}
$("#refresh-btn").addEventListener("click", refresh);
setInterval(() => {
  countdown -= 1;
  if (countdown <= 0) refresh();
  $("#countdown").textContent = countdown;
}, 1000);
refresh();
