/* PEX88 form, preferences and API helpers (loaded before app.js). */
const $ = (id) => document.getElementById(id);

const state = {
  mode: "lib",
  technology: "",
  config: {},
  jobs: [],
  showAllJobs: false,
  selected: null,
  logOffset: 0,
  logText: "",
  busy: false,
  viewJob: null,
  overwriteResolve: null,
  closeViewOnOk: false,
  powerConfirmed: false,
  lvs: { virtual_connect: "power_ground" },
  prefillGuard: false,
  prefillTech: "",
};


const PATH_IDS = ["gds", "cdl", "out_root", "cdslib"];

function midEllipsis(s, max) {
  max = max || 48;
  if (!s || s.length <= max) return s || "";
  const head = 20;
  const tail = Math.max(4, max - 26);
  return s.slice(0, head) + "..." + s.slice(-tail);
}

function pathRoom(el) {
  // Consolas at 13 px is about 7.2 px per character. v1.6 used -2; v1.8
  // reserves four extra characters so the trailing ".gds" / ".cdl" stay clear.
  return Math.max(28, Math.floor((el.clientWidth || 340) / 7.2) - 6);
}

function setPath(id, value) {
  const el = $(id);
  if (!el) return;
  const v = value == null ? "" : String(value);
  el.dataset.full = v;
  el.title = v;
  el.value = midEllipsis(v, pathRoom(el));
}

function refreshPaths() {
  PATH_IDS.forEach((id) => {
    const el = $(id);
    if (el && el.dataset.full !== undefined && document.activeElement !== el) {
      el.value = midEllipsis(el.dataset.full, pathRoom(el));
    }
  });
}

function fullPath(el) {
  return el && el.dataset.full !== undefined ? el.dataset.full : (el ? el.value : "");
}

function esc(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

async function api(path, opts) {
  const res = await fetch(path, Object.assign({ credentials: "same-origin" }, opts || {}));
  const text = await res.text();
  let data;
  try { data = text ? JSON.parse(text) : {}; } catch (e) { data = { error: text }; }
  if (!res.ok) throw new Error(data.error || ("HTTP " + res.status));
  return data;
}

function setMsg(text, kind) {
  const el = $("form-msg");
  el.textContent = text || "";
  el.className = "hint" + (kind ? " " + kind : "");
}

function setExtractMsg(text, kind) {
  const el = $("extract-msg");
  if (!el) return;
  el.textContent = text || "";
  el.className = "hint" + (kind ? " " + kind : "");
}

function setMode(mode) {
  state.mode = mode;
  document.querySelectorAll(".tab").forEach((b) => {
    b.classList.toggle("active", b.dataset.mode === mode);
  });
  $("file-fields").hidden = mode !== "file";
  $("lib-fields").hidden = mode !== "lib";
  setTimeout(refreshPaths, 0);
}

function statusLabel(s) {
  return {
    queued: "Queued", running: "Running", done: "Done", failed: "Failed",
    cancelled: "Cancelled", pending: "Pending", skipped: "Skipped",
  }[s] || s;
}
function stageLabel(s) {
  return { queued: "Queued", prepare: "Prepare", lvs: "LVS", query: "Query", starrc: "StarRC", template: "Post-layout template" }[s] || s;
}

async function refreshMemory() {
  const pill = $("mem-pill");
  if (!pill) return null;
  try {
    const m = await api("/api/memory");
    if (m.rss_mb == null) { pill.textContent = "MEM –"; return m; }
    pill.textContent = "MEM " + Math.round(m.rss_mb) + " MB";
    pill.classList.toggle("mem-warn", m.rss_mb >= 800 && m.rss_mb < 1600);
    pill.classList.toggle("mem-high", m.rss_mb >= 1600);
    pill.title = "Web service RSS " + m.rss_mb + " MB · pid " + m.pid +
      " · " + m.running_jobs + " running, " + m.queued_jobs + " queued";
    return m;
  } catch (e) {
    pill.textContent = "MEM ?";
    return null;
  }
}

async function restartService() {
  const btn = $("restart-btn");
  const info = await refreshMemory();
  const busy = info ? (info.running_jobs || 0) + (info.queued_jobs || 0) : 0;
  if (busy) {
    setMsg("Restart is available when all extraction jobs finish.", "error");
    return;
  }
  const msg = "Restart the PEX88 web service? This page reloads when it is back.";
  if (!window.confirm(msg)) return;
  btn.disabled = true;
  btn.textContent = "Restarting…";
  try {
    await api("/api/restart", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: "{}",
    });
  } catch (e) {
    btn.disabled = false;
    btn.textContent = "Restart";
    setMsg("Restart failed: " + e.message, "error");
    return;
  }
  const started = Date.now();
  const timer = setInterval(async () => {
    if (Date.now() - started > 30000) {
      clearInterval(timer);
      btn.disabled = false;
      btn.textContent = "Restart";
      setMsg("Service did not come back within 30 s; check ~/.pex88/logs/web.log", "error");
      return;
    }
    try {
      const current = await api("/api/memory");
      if (info && current.pid === info.pid) return;
      clearInterval(timer);
      location.reload();
    } catch (e) { /* still down */ }
  }, 2000);
}

async function loadConfig() {
  state.config = await api("/api/config");
  const pill = $("server-pill");
  if (pill) {
    const c = state.config;
    let text = "PEX88 " + (c.running_version || "") + " · " + (c.user || "");
    if (c.port) text += " · port " + c.port;
    if (c.installed_version && c.running_version &&
        c.installed_version !== c.running_version) {
      text += " · restart to update";
      pill.title = "Installed " + c.installed_version + ", running " +
        c.running_version + ". Run: pex88 restart";
    }
    pill.textContent = text;
  }
  const select = $("technology");
  select.innerHTML = "";
  for (const tech of state.config.technologies || []) {
    const opt = document.createElement("option");
    opt.value = tech.id;
    opt.textContent = tech.label;
    select.appendChild(opt);
  }
  const ids = (state.config.technologies || []).map((item) => item.id);
  const remembered = state.config.last_technology;
  state.technology = ids.indexOf(remembered) >= 0
    ? remembered
    : (state.config.default_technology || ids[0] || "gf45");
  select.value = state.technology;
  applyTechnology();
}

function currentTechnology() {
  const list = state.config.technologies || [];
  const id = ($("technology") && $("technology").value) || state.technology;
  return list.find((item) => item.id === id) || list[0] || null;
}

function applyTechnology() {
  const tech = currentTechnology();
  if (!tech) return;
  state.technology = tech.id;
  const hint = $("technology-hint");
  hint.textContent = tech.detail;
  hint.className = "hint";
  $("power-field").hidden = !tech.show_power_nets;
  $("temp-field").hidden = !tech.show_temperature;
  const corner = $("corner");
  corner.innerHTML = "";
  for (const value of tech.corners || []) {
    const opt = document.createElement("option");
    opt.value = value;
    const label = (state.config.corner_labels || {})[value];
    opt.textContent = label ? value + " (" + label + ")" : value;
    if (label) opt.title = opt.textContent;
    corner.appendChild(opt);
  }
  corner.value = tech.default_corner || (tech.corners || [])[0] || "nominal";
  for (const key of ["format", "level"]) {
    const select = $(key);
    select.innerHTML = "";
    const items = tech[key + "s"] || [];
    for (const item of items) {
      const opt = document.createElement("option");
      opt.value = item.id;
      opt.textContent = item.label || item.id;
      select.appendChild(opt);
    }
    select.value = tech["default_" + key] || (items[0] && items[0].id) || "";
  }
  $("threads").value = tech.default_threads || state.config.default_threads || 8;
  const savedForm = (state.config.form_last || {})[tech.id] || {};
  if (savedForm.format && (tech.formats || []).some((item) => item.id === savedForm.format)) {
    $("format").value = savedForm.format;
  }
  /* Form memory is per technology. Releases before v0.9.13 saved the implicit
   * default ("transistor") for T28/T12, so that stale value must not hide the
   * new "gate" default; any other saved level still wins. */
  const savedLevel = savedForm.level;
  const staleDefault = savedLevel === "transistor" && tech.default_level === "gate";
  if (savedLevel && !staleDefault && (tech.levels || []).some((item) => item.id === savedLevel)) {
    $("level").value = savedLevel;
  }
  if (savedForm.threads) $("threads").value = savedForm.threads;
  if (savedForm.cell) $("cell").value = savedForm.cell;
  if (savedForm.lib) $("lib").value = savedForm.lib;
  if (savedForm.cdslib) setPath("cdslib", savedForm.cdslib);
  $("auto_plan").checked = savedForm.auto_plan !== false;
  updateAutoPlanField();
  $("temp").value = tech.default_temp != null
    ? tech.default_temp
    : (state.config.default_temp || 27);
  if (savedForm.temp != null) $("temp").value = savedForm.temp;
  setPath("out_root", tech.out_root || state.config.out_root || "");
  const savedLvs = (state.config.lvs_last || {})[tech.id] || {};
  state.lvs = {
    virtual_connect: savedLvs.virtual_connect ||
      (tech.lvs_defaults && tech.lvs_defaults.virtual_connect) || "power_ground",
    lvs_filter: Array.isArray(savedLvs.lvs_filter) ? savedLvs.lvs_filter : [],
  };
  updateLvsSummary();
  if (!state.busy) {
    $("submit-btn").disabled = false;
    $("submit-btn").title = "";
  }
}

function suspectNote(data) {
  const suspects = data.power_suspects || [];
  if (!suspects.length) return "";
  return " Not auto-selected (suspect control/status nets): " +
    suspects.map((c) => c.name + " (" + c.suspect + ")").join(", ") + ".";
}

async function detect() {
  const cdl = fullPath($("cdl")).trim();
  if (!cdl) { setMsg("Enter the CDL path first", "error"); return; }
  try {
    const data = await api("/api/detect", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ cdl, cell: $("cell").value.trim() || null }),
    });
    if (!$("cell").value.trim()) $("cell").value = data.cell;
    const nets = data.power_nets || [];
    $("power_nets").value = nets.join(" ");
    if (nets.length) {
      setMsg("Detected " + (data.pins || []).length + " pins; power nets filled in: " +
             nets.join(" ") + ". Please confirm." + suspectNote(data), "ok");
    } else {
      setMsg("Detected " + (data.pins || []).length +
             " pins but no power/ground nets; fill POWER_GROUND_NETS manually before Start extraction." +
             suspectNote(data), "warn");
    }
  } catch (e) {
    setMsg("Detection failed: " + e.message, "error");
  }
}

async function extractInputs() {
  const btn = $("extract-btn");
  const cell = $("cell").value.trim();
  const lib = $("lib").value.trim();
  const cdslib = fullPath($("cdslib")).trim();
  if (!cell) { setExtractMsg("Cell name is required.", "error"); return; }
  if (!lib) { setExtractMsg("Library is required.", "error"); return; }
  if (!cdslib) { setExtractMsg("cds.lib path is required.", "error"); return; }

  const payload = {
    cell, lib,
    technology: state.technology,
    view: $("view").value.trim() || "layout",
    cdl_view: $("cdl_view").value.trim() || "schematic",
    cdslib,
    out_root: fullPath($("out_root")).trim(),
  };
  btn.disabled = true;
  btn.textContent = "Extracting...";
  setExtractMsg("Running strmout + si (auCdl). This can take a few minutes.", "");
  try {
    const data = await api("/api/extract", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    setPath("gds", data.gds || "");
    setPath("cdl", data.cdl || "");
    $("task_dir").value = data.task_dir || "";
    setMode("file");
    setExtractMsg("");
    setMsg("Extracted to " + data.task_dir + "; review GDS/CDL and click Start extraction.", "ok");
    await detect();
  } catch (e) {
    setExtractMsg("Extraction failed: " + e.message, "error");
  } finally {
    btn.disabled = false;
    btn.textContent = "Extract GDS / CDL";
  }
}

function lvsModeLabel(mode) {
  return (state.config.lvs_labels || {})[mode] || mode;
}

function updateLvsSummary() {
  const mode = (state.lvs || {}).virtual_connect || "power_ground";
  let text = "VC=" + lvsModeLabel(mode);
  if (mode === "power_ground") {
    const nets = ($("power_nets") && $("power_nets").value.trim()) || "VDD VSS";
    text += " (" + nets + ")";
  }
  const filters = (state.lvs || {}).lvs_filter || [];
  if (filters.length) text += " · FILTER: " + filters.join(", ");
  const line = $("lvs-note-line");
  if (line) line.textContent = text;
  const btn = $("lvs-btn");
  if (btn) btn.title = "Virtual connect: " + text;
}

function updateAutoPlanField() {
  const field = $("auto-plan-field");
  if (!field) return;
  field.hidden = $("format").value !== "dspf";
}

function lvsNote(mode) {
  if (mode === "off") return "No name-based merge: every net must be physically connected in the layout.";
  if (mode === "all_nets") return "Merges every same-named net, including signals; this can hide real opens.";
  return "Merges same-named power/ground nets only (POWER_GROUND_NETS above). Matches the buildhost runset.";
}

let prefsTimer = null;
let prefsPending = null;

function prefsBody(rememberTechnology) {
  const tempValue = parseInt($("temp").value, 10);
  const body = {
    technology: state.technology,
    format: $("format").value,
    level: $("level").value,
    threads: parseInt($("threads").value || "0", 10) || null,
    temp: Number.isFinite(tempValue) ? tempValue : null,
    cell: $("cell").value.trim(),
    lib: $("lib").value.trim(),
    cdslib: fullPath($("cdslib")).trim(),
    auto_plan: $("auto_plan").checked,
  };
  if (rememberTechnology) body.remember_technology = true;
  return body;
}

async function sendPrefs(body) {
  try {
    const saved = await api("/api/prefs", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (saved.form_last) state.config.form_last = saved.form_last;
    if (saved.last_technology) state.config.last_technology = saved.last_technology;
  } catch (e) {
    console.warn("Saving form preferences failed:", e.message);
  }
}

function savePrefs(rememberTechnology) {
  // Do not write a pre-filled menu snapshot into the currently selected
  // technology until that technology has been confirmed.
  if (state.prefillGuard) return;
  clearTimeout(prefsTimer);
  prefsPending = prefsBody(rememberTechnology);
  prefsTimer = setTimeout(() => {
    const body = prefsPending;
    prefsPending = null;
    if (body) sendPrefs(body);
  }, 350);
}

// Flush immediately (used after Browse fills a field, where no input event fires).
function savePrefsNow(rememberTechnology) {
  if (state.prefillGuard) return Promise.resolve();
  clearTimeout(prefsTimer);
  prefsPending = null;
  return sendPrefs(prefsBody(rememberTechnology));
}

function setSelectIfValid(id, value) {
  const el = $(id);
  if (!el || value == null || value === "") return;
  if (Array.prototype.some.call(el.options, (opt) => opt.value === String(value))) {
    el.value = String(value);
  }
}

// Fill the New job form from a historical job's spec and remember it for that
// technology. The previous technology's pending edits are flushed first.
function applyJobSetup(jobId) {
  const job = state.jobs.find((item) => item.id === jobId);
  const spec = job && job.spec;
  if (!spec) {
    setMsg("This job has no saved setup.", "error");
    return;
  }
  const tech = (state.config.technologies || []).find((t) => t.id === spec.technology);
  if (!tech) {
    setMsg("Unknown technology in this job: " + (spec.technology || "?"), "error");
    return;
  }
  clearTimeout(prefsTimer);
  const prev = Object.assign({}, prefsPending || prefsBody(false));
  prefsPending = null;
  delete prev.remember_technology;

  $("technology").value = tech.id;
  applyTechnology();

  setSelectIfValid("format", spec.format);
  setSelectIfValid("level", spec.level);
  setSelectIfValid("corner", spec.corner);
  $("auto_plan").checked = spec.auto_schrc_plan !== false;
  updateAutoPlanField();
  $("cell").value = spec.cell || "";
  $("lib").value = spec.lib || "";
  $("view").value = spec.view || "layout";
  $("cdl_view").value = spec.cdl_view || "schematic";
  setPath("gds", spec.gds || "");
  setPath("cdl", spec.cdl || "");
  setPath("cdslib", spec.cdslib || "");
  setPath("out_root", spec.out_root || tech.out_root || "");
  $("task_dir").value = spec.task_dir || "";
  $("power_nets").value = spec.power_nets || "";
  state.powerConfirmed = false;
  if (spec.threads) $("threads").value = spec.threads;
  if (spec.temp != null && spec.temp !== "") $("temp").value = spec.temp;
  const lvs = spec.lvs || {};
  state.lvs = {
    virtual_connect: lvs.virtual_connect || "power_ground",
    lvs_filter: Array.isArray(spec.lvs_filter) ? spec.lvs_filter : [],
  };
  updateLvsSummary();
  setMode(spec.mode === "lib" ? "lib" : "file");

  // Persist the old technology's edits, then this job's setup as the new
  // technology's remembered form (and make it the remembered technology).
  sendPrefs(prev).then(() => savePrefsNow(true));
  setMsg("Applied setup from " + jobId + " (" + tech.label + ").", "ok");
}

function buildSpec() {
  return {
    technology: state.technology,
    format: $("format").value,
    level: $("level").value,
    mode: state.mode,
    cell: $("cell").value.trim(),
    gds: fullPath($("gds")).trim(),
    cdl: fullPath($("cdl")).trim(),
    lib: $("lib").value.trim(),
    view: $("view").value.trim() || "layout",
    cdl_view: $("cdl_view").value.trim() || "schematic",
    cdslib: fullPath($("cdslib")).trim(),
    out_root: fullPath($("out_root")).trim(),
    task_dir: $("task_dir").value.trim(),
    power_nets: $("power_nets").value.trim(),
    corner: $("corner").value || "nominal",
    lvs: { virtual_connect: (state.lvs || {}).virtual_connect || "power_ground" },
    lvs_filter: (state.lvs || {}).lvs_filter || [],
    auto_schrc_plan: $("auto_plan").checked && $("format").value === "dspf",
    temp: parseInt($("temp").value || "27", 10),
    threads: parseInt($("threads").value || "8", 10),
  };
}

function xcellModal(hits) {
  return new Promise((resolve) => {
    const list = Object.keys(hits).sort()
      .map((name) => name + " x" + hits[name]).join(", ");
    $("xcell-text").textContent =
      "This transistor-level run contains xcell-listed devices: " + list +
      ". Their layout metal is extracted in addition to the compact model, so the " +
      "capacitance is roughly doubled. Switch to gate level, or continue only if " +
      "this bias is acceptable for the intended check.";
    $("xcell-modal").hidden = false;
    state.xcellResolve = resolve;
    $("xcell-gate").focus();
  });
}

function closeXcellModal(choice) {
  const modal = $("xcell-modal");
  if (modal) modal.hidden = true;
  if (state.xcellResolve) {
    const fn = state.xcellResolve;
    state.xcellResolve = null;
    fn(choice);
  }
}

async function submitForm(ev) {
  ev.preventDefault();
  if (state.busy) return;
  if (state.prefillGuard) {
    setMsg("Select Technology first; the prefilled library could not be mapped to a technology.", "error");
    return;
  }
  const tech = currentTechnology();
  if (!tech || !tech.enabled) {
    setMsg("Technology " + (tech ? tech.label : "") +
           " is not wired yet; v0.0.0 step 1 only switches the form.", "error");
    return;
  }
  const spec = buildSpec();
  if (!spec.cell) { setMsg("Cell name is required", "error"); return; }
  if (spec.mode === "file" && (!spec.gds || !spec.cdl)) { setMsg("File mode requires GDS and CDL", "error"); return; }
  if (spec.mode === "lib" && (!spec.lib || !spec.cdslib)) { setMsg("Library mode requires Library and cds.lib", "error"); return; }
  if (!spec.power_nets) {
    if (spec.mode === "lib") {
      const nets = await resolveLibPowerNets(spec);
      if (nets === null || !nets) { $("power_nets").focus(); return; }
      $("power_nets").value = nets;
      spec.power_nets = nets;
    } else if (spec.cdl) {
      const nets = await resolveFilePowerNets(spec);
      if (nets === null || !nets) { $("power_nets").focus(); return; }
      $("power_nets").value = nets;
      spec.power_nets = nets;
    }
  }
  if (spec.level === "transistor" && spec.mode === "file" && spec.cdl &&
      (tech.id === "t28" || tech.id === "t12")) {
    try {
      const check = await api("/api/xcell-check", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ technology: tech.id, level: spec.level, cdl: spec.cdl }),
      });
      if (check.hits && Object.keys(check.hits).length) {
        const choice = await xcellModal(check.hits);
        if (choice === "gate") {
          $("level").value = "gate";
          spec.level = "gate";
        } else if (choice === "continue") {
          spec.xcell_ack = "continue";
        } else {
          return;
        }
      }
    } catch (e) {
      // The preflight is advisory; a failed check must not block the job.
    }
  }
  state.busy = true;
  $("submit-btn").disabled = true;
  $("submit-btn").textContent = "Submitting...";
  try {
    const job = await api("/api/run", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(spec),
    });
    setMsg("Submitted: " + job.id + "; output directory " + job.task_dir, "ok");
    selectJob(job.id);
    await refreshJobs();
  } catch (e) {
    setMsg("Submit failed: " + e.message, "error");
  } finally {
    state.busy = false;
    state.powerConfirmed = false;
    $("submit-btn").disabled = false;
    $("submit-btn").textContent = "Start extraction";
  }
}

function selectionInside(el) {
  const sel = window.getSelection();
  if (!el || !sel || sel.isCollapsed || !sel.rangeCount) return false;
  return el.contains(sel.anchorNode) || el.contains(sel.focusNode);
}

