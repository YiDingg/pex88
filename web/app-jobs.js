/* PEX88 job cards, dialogs and details (loaded before app.js). */
function tickElapsed() {
  document.querySelectorAll("#jobs .job").forEach((el) => {
    // Only running jobs get a live elapsed string; finished cards are static.
    if (!el.querySelector(".progress-est")) return;
    const span = el.querySelector(".job-elapsed");
    if (!span) return;
    const start = Date.parse(el.dataset.started || "");
    if (isNaN(start)) return;
    const end = el.dataset.finished ? Date.parse(el.dataset.finished) : Date.now();
    if (isNaN(end)) return;
    span.textContent = "Elapsed " + fmtDuration(end - start);
  });
}

function fmtDuration(ms) {
  const total = Math.max(0, Math.floor(ms / 1000));
  if (total < 60) return total + "s";
  const m = Math.floor(total / 60);
  const s = total % 60;
  if (m < 60) return m + "m " + String(s).padStart(2, "0") + "s";
  const h = Math.floor(m / 60);
  return h + "h " + String(m % 60).padStart(2, "0") + "m";
}

function displayPct(j) {
  const real = Number(j.progress) || 0;
  const est = Number(j.progress_est);
  return Math.max(0, Math.min(100, isFinite(est) ? Math.max(real, est) : real));
}

function fmtShortDuration(ms) {
  const total = Math.max(0, Math.round(ms / 1000));
  if (total < 60) return total + "s";
  const m = Math.floor(total / 60);
  const s = total % 60;
  if (m < 60) return m + "m" + String(s).padStart(2, "0") + "s";
  const h = Math.floor(m / 60);
  return h + "h" + String(m % 60).padStart(2, "0") + "m";
}

function stageProgressText(j) {
  const pct = displayPct(j);
  if (j.status !== "running" || !j.stage_frac) {
    return stageLabel(j.stage) + " | " + Math.round(pct) + "%";
  }
  const frac = Math.max(0, Math.min(1, Number(j.stage_frac) || 0));
  let text = "Step: " + Math.round(frac * 100) + "% of " + stageLabel(j.stage);
  const parts = [];
  const elapsed = Number(j.stage_elapsed_sec);
  if (isFinite(elapsed) && elapsed > 0) parts.push(fmtShortDuration(elapsed * 1000) + " EL");
  const eta = Number(j.eta_sec);
  if (isFinite(eta) && eta > 0) parts.push("~" + fmtShortDuration(eta * 1000) + " LE");
  if (parts.length) text += " (" + parts.join(", ") + ")";
  return text;
}

function elapsedText(j) {
  if (!j.started) return "";
  const start = Date.parse(j.started);
  if (isNaN(start)) return "";
  const final = j.status === "done" || j.status === "failed" || j.status === "cancelled";
  const end = final && j.finished ? Date.parse(j.finished) : Date.now();
  if (isNaN(end)) return "";
  return "Elapsed " + fmtDuration(end - start);
}

const TECH_SHORT = { gf45: "GF45", t28: "T28", t12: "T12", gf22: "GF22" };

function jobSpecText(j) {
  const spec = j.spec || {};
  const techId = spec.technology || "gf45";
  const tech = TECH_SHORT[techId] ||
    ((state.config.technologies || []).find((t) => t.id === techId) || {}).label || techId;
  const fmt = VIEW_TYPE_TAGS[spec.format || "dspf"] || spec.format || "dspf";
  const level = LEVEL_TAGS[spec.level || "transistor"] || spec.level || "tran";
  const corner = spec.corner || "nominal";
  let temp = Number(spec.temp);
  if (!isFinite(temp)) temp = 27;
  const t = Math.trunc(temp);
  const tempText = (t < 0 ? "n" : "p") + Math.abs(t) + "C";
  return "/" + [tech, fmt, level, corner, tempText].join("/");
}

function updateTitleBar(title) {
  const wrap = title.closest(".job-title-wrap");
  if (!wrap) return;
  const thumb = wrap.querySelector(".job-scroll-thumb");
  if (!thumb) return;
  const max = title.scrollWidth - title.clientWidth;
  wrap.classList.toggle("scrollable", max > 1);
  if (max <= 1) return;
  const track = title.clientWidth;
  const width = Math.max(18, Math.round(track * track / Math.max(1, title.scrollWidth)));
  const left = Math.round((title.scrollLeft / max) * (track - width));
  thumb.style.width = width + "px";
  thumb.style.transform = "translateX(" + left + "px)";
}

function wireTitleBar(title) {
  updateTitleBar(title);
  title.addEventListener("scroll", () => updateTitleBar(title), { passive: true });
}

function hasParasiticSource(j) {
  const netlist = (j.outputs && j.outputs.netlist) || "";
  return /\.(dspf|spf)$/i.test(netlist);
}

function autoPlanLine(j) {
  const spec = j.spec || {};
  if (!spec.auto_schrc_plan) return "";
  const state = j.auto_plan_state || "queued";
  if (!j.auto_plan_state && j.status !== "done") return "";
  let text = "schrc plan: ";
  if (state === "running") {
    text += "running";
    if (j.auto_plan_total) {
      text += " " + (j.auto_plan_done || 0) + "/" + j.auto_plan_total + " nets";
    } else if (j.auto_plan_current) {
      text += " · " + j.auto_plan_current;
    }
  } else if (state === "ready") {
    text += "ready";
  } else if (state === "failed") {
    text += "failed (" + (j.auto_plan_error || "unknown") + ")";
  } else if (state === "skipped") {
    text += "skipped";
  } else {
    text += "queued";
  }
  const cls = state === "failed" ? " bad" : (state === "ready" ? " ok" : "");
  return '<div class="job-autoplan' + cls + '">' + esc(text) + "</div>";
}

const JOB_PAGE = 40;

function renderJobs() {
  const box = $("jobs");
  if (!state.jobs.length) {
    box.innerHTML = '<div class="empty">No jobs yet. Fill in the form and click Start extraction.</div>';
    return;
  }
  const shown = state.showAllJobs ? state.jobs : state.jobs.slice(0, JOB_PAGE);
  const more = state.jobs.length > JOB_PAGE
    ? '<div class="jobs-more"><button type="button" data-act="showall">' +
      (state.showAllJobs ? "Show latest " + JOB_PAGE
                         : "Show all " + state.jobs.length + " jobs") +
      '</button></div>'
    : "";
  const scrolls = {};
  box.querySelectorAll(".job").forEach((el) => {
    const rec = {};
    const title = el.querySelector(".job-title");
    if (title) rec.title = title.scrollLeft;
    const path = el.querySelector(".job-path");
    if (path) rec.path = path.scrollLeft;
    scrolls[el.dataset.id] = rec;
  });
  box.innerHTML = shown.map((j) => {
    const status = j.status || "queued";
    const pct = Math.max(0, Math.min(100, j.progress || 0));
    const estPct = displayPct(j);
    const sel = state.selected === j.id ? " selected" : "";
    const cell = j.cell || (j.spec && j.spec.cell) || "";
    const specText = jobSpecText(j);
    const task = j.task_dir || " (preparing)";
    const cancel = (status === "queued" || status === "running")
      ? '<button type="button" data-act="cancel" data-id="' + esc(j.id) + '">Cancel</button>' : "";
    return '<div class="job ' + esc(status) + sel + '" data-id="' + esc(j.id) + '"' +
      ' data-started="' + esc(j.started || "") + '"' +
      ' data-finished="' + esc((j.status === "done" || j.status === "failed" || j.status === "cancelled")
        ? (j.finished || "") : "") + '">' +
      '<div class="job-top"><span class="job-title-wrap"><span class="job-title" title="' + esc(cell) + '">' +
      '<span class="job-cell">' + esc(cell) + '</span></span>' +
      '<span class="job-scroll" aria-hidden="true"><span class="job-scroll-thumb"></span></span></span>' +
      '<span class="job-badges"><span class="badge ' + esc(status) + '">' + esc(statusLabel(status)) + '</span>' +
      (j.postsim_view || j.dspf_view
        ? '<span class="badge view" title="' + esc(j.postsim_view_path || j.dspf_view_path || "") + '">' +
          esc(j.postsim_view_type || "DSPF") + ' = ' + esc(j.postsim_view || j.dspf_view) + '</span>'
        : "") + '</span></div>' +
      '<div class="job-meta"><span class="job-meta-left"><span class="job-id">' + esc(j.id) +
      '</span><span class="job-spec">' + esc(specText) + '</span></span>' +
      '<span class="job-meta-right" title="Estimated progress for the current stage">' +
      esc(stageProgressText(j)) + '</span></div>' +
      '<div class="job-path" title="' + esc(task) + '">' + esc(task) + '</div>' +
      autoPlanLine(j) +
      '<div class="progress"><span class="progress-real" style="width:' + pct + '%"></span>' +
      ((status === "queued" || status === "running" || status === "cancelling")
        ? '<span class="progress-est" style="left:' + pct + '%;width:' +
          Math.max(0, estPct - pct) + '%"></span>'
        : '') + '</div>' +
      '<div class="job-actions"><button type="button" data-act="log" data-id="' + esc(j.id) + '">Log</button>' +
      '<button type="button" data-act="copy" data-id="' + esc(j.id) + '">Copy path</button>' +
      '<button type="button" data-act="open" data-id="' + esc(j.id) + '">Open folder</button>' +
      '<button type="button" data-act="apply" data-id="' + esc(j.id) + '">Apply setup</button>' +
      '<button type="button" data-act="details" data-id="' + esc(j.id) + '">View details</button>' +
      (status === "done" && hasParasiticSource(j)
        ? '<button type="button" data-act="parasitics" data-id="' + esc(j.id) + '">View RC results</button>' +
          '<button type="button" data-act="reduction" data-id="' + esc(j.id) + '">Generate schematic with RC</button>'
        : "") +
      (status === "done"
        ? '<button type="button" data-act="createview" data-id="' + esc(j.id) + '">Create post-view</button>'
        : "") + cancel +
      (elapsedText(j)
        ? '<span class="job-elapsed" title="Started ' + esc(j.started || "") + '">' +
          esc(elapsedText(j)) + '</span>'
        : "") + '</div>' +
      '</div>';
  }).join("") + more;
  box.querySelectorAll(".job").forEach((el) => {
    const rec = scrolls[el.dataset.id] || {};
    const title = el.querySelector(".job-title");
    const path = el.querySelector(".job-path");
    if (title && rec.title) title.scrollLeft = rec.title;
    if (path && rec.path) path.scrollLeft = rec.path;
    if (title) wireTitleBar(title);
  });
}

function jobsStructure(jobs) {
  return JSON.stringify(jobs.map((j) => [j.id, j.status, j.stage,
    j.postsim_view || j.dspf_view || "",
    j.postsim_view_path || j.dspf_view_path || "",
    j.auto_plan_state || "", j.auto_plan_done || 0, j.auto_plan_total || 0,
    j.auto_plan_current || "", j.auto_plan_error || "",
    j.cell || "", j.task_dir || ""]));
}

function updateJobProgress() {
  const byId = new Map(state.jobs.map((j) => [j.id, j]));
  document.querySelectorAll(".job").forEach((el) => {
    const job = byId.get(el.dataset.id);
    if (!job) return;
    const pct = Math.max(0, Math.min(100, job.progress || 0));
    const estPct = displayPct(job);
    const bar = el.querySelector(".progress-real");
    if (bar) bar.style.width = pct + "%";
    const est = el.querySelector(".progress-est");
    if (est) {
      const live = job.status === "queued" || job.status === "running"
        || job.status === "cancelling";
      est.style.left = pct + "%";
      est.style.width = (live ? Math.max(0, estPct - pct) : 0) + "%";
    }
    const meta = el.querySelector(".job-meta-right");
    if (meta) meta.textContent = stageProgressText(job);
    const span = el.querySelector(".job-elapsed");
    if (span) {
      const text = elapsedText(job);
      if (text) span.textContent = text;
    }
  });
}

async function refreshJobs() {
  try {
    const jobs = await api("/api/jobs");
    const sig = jobsStructure(jobs);
    state.jobs = jobs;
    // Rebuilding the job cards would destroy an active text selection.
    if (selectionInside($("jobs")) || selectionInside($("log"))) return;
    if (sig !== state.jobsSig) {
      state.jobsSig = sig;
      renderJobs();
    } else {
      updateJobProgress();
    }
    if (state.selected) {
      const j = state.jobs.find((x) => x.id === state.selected);
      if (j) $("log-title").textContent = j.id + " | " + statusLabel(j.status) + " | " + stageLabel(j.stage);
    }
  } catch (e) {
    // Ignore while the service is starting.
  }
}

function selectJob(id) {
  state.selected = id;
  state.logOffset = 0;
  state.logText = "";
  $("log").textContent = "Loading log...";
  renderJobs();
  pollLog(true);
}

async function pollLog(force) {
  if (!state.selected) return;
  try {
    const data = await api("/api/jobs/" + encodeURIComponent(state.selected) + "/log?offset=" + state.logOffset);
    if (data.text) {
      // Keep the current selection; resume appending after it is cleared.
      if (selectionInside($("log"))) return;
      state.logText += data.text;
      const pre = $("log");
      pre.textContent = state.logText;
      if ($("follow").checked) pre.scrollTop = pre.scrollHeight;
    } else if (force && !state.logText) {
      $("log").textContent = " (no log yet)";
    }
    state.logOffset = data.offset || state.logOffset;
    if (data.status) {
      const j = state.jobs.find((x) => x.id === state.selected);
      if (j) $("log-title").textContent = j.id + " | " + statusLabel(data.status) + " | " + stageLabel(j.stage);
    }
  } catch (e) {
    if (force) $("log").textContent = "Failed to read log: " + e.message;
  }
}

async function cancelJob(id) {
  if (!confirm("Cancel this job? The running command will be terminated.")) return;
  try {
    await api("/api/jobs/" + encodeURIComponent(id) + "/cancel", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    await refreshJobs();
  } catch (e) {
    alert("Cancel failed: " + e.message);
  }
}

async function copyTask(id) {
  const j = state.jobs.find((x) => x.id === id);
  if (!j || !j.task_dir) return;
  try {
    await navigator.clipboard.writeText(j.task_dir);
    setMsg("Copied: " + j.task_dir, "ok");
  } catch (e) {
    setMsg("Copy failed; select the path manually: " + j.task_dir, "error");
  }
}

async function openFolder(id) {
  const j = state.jobs.find((x) => x.id === id);
  if (!j || !j.task_dir) return;
  try {
    await api("/api/jobs/" + encodeURIComponent(id) + "/open-folder", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: "{}",
    });
    setMsg("Opened folder: " + j.task_dir, "ok");
  } catch (e) {
    setMsg("Open folder failed: " + e.message, "error");
  }
}

const VIEW_TYPE_TAGS = { dspf: "dspf", spectre: "spectre", calibreview: "calibre" };
const LEVEL_TAGS = { gate: "gate", transistor: "tran" };

function defaultViewName(spec) {
  spec = spec || {};
  const tech = spec.technology || "gf45";
  const fmt = spec.format || "dspf";
  const parts = ["pex88", VIEW_TYPE_TAGS[fmt] || fmt];
  // Every technology labels its level, GF45 included (its single level is
  // transistor, so an old spec without one still gets the "tran" tag).
  let level = spec.level;
  if (tech === "gf45" && !level) level = "transistor";
  const tag = LEVEL_TAGS[level || ""];
  if (tag) parts.push(tag);
  parts.push(String(spec.corner || "nominal").replace(/[^A-Za-z0-9_]/g, "_"));
  let temp = Number(spec.temp);
  if (!isFinite(temp)) temp = 27;
  const t = Math.trunc(temp);
  parts.push((t < 0 ? "n" : "p") + Math.abs(t) + "C");
  return parts.join("_");
}

function viewTypeLabel(spec) {
  spec = spec || {};
  const fmt = (spec.format || "dspf").toUpperCase();
  return fmt === "CALIBREVIEW" ? "CALIBRE" : fmt;
}

function openCreateView(id) {
  const j = state.jobs.find((x) => x.id === id);
  if (!j) return;
  state.viewJob = id;
  const spec = j.spec || {};
  $("view-cell").textContent = j.cell || spec.cell || "";
  $("view-lib").value = spec.lib || "";
  $("view-cdslib").value = spec.cdslib || fullPath($("cdslib")) || "";
  $("view-name").value = defaultViewName(spec);
  $("view-type").value = viewTypeLabel(spec);
  $("view-msg").textContent = "";
  $("view-msg").className = "hint";
  resetViewWarn();
  $("view-modal").hidden = false;
  $("view-name").focus();
}

function closeCreateView() {
  const modal = $("view-modal");
  if (modal) modal.hidden = true;
}

function askModal(title, text, okLabel, opts) {
  return new Promise((resolve) => {
    opts = opts || {};
    $("ask-heading").textContent = title;
    $("ask-text").textContent = text;
    $("ask-ok").textContent = okLabel || "Continue";
    const input = $("ask-input");
    input.hidden = !opts.input;
    input.value = opts.input ? (opts.value || "") : "";
    $("ask-modal").hidden = false;
    state.askResolve = resolve;
    (opts.input ? input : $("ask-cancel")).focus();
  });
}

function closeAskModal(ok) {
  const m = $("ask-modal");
  if (m) m.hidden = true;
  const input = $("ask-input");
  const value = ok ? (input.hidden ? "" : input.value) : null;
  if (state.askResolve) {
    const fn = state.askResolve;
    state.askResolve = null;
    fn(value);
  }
}

/*
 * Shared overwrite confirmation.  Both the post-sim view and the reduced-RC
 * view open this dialog when the target view already exists; it renders the
 * old pex88_info.json next to this run's settings so the changed fields are
 * visible before anything is replaced.  Resolves true only on Overwrite.
 */
function overwriteModal(info, opts) {
  opts = opts || {};
  return new Promise((resolve) => {
    $("overwrite-heading").textContent = opts.title || "View already exists";
    $("overwrite-text").textContent = opts.text || "";
    const meta = $("overwrite-meta");
    if (window.PexMeta) {
      window.PexMeta.render(meta, info);
    } else {
      meta.innerHTML = "";
      meta.hidden = true;
    }
    $("overwrite-ok").textContent = opts.okLabel || "Overwrite";
    $("overwrite-modal").hidden = false;
    state.overwriteResolve = resolve;
    $("overwrite-cancel").focus();
  });
}

function closeOverwriteModal(ok) {
  const m = $("overwrite-modal");
  if (m) m.hidden = true;
  if (state.overwriteResolve) {
    const fn = state.overwriteResolve;
    state.overwriteResolve = null;
    fn(!!ok);
  }
}

async function resolveLibPowerNets(spec) {
  const NL = String.fromCharCode(10);
  const first = await askModal("POWER_GROUND_NETS is empty",
    [
      "No power or ground nets are filled in, which may cause",
      "unexpected extraction results in StarRC.",
      "",
      "PEX88 will auto-detect them from the exported CDL, and the",
      "detected list also appears in View details.",
      "",
      "Continue to export CDL and check auto-detection results?",
    ].join(NL),
    "Export CDL and auto-detect");
  if (first === null) return null;
  setMsg("Exporting CDL and detecting power/ground nets...", "");
  let data;
  try {
    data = await api("/api/export-cdl", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ technology: spec.technology, cell: spec.cell, lib: spec.lib,
                             view: spec.view, cdl_view: spec.cdl_view,
                             cdslib: spec.cdslib, out_root: spec.out_root }),
    });
  } catch (e) {
    setMsg("CDL export failed: " + e.message, "error");
    return null;
  }
  const nets = (data.power_nets || []).join(" ");
  const edited = await askModal("Auto-detected power/ground nets",
    [
      "Exported CDL:",
      data.cdl,
      "",
      "Detected nets: " + (nets || "(none)"),
      suspectNote(data).trim(),
      "Edit the list if needed (space separated), then continue.",
    ].join(NL),
    "Checked and continue", { input: true, value: nets });
  if (edited === null) return null;
  return edited.trim();
}

async function resolveFilePowerNets(spec) {
  const NL = String.fromCharCode(10);
  const first = await askModal("POWER_GROUND_NETS is empty",
    [
      "No power or ground nets are filled in, which may cause",
      "unexpected extraction results in StarRC.",
      "",
      "PEX88 will auto-detect them from the CDL you selected, and the",
      "detected list also appears in View details.",
      "",
      "Continue to auto-detection and review the result?",
    ].join(NL),
    "Auto-detect from CDL");
  if (first === null) return null;
  setMsg("Detecting power/ground nets from CDL...", "");
  let data;
  try {
    data = await api("/api/detect", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ cdl: spec.cdl, cell: spec.cell || null }),
    });
  } catch (e) {
    setMsg("Power/ground detection failed: " + e.message +
           ". Fill POWER_GROUND_NETS manually.", "error");
    $("power_nets").focus();
    return null;
  }
  const nets = (data.power_nets || []).join(" ");
  const edited = await askModal("Auto-detected power/ground nets",
    [
      "CDL:",
      spec.cdl,
      "",
      "Detected nets: " + (nets || "(none)"),
      suspectNote(data).trim(),
      "Edit the list if needed (space separated), then continue.",
    ].join(NL),
    "Checked and continue", { input: true, value: nets });
  if (edited === null) return null;
  return edited.trim();
}

function showOkModal(title, text) {
  $("ok-heading").textContent = title;
  $("ok-text").textContent = text;
  $("ok-modal").hidden = false;
  $("ok-close").focus();
}

function closeOkModal() {
  const m = $("ok-modal");
  if (m) m.hidden = true;
  if (state.closeViewOnOk) {
    state.closeViewOnOk = false;
    closeCreateView();
  }
}

function resetViewWarn() {
  const btn = $("view-create-btn");
  if (btn) { btn.textContent = "Create view"; btn.classList.remove("danger"); }
}

async function createSpfView() {
  const id = state.viewJob;
  if (!id) return;
  const lib = $("view-lib").value.trim();
  const cdslib = $("view-cdslib").value.trim();
  const viewName = $("view-name").value.trim();
  const msg = $("view-msg");
  if (!lib) { msg.textContent = "Library is required."; msg.className = "hint error"; return; }
  if (!cdslib) { msg.textContent = "cds.lib path is required."; msg.className = "hint error"; return; }
  if (!viewName) { msg.textContent = "View name is required."; msg.className = "hint error"; return; }
  const btn = $("view-create-btn");
  btn.disabled = true;
  const label = btn.textContent;
  btn.textContent = "Checking...";
  try {
    let overwrite = false;
    const info = await api("/api/jobs/" + encodeURIComponent(id) + "/check-view", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ lib, cdslib, view_name: viewName }),
    });
    if (info.exists) {
      btn.textContent = label;
      const ok = await overwriteModal(info, {
        text: info.lib + "/" + info.cell + "/" + info.view_name +
          " already holds a view (" + (info.mtime || "unknown time") + ", " +
          Math.round((info.size || 0) / 1024) + " KB). Overwriting replaces its " +
          "netlist file and master.tag in " + info.view_path + ".",
        okLabel: "Overwrite view",
      });
      if (!ok) {
        msg.textContent = "Overwrite cancelled; the existing view was left untouched.";
        msg.className = "hint";
        return;
      }
      overwrite = true;
    }
    btn.textContent = "Creating...";
    const data = await api("/api/jobs/" + encodeURIComponent(id) + "/create-view", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ lib, cdslib, view_name: viewName,
                             overwrite: overwrite }),
    });
    const port = data.port_order || {};
    const portLine = (port.reordered && port.dspf && port.cdl)
      ? "Ports reordered to CDL: " + port.dspf.join(" ") + " -> " + port.cdl.join(" ")
      : (port.checked ? "Port order OK: " + port.cdl.join(" ")
                      : "Port order check skipped: " + (port.reason || "not a DSPF view"));
    const adeLine = data.view_kind === "oa"
      ? "ADE view: netlist.oa (instantiable)"
      : (data.ade_ready === false
          ? "ADE view: text only (" + (data.ade_error || "fallback") + ")"
          : "");
    msg.textContent = "Created " + data.view_type + " view " + data.lib + "/" + data.cell + "/" +
      data.view_name + " (" + Math.round((data.size || 0) / 1024) + " KB). " +
      (port.reordered ? "Ports reordered to CDL order." : "");
    msg.className = "hint ok";
    state.closeViewOnOk = true;
    showOkModal(data.view_type + " view created", [
      data.lib + "/" + data.cell + "/" + data.view_name,
      data.view_path,
      Math.round((data.size || 0) / 1024) + " KB",
      portLine,
      adeLine,
    ].filter(Boolean).join(String.fromCharCode(10)));
    resetViewWarn();
  } catch (e) {
    msg.textContent = "Create view failed: " + e.message;
    msg.className = "hint error";
  } finally {
    btn.disabled = false;
    btn.textContent = label === "Checking..." ? "Create view" : label;
  }
}

const browseState = { path: "", parent: "", selected: "", target: "cdslib", mode: "file" };

const BROWSE_TITLES = {
  gds: "Select GDS file",
  cdl: "Select CDL file",
  cdslib: "Select cds.lib",
  out_root: "Select output folder",
};

async function browseTo(path, fallback) {
  const list = $("browse-list");
  const msg = $("browse-msg");
  msg.textContent = "Loading...";
  msg.className = "hint";
  try {
    const data = await api("/api/browse?path=" + encodeURIComponent(path || ""));
    browseState.path = data.path;
    browseState.parent = data.parent || "";
    browseState.selected = "";
    $("browse-path").value = data.path;
    $("browse-use").disabled = browseState.mode !== "dir";
    const rows = [];
    if (data.parent && data.parent !== data.path) {
      rows.push('<div class="browse-row dir" data-dir="1" data-path="' + esc(data.parent) +
        '"><span class="browse-icon">&#9664;</span> ..</div>');
    }
    for (const e of data.entries || []) {
      const cls = e.dir ? "dir" : ("file" + (e.lib ? " lib" : ""));
      const icon = e.dir ? "&#9654;" : (e.lib ? "&#9679;" : "&#9675;");
      rows.push('<div class="browse-row ' + cls + '" data-dir="' + (e.dir ? "1" : "0") +
        '" data-path="' + esc(e.path) + '" title="' + esc(e.path) + '">' +
        '<span class="browse-icon">' + icon + '</span> ' + esc(e.name) +
        (e.dir ? "/" : "") + (e.size ? '<span class="browse-size">' + esc(e.size) + "</span>" : "") +
        "</div>");
    }
    list.innerHTML = rows.join("") || '<div class="empty">Empty directory</div>';
    msg.textContent = "";
  } catch (e) {
    if (fallback && fallback !== path) {
      browseTo(fallback);
      return;
    }
    list.innerHTML = "";
    msg.textContent = "Browse failed: " + e.message;
    msg.className = "hint error";
  }
}

function defaultBrowseStart(id) {
  const cfg = state.config || {};
  const out = String(cfg.out_root || "");
  if (out.charAt(0) === "/") {
    return id === "out_root" ? out : (out.replace(/\/[^/]*$/, "") || "/");
  }
  return "/work/" + (cfg.user || "");
}

function openBrowse(target) {
  const id = typeof target === "string" && target ? target : "cdslib";
  const el = $(id);
  if (!el) return;
  browseState.target = id;
  browseState.mode = id === "out_root" ? "dir" : "file";
  const cur = fullPath(el).trim();
  let start = defaultBrowseStart(id);
  let fallback = "";
  if (cur.charAt(0) === "/") {
    if (browseState.mode === "dir") {
      start = cur;
      fallback = cur.replace(/\/[^/]*$/, "") || "/";
    } else {
      start = cur.replace(/\/[^/]*$/, "") || "/";
    }
  }
  if (start === fallback) fallback = "/";
  $("browse-heading").textContent = BROWSE_TITLES[id] || "Select file";
  $("browse-use").textContent = browseState.mode === "dir" ? "Use this folder" : "Use this file";
  $("browse-use").disabled = true;
  $("browse-modal").hidden = false;
  browseTo(start, fallback);
}

function closeBrowse() {
  const m = $("browse-modal");
  if (m) m.hidden = true;
}

function useBrowsedPath() {
  const value = browseState.mode === "dir"
    ? (browseState.path || $("browse-path").value)
    : browseState.selected;
  if (!value) return;
  setPath(browseState.target, value);
  closeBrowse();
  savePrefsNow(false);
}

function closeDetails() {
  const modal = $("details-modal");
  if (modal) modal.hidden = true;
}

function renderDetails(data) {
  const job = data.job || {};
  const body = $("details-body");
  let html = '<div class="job-meta"><span class="job-id">' + esc(job.id) + '</span>' +
    '<span>' + esc(statusLabel(job.status)) + ' | ' + esc(stageProgressText(job)) +
    '</span></div>' +
    '<div class="job-path" title="' + esc(job.task_dir || "") + '">' + esc(job.task_dir || "") + '</div>';
  if (job.error) html += '<p class="hint error">' + esc(job.error) + '</p>';
  html += '<ol class="steps">';
  (data.steps || []).forEach((step, idx) => {
    const st = step.status || "pending";
    const failedHere = data.failure && data.failure.step === step.id && st === "failed";
    const helpBtn = failedHere
      ? ' <button type="button" class="ghost small help-toggle" data-help="' + esc(step.id) + '" aria-expanded="false">Open help <span class="tri">&#9656;</span></button>'
      : "";
    const rcBtn = step.action === "rc_schematic"
      ? ' <button type="button" class="ghost small" data-rc-open="' +
        esc(job.id) + '">Open</button>'
      : step.action === "postsim"
      ? ' <button type="button" class="ghost small" data-view-open="' +
        esc(job.id) + '">Open</button>' : "";
    html += '<li class="step ' + esc(st) + '" data-step-id="' + esc(step.id) + '">' +
      '<span class="step-name">' + (idx + 1) + '. ' + esc(step.label) + '</span>' +
      '<span class="badge ' + esc(st) + '">' + esc(statusLabel(st)) + '</span>' +
      '<span class="step-time">' + esc(step.time || "") + '</span>' +
      '<span class="step-detail">' + esc(step.detail || "") +
        '<span class="step-cpu"></span>' + rcBtn + helpBtn + '</span>';
    if (failedHere) {
      const f = data.failure;
      html += '<div class="step-help" id="help-' + esc(step.id) + '" hidden>' +
        '<h3>Likely cause</h3><p>' + esc(f.likely) + '</p>' +
        (f.cause_id ? '<p class="hint">Cause ID: ' + esc(f.cause_id) +
          ' · KB v' + esc(f.kb_version == null ? "?" : f.kb_version) + '</p>' : '') +
        '<h3>Common causes</h3><ul>' +
        (f.causes || []).map((c) => '<li>' + esc(c) + '</li>').join("") + '</ul>' +
        '<h3>Key log excerpt</h3><pre>' + esc(f.excerpt || "(no excerpt)") + '</pre>' +
        '</div>';
    }
    html += '</li>';
  });
  html += '</ol>';
  if (data.setup && data.setup.length) {
    html += '<div class="details-block"><h3>Setup</h3><table class="kv">' +
      data.setup.map((r) => '<tr><td class="k">' + esc(r.label) + '</td>' +
        '<td class="v' + (r.mono ? ' mono' : '') + '">' + esc(r.value == null ? "" : r.value) +
        '</td></tr>').join("") + '</table></div>';
  }
  if (data.outputs && data.outputs.length) {
    const totals = data.totals || {};
    const totalText = totals.files == null ? " (calculating...)" : " (" + totals.files +
      (totals.files === 1 ? " file" : " files") + " · " + (totals.size || "0 B") + ")";
    html += '<div class="details-block"><h3 id="details-totals">Outputs' + esc(totalText) + '</h3><table class="kv">' +
      data.outputs.map((r) => {
        const sizeText = r.note || (r.exists ? (r.size || "present") : "missing");
        const cls = sizeText.indexOf("\n") >= 0 ? "size multi" : "size";
        return '<tr class="' + (r.exists ? "" : "missing") + '">' +
          '<td class="k">' + esc(r.label) + '</td>' +
          '<td class="v mono">' + esc(r.path) + '</td>' +
          '<td class="' + cls + '">' + esc(sizeText) + '</td></tr>';
      }).join("") + '</table></div>';
  }
  body.innerHTML = html;
  if (data.totals == null && data.job && data.job.id && $("details-totals")) {
    fillTotals(data.job.id);
  }
  if (data.job && data.job.id) fillStepStats(data.job.id);
  body.querySelectorAll("button[data-help]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const box = $("help-" + btn.dataset.help);
      if (!box) return;
      box.hidden = !box.hidden;
      btn.setAttribute("aria-expanded", String(!box.hidden));
      const tri = btn.querySelector(".tri");
      if (tri) tri.innerHTML = box.hidden ? "&#9656;" : "&#9662;";
    });
  });
  if (new URLSearchParams(location.search).get("help") === "1") {
    const first = body.querySelector("button[data-help]");
    if (first) first.click();
  }
}

async function fillStepStats(id) {
  try {
    const data = await api("/api/jobs/" + encodeURIComponent(id) + "/steps");
    document.querySelectorAll("#details-body .step").forEach((row) => {
      const stepId = row.dataset.stepId;
      if (!stepId) return;
      const time = data.times && data.times[stepId];
      if (time) {
        const slot = row.querySelector(".step-time");
        if (slot) slot.textContent = time;
      }
      const cpu = data.cpu && data.cpu[stepId];
      const target = row.querySelector(".step-cpu");
      if (target && cpu) {
        const bits = [];
        if (cpu.max) {
          bits.push("max " + cpu.max + " CPU" + (cpu.max === 1 ? "" : "s"));
        }
        if (cpu.eff != null) {
          bits.push("effective " + Number(cpu.eff).toFixed(1) + " cores");
        }
        target.textContent = bits.length ? "; " + bits.join("; ") : "";
      }
    });
    if (data.excerpt) {
      const pre = document.querySelector("#details-body .step-help pre");
      if (pre && !pre.textContent.trim()) pre.textContent = data.excerpt;
    }
  } catch (e) {
    // Details stay usable without the async stats.
  }
}

async function fillTotals(id) {
  try {
    const totals = await api("/api/jobs/" + encodeURIComponent(id) + "/totals");
    const heading = $("details-totals");
    if (!heading || !totals || totals.files == null) return;
    heading.textContent = "Outputs (" + totals.files +
      (totals.files === 1 ? " file" : " files") + " · " +
      (totals.size || "0 B") + ")";
  } catch (e) {
    const heading = $("details-totals");
    if (heading) heading.textContent = "Outputs";
  }
}

async function showDetails(id) {
  const modal = $("details-modal");
  const body = $("details-body");
  if (!modal || !body) return;
  body.innerHTML = '<p class="hint">Loading details...</p>';
  modal.hidden = false;
  try {
    const data = await api("/api/jobs/" + encodeURIComponent(id) + "/details");
    renderDetails(data);
  } catch (e) {
    body.innerHTML = '<p class="hint error">Failed to load details: ' + esc(e.message) + '</p>';
  }
}

