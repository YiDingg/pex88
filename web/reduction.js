/* PEX88 reduced-RC schematic dialog.  Plain ES2017, English-only. */
(function () {
  "use strict";

  const state = {
    jobId: "",
    data: null,
    siblings: [],
    busy: false,
    visible: false,
    overwriteKey: "",
    pollTimer: null,
    timer: null,
    started: 0,
    label: "",
    plansTimer: null,
    plansRows: [],
    plansVisible: false,
    viewDirty: false,
    viewTail: "",
  };

  const $ = (id) => document.getElementById(id);

  function esc(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, (ch) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[ch]));
  }

  const fmtC = (f) => window.PexFmt.C(f);
  const fmtR = (r) => window.PexFmt.R(r, true);
  const fmtPct = (x) => window.PexFmt.Pct(x, 2);

  function fmtBytes(n) {
    if (window.PexFmt && window.PexFmt.Bytes) return window.PexFmt.Bytes(n);
    return (n || 0) + " B";
  }

  function fmtElapsed(seconds) {
    if (seconds === null || seconds === undefined || !isFinite(seconds)) return "—";
    if (seconds < 60) return seconds.toFixed(1) + " s";
    const mm = Math.floor(seconds / 60);
    const ss = Math.round(seconds % 60);
    return mm + "m " + String(ss).padStart(2, "0") + "s";
  }

  function fmtDelay(seconds) {
    if (!isFinite(seconds) || seconds <= 0) return "-";
    if (seconds >= 1e-9) return (seconds * 1e9).toFixed(3) + " ns";
    if (seconds >= 1e-12) return (seconds * 1e12).toFixed(3) + " ps";
    return (seconds * 1e15).toFixed(2) + " fs";
  }

  function deltaPct(before, after) {
    if (!isFinite(before) || before <= 0 || !isFinite(after)) return "-";
    return ((after - before) / before * 100).toFixed(2) + " %";
  }

  function setStatus(text, cls) {
    const el = $("red-status");
    el.textContent = text || "";
    el.className = "red-status" + (cls ? " " + cls : "");
  }

  function resetOverwrite() {
    state.overwriteKey = "";
    const btn = $("red-generate-btn");
    if (btn) btn.classList.remove("danger");
    if (btn) updateGenerateLabel();
  }

  function tick() {
    if (!state.started) return;
    const secs = Math.floor((Date.now() - state.started) / 1000);
    const mm = String(Math.floor(secs / 60)).padStart(2, "0");
    const ss = String(secs % 60).padStart(2, "0");
    setStatus(state.label + " ... " + mm + ":" + ss +
      (secs >= 30 ? " (large blocks can take several minutes)" : ""));
  }

  function startTimer(label) {
    state.label = label;
    state.started = Date.now();
    tick();
    if (state.timer) clearInterval(state.timer);
    state.timer = setInterval(tick, 500);
  }

  function stopTimer() {
    if (state.timer) clearInterval(state.timer);
    state.timer = null;
    state.started = 0;
  }

  async function api(path, opts) {
    const res = await fetch(path, Object.assign({ credentials: "same-origin" }, opts || {}));
    const text = await res.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch (e) { data = null; }
    if (!res.ok) {
      throw new Error((data && data.error) || text || ("HTTP " + res.status));
    }
    return data;
  }

  function options() {
    const kcc = parseInt($("red-kcc").value, 10);
    const nodes = parseInt($("red-nodes").value, 10);
    const rerr = parseFloat($("red-rerr").value);
    const procs = parseInt($("red-processes").value, 10);
    return {
      kcc: isFinite(kcc) ? kcc : 20,
      max_nodes: isFinite(nodes) ? nodes : 600,
      max_r_error: isFinite(rerr) ? Math.max(0, Math.min(100, rerr)) / 100 : 0.25,
      precision: $("red-precision").value || "moderate",
      algorithm: $("red-algorithm").value || "auto",
      ground_mode: $("red-ground").value || "rc",
      processes: isFinite(procs) && procs >= 0 ? procs : 0,
    };
  }

  function queryString(extra) {
    const opt = options();
    const parts = [
      "kcc=" + encodeURIComponent(opt.kcc),
      "max_nodes=" + encodeURIComponent(opt.max_nodes),
      "max_r_error=" + encodeURIComponent(opt.max_r_error),
      "precision=" + encodeURIComponent(opt.precision),
      "algorithm=" + encodeURIComponent(opt.algorithm),
      "ground_mode=" + encodeURIComponent(opt.ground_mode),
      "processes=" + encodeURIComponent(opt.processes),
    ];
    return "?" + parts.concat(extra || []).join("&");
  }

  function topologies(nets) {
    const counts = {};
    nets.forEach((net) => {
      const key = net.topology || "star";
      counts[key] = (counts[key] || 0) + 1;
    });
    return Object.keys(counts).sort().map((key) => key + " " + counts[key]).join(" / ") || "-";
  }

  function kpi(label, value, sub, cls) {
    return '<div class="red-kpi ' + (cls || "") + '">' +
      '<div class="red-kpi-label">' + esc(label) + '</div>' +
      '<div class="red-kpi-value">' + esc(value) + '</div>' +
      (sub ? '<div class="red-kpi-sub">' + esc(sub) + '</div>' : "") +
      '</div>';
  }

  function renderSummary(data) {
    const t = data.totals;
    const nets = data.nets || [];
    const jm = data.job_meta || {};
    $("red-title").textContent = "Generate schematic with RC — " +
      (data.design || jm.cell || data.job_id);
    $("red-badge").textContent = t.nets_reduced + " reduced / " + t.nets_skipped + " skipped";
    const metaParts = ["Job " + data.job_id];
    [jm.technology ? jm.technology.toUpperCase() : "",
     jm.corner || "", jm.temp != null ? jm.temp + " °C" : ""]
      .filter(Boolean).forEach((value) => metaParts.push(value));
    if (data.ground_net) metaParts.push("ground " + data.ground_net);
    $("red-meta").textContent = metaParts.join(" | ");

    $("red-kpis").innerHTML =
      kpi("Processed Nets", t.nets_reduced + " / " + t.nets_in_dspf,
          "topology: " + topologies(nets), t.nets_skipped ? "warn" : "ok") +
      kpi("Skipped nets", String(t.nets_skipped),
          t.nets_skipped ? "see skipped list" : "none", t.nets_skipped ? "warn" : "ok") +
      kpi("Nodes (source → reduced)",
          (t.source_nodes || 0) + " → " + (t.reduced_nodes || 0),
          "compression " + deltaPct(t.source_nodes, t.reduced_nodes), "") +
      kpi("C elements (source → reduced)",
          (t.source_c_elements || 0) + " → " + (t.reduced_c_elements || 0),
          "delta " + deltaPct(t.source_c_elements, t.reduced_c_elements), "") +
      kpi("R elements (source → reduced)",
          (t.source_r_elements || 0) + " → " + (t.reduced_r_elements || 0),
          "delta " + deltaPct(t.source_r_elements, t.reduced_r_elements), "") +
      kpi("Algorithm / ground",
          (data.options.algorithm || "auto") + " / " + (data.options.ground_mode || "rc"),
          "K CC " + data.options.kcc + " / nodes " + data.options.max_nodes, "") +
      kpi("C+CC (source → reduced)",
          fmtC(t.source_c) + " → " + fmtC(t.reduced_c),
          "delta " + deltaPct(t.source_c, t.reduced_c), "") +
      kpi("R branches", String(t.r_branches), "pin / internal R", "") +
      kpi("CC pairs", String(t.cc_pairs), fmtC(t.cc_total) + " total", "") +
      kpi("Max R error",
          (t.max_r_error_kind || "measured") === "measured"
            ? fmtPct(t.max_r_error_measured !== undefined
                ? t.max_r_error_measured : t.max_r_error)
            : ((t.max_r_error_kind === "mixed") ? "mixed" : "not measured"),
          (t.max_r_error_kind || "measured") === "measured"
            ? "fit / tree error" : "TICER: not measured",
          (t.max_r_error_kind || "measured") === "measured" && t.max_r_error > 0.5
            ? "warn" : "ok") +
      kpi("Netlist size",
          fmtBytes(data.source_bytes) + " → " +
            (data.reduced_bytes ? fmtBytes(data.reduced_bytes) : "—"),
          "DSPF → reduced DSPF", "");

    const skipped = data.skipped || [];
    $("red-skip-count").textContent = "(" + skipped.length + ")";
    if (!skipped.length) {
      $("red-skipped").innerHTML = '<div class="red-empty">No nets skipped.</div>';
    } else {
      $("red-skipped").innerHTML = '<div class="red-table-wrap"><table class="red-table">' +
        '<thead><tr><th>Net</th><th>Reason</th></tr></thead><tbody>' +
        skipped.map((item) => '<tr><td class="name">' + esc(item.net) + '</td>' +
          '<td>' + esc(item.reason) + '</td></tr>').join("") +
        '</tbody></table></div>';
    }

    const rows = nets.slice().sort((a, b) => (b.c_ground || 0) - (a.c_ground || 0));
    $("red-net-count").textContent = "(" + rows.length + ")";
    if (!rows.length) {
      $("red-nets").innerHTML = '<div class="red-empty">No net was reduced.</div>';
    } else {
      $("red-nets").innerHTML = '<div class="red-table-wrap"><table class="red-table">' +
        '<thead><tr><th>Net</th><th>Topology</th>' +
        '<th class="num">Terms</th><th class="num">Nodes (src→red)</th><th class="num">R (src→red)</th>' +
        '<th class="num">C (src→red)</th><th class="num">Cg</th>' +
        '<th class="num">CC</th><th class="num">R path (src→red)</th>' +
        '<th class="num">RC (src→red)</th><th class="num">Max R err</th>' +
        '</tr></thead><tbody>' +
        rows.map((net) => '<tr><td class="name">' + esc(net.name) + '</td>' +
          '<td>' + esc(net.topology || "star") + '</td>' +
          '<td class="num">' + (net.terminals || []).length + '</td>' +
          '<td class="num">' + (net.source_nodes || 0) + ' → ' + (net.reduced_nodes || 0) + '</td>' +
          '<td class="num">' + (net.source_r || 0) + ' → ' + (net.reduced_r || 0) + '</td>' +
          '<td class="num">' + (net.source_c || 0) + ' → ' + (net.reduced_c || 0) + '</td>' +
          '<td class="num">' + fmtC(net.c_ground) + '</td>' +
          '<td class="num">' + (net.couplings || []).length + '</td>' +
          '<td class="num">' + fmtR(net.source_r_path) + ' → ' + fmtR(net.r_path) + '</td>' +
          '<td class="num">' + fmtDelay(net.source_rc) + ' → ' +
          fmtDelay((net.r_path || 0) * (net.total_c || 0)) + '</td>' +
          '<td class="num">' + ((net.r_error_kind || "measured") === "claimed"
            ? '<span title="not measured">—</span>'
            : fmtPct(net.r_error)) + '</td></tr>').join("") +
        '</tbody></table></div>';
    }

    if (data.warnings && data.warnings.length) {
      setStatus("Plan ready. " + data.warnings.join(" | "), "");
    } else {
      setStatus("Plan ready" + (data.cached ? " (cached)" : "") + ".", "ok");
    }
    $("red-summary").hidden = false;
    $("red-generate-btn").disabled = false;
  }

  async function loadSiblings() {
    state.siblings = [];
    $("red-all").checked = false;
    $("red-all-label").hidden = true;
    $("red-all-count").textContent = "";
    try {
      const data = await api("/api/reduction/" + encodeURIComponent(state.jobId) +
        "/siblings");
      const jobs = (data && data.jobs) || [];
      if (jobs.length > 1) {
        state.siblings = jobs;
        $("red-all-count").textContent = "(" + jobs.length + ")";
        $("red-all-label").hidden = false;
      }
    } catch (err) {
      /* The single-job path still works when sibling discovery fails. */
    }
  }

  function updateGenerateLabel() {
    const all = !$("red-all-label").hidden && $("red-all").checked;
    $("red-generate-btn").textContent = all
      ? "Generate " + state.siblings.length + " schematics"
      : "Generate schematic with RC";
  }

  function showProgress(p) {
    const box = $("red-progress");
    const fill = $("red-progress-fill");
    const text = $("red-progress-text");
    box.hidden = false;
    const total = p.total || 0;
    const done = p.done || 0;
    if (total > 0) {
      box.classList.remove("indeterminate");
      const pct = Math.max(1, Math.min(100, Math.round(done * 100 / total)));
      fill.style.width = pct + "%";
      text.textContent = done + " / " + total + " nets" +
        (p.current ? " · " + p.current : "");
    } else {
      box.classList.add("indeterminate");
      fill.style.width = "";
      text.textContent = p.current || "starting";
    }
  }

  function hideProgress() {
    const box = $("red-progress");
    box.hidden = true;
    box.classList.remove("indeterminate");
    $("red-progress-fill").style.width = "0";
    $("red-progress-text").textContent = "";
  }

  function stopPolling() {
    if (state.pollTimer) clearInterval(state.pollTimer);
    state.pollTimer = null;
  }

  function fillTarget(data) {
    const view = data.default_view || "";
    if (view) {
      const m = view.match(/^pex88_schrc_(?:[cl]_)?[a-z]+_[a-z]+_k\d+_(.+)$/);
      if (m) state.viewTail = m[1];
      if (!state.viewDirty || !$("red-view").value) $("red-view").value = view;
    }
    $("red-lib").value = $("red-lib").value || (data.target && data.target.lib) || "";
    $("red-cell").value = $("red-cell").value || (data.target && data.target.cell) || "";
    $("red-cdslib").value = $("red-cdslib").value || (data.target && data.target.cdslib) || "";
  }

  // The default view name tracks the reduction options until the user edits
  // it by hand; clearing the field turns tracking back on.
  function autoViewName() {
    if (state.viewDirty || !state.viewTail) return;
    const alg = {auto: "a", star: "s", tree: "t", kstar: "k",
                 ticer_sparse: "x"}[$("red-algorithm").value] || "a";
    const gnd = {rc: "rc", rc_sparse: "rs", ideal: "id"}[$("red-ground").value] || "rc";
    const kcc = parseInt($("red-kcc").value, 10);
    if (!Number.isFinite(kcc) || kcc < 0) return;
    const pre = {conservative: "c_", liberal: "l_"}[$("red-precision").value] || "";
    $("red-view").value = "pex88_schrc_" + pre + alg + "_" + gnd + "_k" + kcc +
      "_" + state.viewTail;
    resetOverwrite();
  }

  function handlePlan(data) {
    if (!state.visible) return;
    const planState = data.state || "idle";
    if (planState === "running") {
      showProgress(data);
      if (!state.timer) startTimer("Generating RC plan");
      setStatus("Generating plan in the background. You can close this window; it keeps running.");
      $("red-preview-btn").disabled = true;
      $("red-generate-btn").disabled = true;
      startPolling();
      return;
    }
    if (planState === "done") {
      stopPolling();
      stopTimer();
      showProgress({done: data.total, total: data.total, current: "done"});
      state.data = data;
      fillTarget(data);
      renderSummary(data);
      $("red-preview-btn").disabled = false;
      loadSiblings();
      return;
    }
    if (planState === "error") {
      stopPolling();
      stopTimer();
      hideProgress();
      setStatus("Plan failed: " + (data.error || "unknown error"), "error");
      $("red-preview-btn").disabled = false;
      $("red-generate-btn").disabled = true;
      return;
    }
    // idle: no plan was started for the current options.
    stopPolling();
    stopTimer();
    hideProgress();
    $("red-summary").hidden = true;
    state.data = null;
    $("red-preview-btn").disabled = false;
    $("red-generate-btn").disabled = true;
    setStatus("Click Generate plan to reduce this job.", "");
  }

  async function fetchPlanStatus() {
    if (!state.jobId || !state.visible) return;
    const job = state.jobId;
    try {
      const data = await api("/api/reduction/" + encodeURIComponent(job) +
        "/plan" + queryString());
      if (job !== state.jobId || !state.visible) return;
      handlePlan(data);
    } catch (err) {
      stopPolling();
      stopTimer();
      setStatus("Plan status failed: " + err.message, "error");
      $("red-preview-btn").disabled = false;
    }
  }

  function startPolling() {
    if (state.pollTimer) return;
    state.pollTimer = setInterval(fetchPlanStatus, 1000);
  }

  function loadPlanStatus() {
    fetchPlanStatus();
  }

  async function startPlan() {
    if (state.busy || !state.jobId) return;
    state.busy = true;
    state.data = null;
    $("red-preview-btn").disabled = true;
    $("red-generate-btn").disabled = true;
    $("red-summary").hidden = true;
    $("red-result").hidden = true;
    showProgress({done: 0, total: 0, current: "starting"});
    setStatus("Starting plan generation...");
    try {
      const opt = options();
      const data = await api("/api/reduction/" + encodeURIComponent(state.jobId) +
        "/plan", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(Object.assign({retry: true}, opt)),
      });
      handlePlan(data);
    } catch (err) {
      stopTimer();
      hideProgress();
      setStatus("Plan failed: " + err.message, "error");
      $("red-preview-btn").disabled = false;
    } finally {
      state.busy = false;
    }
  }

  function markPlanStale() {
    if (!state.visible) return;
    if (!state.data && !state.pollTimer) return;
    stopPolling();
    stopTimer();
    state.data = null;
    $("red-summary").hidden = true;
    $("red-result").hidden = true;
    $("red-generate-btn").disabled = true;
    // The running plan had disabled both buttons; polling stops here, so the
    // Generate plan button must be re-enabled explicitly or it stays grey
    // until the page is reloaded.
    $("red-preview-btn").disabled = false;
    $("red-badge").textContent = "";
    hideProgress();
    setStatus("Options changed; click Generate plan to rebuild.", "");
  }

  async function generate() {
    if (state.busy || !state.jobId || !state.data) return;
    const lib = $("red-lib").value.trim();
    const cell = $("red-cell").value.trim();
    const cdslib = $("red-cdslib").value.trim();
    const view = $("red-view").value.trim();
    const all = !$("red-all-label").hidden && $("red-all").checked;
    if (!lib || !cell || !cdslib || (!all && !view)) {
      setStatus("Library, cell, cds.lib and view name are required.", "error");
      return;
    }
    state.busy = true;
    $("red-generate-btn").disabled = true;
    $("red-preview-btn").disabled = true;
    $("red-result").hidden = true;
    startTimer(all ? "Creating schematics with RC" : "Creating schematic with RC");
    try {
      let overwrite = false;
      if (!all) {
        // Always inspect the target before generating.  An existing view is
        // never replaced until the user confirms in the overwrite dialog.
        const checkOpt = options();
        const info = await api("/api/reduction/" + encodeURIComponent(state.jobId) +
          "/check-view", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ view_name: view, lib: lib, cell: cell, cdslib: cdslib,
                                 kcc: checkOpt.kcc, max_nodes: checkOpt.max_nodes,
                                 max_r_error: checkOpt.max_r_error,
                                 algorithm: checkOpt.algorithm,
                                 ground_mode: checkOpt.ground_mode,
                                 processes: checkOpt.processes }),
        });
        if (info.exists) {
          stopTimer();
          const ok = await overwriteModal(info, {
            text: info.lib + "/" + info.cell + "/" + info.view_name +
              " already holds a view (" + (info.mtime || "unknown time") + ", " +
              Math.round((info.size || 0) / 1024) + " KB). Overwriting replaces " +
              "its DSPF view files in " + info.view_path + ".",
            okLabel: "Overwrite schematic with RC",
          });
          if (!ok) {
            setStatus("Overwrite cancelled; the existing view was left untouched.");
            return;
          }
          overwrite = true;
          startTimer("Creating schematic with RC");
        }
      }
      const opt = options();
      const payload = {
        kcc: opt.kcc,
        max_nodes: opt.max_nodes,
        max_r_error: opt.max_r_error,
        algorithm: opt.algorithm,
        ground_mode: opt.ground_mode,
        processes: opt.processes,
        view_name: view,
        lib: lib,
        cell: cell,
        cdslib: cdslib,
        overwrite: overwrite,
      };
      if (all) {
        payload.job_ids = state.siblings.map((item) => item.id);
        const result = await api("/api/reduction/batch/generate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        stopTimer();
        const lines = (result.results || []).map((item) => {
          const ok = item.ok ? "ok" : "failed";
          const detail = item.ok ? item.view : (item.error || "");
          return '<div><b>' + ok + '</b> ' + esc(item.job_id) + ' — ' + esc(detail) + '</div>';
        }).join("");
        setStatus("Generated " + result.generated + ", failed " + result.failed + ".",
          result.failed ? "error" : "ok");
        $("red-result").innerHTML = '<b>Batch result</b>' + lines;
        $("red-result").hidden = false;
        resetOverwrite();
      } else {
        const result = await api("/api/reduction/" + encodeURIComponent(state.jobId) + "/generate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        stopTimer();
        setStatus("Schematic with RC created.", "ok");
        const a = result.artifacts || {};
        const sizeLine = result.view_files
          ? result.view_files + " files, " + Math.round((result.view_size || 0) / 1024) + " KB"
          : "";
        if (state.data) {
          state.data.reduced_bytes = result.reduced_bytes || 0;
          renderSummary(state.data);
        }
        showOkModal("Schematic with RC created", [
          lib + " / " + cell + " / " + result.view,
          "OA DSPF view: " + result.path,
          "Reduced netlist: " + result.netlist,
          "Artifacts: " + (a.dir || ""),
          "RC reduction: " + opt.algorithm + " / " + opt.ground_mode +
            " / K=" + opt.kcc,
          sizeLine,
        ].filter(Boolean).join(String.fromCharCode(10)));
        resetOverwrite();
      }
    } catch (err) {
      stopTimer();
      setStatus("Generation failed: " + err.message, "error");
    } finally {
      state.busy = false;
      $("red-generate-btn").disabled = false;
      $("red-preview-btn").disabled = false;
    }
  }

  function openReduction(jobId) {
    const sameJob = state.jobId === jobId;
    state.jobId = jobId;
    state.data = null;
    state.busy = false;
    state.visible = true;
    stopPolling();
    stopTimer();
    $("red-modal").hidden = false;
    document.body.classList.add("red-open");
    $("red-summary").hidden = true;
    $("red-result").hidden = true;
    resetOverwrite();
    $("red-title").textContent = "Generate schematic with RC";
    $("red-badge").textContent = "";
    $("red-meta").textContent = "Job " + jobId;
    if (!sameJob) {
      $("red-kcc").value = 20;
      $("red-nodes").value = 600;
      $("red-rerr").value = 25;
      $("red-precision").value = "moderate";
      $("red-algorithm").value = "auto";
      $("red-ground").value = "rc";
      const savedProcs = localStorage.getItem("pex88.planProcesses");
      $("red-processes").value = savedProcs || "0";
      ["red-view", "red-lib", "red-cell", "red-cdslib"].forEach((id) => {
        $(id).value = "";
      });
      state.viewDirty = false;
      state.viewTail = "";
    }
    $("red-generate-btn").disabled = true;
    $("red-preview-btn").disabled = false;
    $("red-all").checked = false;
    $("red-all-label").hidden = true;
    $("red-view").disabled = false;
    hideProgress();
    updateGenerateLabel();
    setStatus("Click Generate plan to reduce this job.", "");
    // Read-only status check: a plan started earlier keeps running after the
    // dialog was closed, so reopening resumes its progress display.
    loadPlanStatus();
  }

  function closeReduction() {
    state.visible = false;
    stopPolling();
    stopTimer();
    closePlans();
    $("red-modal").hidden = true;
    document.body.classList.remove("red-open");
  }

  window.openReduction = openReduction;

  /* ---------- cached plans ---------- */

  function planSetup(options) {
    const o = options || {};
    const err = o.max_r_error === null || o.max_r_error === undefined
      ? "?" : (Number(o.max_r_error) * 100).toFixed(0) + "%";
    return (o.algorithm || "auto") + " / " + (o.ground_mode || "rc") +
      " · K" + (o.kcc === undefined ? "?" : o.kcc) +
      " · " + (o.max_nodes === undefined ? "?" : o.max_nodes) +
      " · " + err;
  }

  function renderPlans(rows) {
    const body = $("plans-body");
    state.plansRows = rows;
    if (!rows.length) {
      body.innerHTML = '<div class="plans-empty">No plan has been generated for ' +
        "this job yet. Click Generate plan to build the first one.</div>";
      return;
    }
    body.innerHTML = '<div class="plans-scroll"><table class="plans-table"><thead><tr>' +
      "<th>Time</th><th>Version</th><th>Elapsed</th><th>State</th><th>Setup</th>" +
      "<th>Corner / Temp</th><th>Nets</th><th>Plan size</th>" +
      "<th title=\"Size of the reduced DSPF this plan writes\">Netlist size</th>" +
      "<th class=\"plans-actions\"></th></tr></thead><tbody>" +
      rows.map((row, index) => {
        const cls = row.state === "running" ? "running"
          : (row.state === "failed" ? "failed" : "");
        const ctx = row.context || {};
        const corner = [ctx.corner, (ctx.temp === null || ctx.temp === undefined)
          ? "" : ctx.temp + " °C"].filter(Boolean).join(" / ") || "—";
        const notes = [];
        if (row.applied_view) {
          notes.push(row.applied_view +
            (row.applied_time ? " · " + row.applied_time : ""));
        }
        if (row.skipped_count) notes.push(row.skipped_count + " skipped");
        if (row.warnings_count) notes.push(row.warnings_count + " warnings");
        const stateTitle = notes.length
          ? ' title="' + esc(notes.join(" · ")) + '"' : "";
        const processed = row.nets_processed || row.nets_in_dspf;
        const nets = (row.nets_reduced === null || row.nets_reduced === undefined)
          ? "—" : row.nets_reduced + " / " + (processed || 0);
        const netsTitle = (row.nets_in_source
          ? " title=\"Source DSPF has " + row.nets_in_source + " nets\""
          : "");
        return '<tr class="' + cls + '">' +
          '<td class="mono">' + esc(row.time || "—") + "</td>" +
          '<td class="mono">' + esc(row.pex88_version || "—") + "</td>" +
          '<td class="mono">' + esc(fmtElapsed(row.elapsed_sec)) + "</td>" +
          '<td><span class="plans-state ' + esc(row.state) + '"' + stateTitle + '>' +
            esc(row.state) + "</span></td>" +
          '<td class="plans-setup">' + esc(planSetup(row.options)) + "</td>" +
          '<td class="mono">' + esc(corner) + "</td>" +
          '<td class="mono"' + netsTitle + '>' + esc(nets) + "</td>" +
          '<td class="mono">' + (row.size ? esc(fmtBytes(row.size)) : "—") + "</td>" +
          '<td class="mono">' + (row.reduced_bytes
            ? esc(fmtBytes(row.reduced_bytes)) : "—") + "</td>" +
          '<td class="plans-actions">' +
            '<button type="button" class="plans-apply" data-plan-act="apply" ' +
              'data-idx="' + index + '">Apply</button>' +
            (row.file
              ? '<button type="button" class="plans-details" data-plan-act="details" ' +
                'data-idx="' + index + '">Details</button>' +
                '<button type="button" class="plans-del" data-plan-act="delete" ' +
                'data-idx="' + index + '">Delete</button>'
              : "") + "</td></tr>";
      }).join("") + "</tbody></table></div>";
  }

  function stopPlansPolling() {
    if (state.plansTimer) clearInterval(state.plansTimer);
    state.plansTimer = null;
  }

  async function loadPlans() {
    if (!state.jobId || !state.plansVisible) return;
    const job = state.jobId;
    try {
      const data = await api("/api/reduction/" + encodeURIComponent(job) + "/plans");
      if (job !== state.jobId || !state.plansVisible) return;
      renderPlans(data.plans || []);
      const running = (data.plans || []).some((row) => row.state === "running");
      if (running && !state.plansTimer) {
        state.plansTimer = setInterval(loadPlans, 2000);
      } else if (!running) {
        stopPlansPolling();
      }
    } catch (err) {
      $("plans-body").innerHTML =
        '<div class="plans-empty">Could not load plans: ' + esc(err.message) + "</div>";
    }
  }

  function openPlans() {
    if (!state.jobId) return;
    $("plans-modal").hidden = false;
    state.plansVisible = true;
    $("plans-heading").textContent = "Plans — " +
      (state.data && state.data.design ? state.data.design : state.jobId);
    $("plans-body").innerHTML = '<div class="plans-empty">Loading…</div>';
    loadPlans();
  }

  function closePlans() {
    $("plans-modal").hidden = true;
    state.plansVisible = false;
    stopPlansPolling();
  }

  function applyPlan(row) {
    const o = row.options || {};
    $("red-algorithm").value = o.algorithm || "auto";
    $("red-ground").value = o.ground_mode || "rc";
    $("red-precision").value = o.precision || "moderate";
    $("red-kcc").value = o.kcc === undefined ? 20 : o.kcc;
    $("red-nodes").value = o.max_nodes === undefined ? 600 : o.max_nodes;
    $("red-rerr").value = o.max_r_error === undefined
      ? 25 : Math.round(Number(o.max_r_error) * 100);
    closePlans();
    startPlan();
  }

  async function deletePlan(row) {
    const ok = await askModal("Delete plan?",
      "Delete the cached plan " + row.file + " (" + planSetup(row.options) +
      ")?\n\nIt can be rebuilt by clicking Generate plan again.",
      "Delete");
    if (ok === null) return;
    try {
      const data = await api("/api/reduction/" + encodeURIComponent(state.jobId) +
        "/plans/delete", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ file: row.file }),
      });
      renderPlans(data.plans || []);
    } catch (err) {
      setStatus("Delete failed: " + err.message, "error");
    }
  }

  function detailSection(title, rows) {
    if (!rows.length) return "";
    return '<div class="plan-details-section"><h3>' + esc(title) + '</h3>' +
      '<table class="kv">' + rows.map((row) =>
        '<tr><td class="k">' + esc(row[0]) + '</td>' +
        '<td class="v mono' + (row[2] ? " " + row[2] : "") + '">' +
        esc(row[1]) + "</td></tr>").join("") + "</table></div>";
  }

  async function showPlanDetails(row) {
    if (!row.file) return;
    const modal = $("plan-details-modal");
    const body = $("plan-details-body");
    $("plan-details-heading").textContent = "Plan details — " + row.file;
    body.innerHTML = '<div class="plans-empty">Loading…</div>';
    modal.hidden = false;
    try {
      const data = await api("/api/reduction/" + encodeURIComponent(state.jobId) +
        "/plans/" + encodeURIComponent(row.file));
      const ctx = data.context || {};
      const src = data.source_info || {};
      const opt = data.options || {};
      const t = data.totals || {};
      const timing = data.timing || {};
      const exec = data.execution || {};
      const cpl = data.coupling || {};
      const cov = cpl.coverage || {};
      const errorKind = t.max_r_error_kind || "measured";
      const errorText = errorKind === "measured"
        ? fmtPct(t.max_r_error_measured !== undefined
            ? t.max_r_error_measured : t.max_r_error)
        : (errorKind === "mixed" ? "mixed (see per-net)" : "not measured");
      const nets = opt.nets || [];
      let html = "";
      html += detailSection("Plan", [
        ["File", data.file],
        ["Plan version", data.plan_version || "—"],
        ["PEX88 version", data.pex88_version || "—"],
        ["Created", data.created || "—"],
        ["Elapsed", data.elapsed_sec === null || data.elapsed_sec === undefined
          ? "—" : fmtElapsed(data.elapsed_sec)],
        ["Design", data.design || "—"],
        ["Ground net", data.ground_net || "—"],
      ]);
      html += detailSection("Context", [
        ["Technology", ctx.technology || "—"],
        ["Corner", ctx.corner || "—"],
        ["Temperature", (ctx.temp === null || ctx.temp === undefined)
          ? "—" : ctx.temp + " °C"],
        ["Format", ctx.format || "—"],
        ["Level", ctx.level || "—"],
        ["Task dir", ctx.task_dir || "—"],
      ]);
      html += detailSection("Source DSPF", [
        ["Path", src.path || data.source || "—"],
        ["Size", src.size ? fmtBytes(src.size) : "—"],
        ["Modified", src.mtime_ns
          ? new Date(Number(src.mtime_ns) / 1e6).toLocaleString() : "—"],
        ["SHA-256", src.sha256 || "—"],
      ]);
      html += detailSection("Options", [
        ["Algorithm", opt.algorithm || "—"],
        ["Ground mode", opt.ground_mode || "—"],
        ["Top K CC", opt.kcc === undefined ? "—" : opt.kcc],
        ["Max nodes", opt.max_nodes === undefined ? "—" : opt.max_nodes],
        ["Max R error", opt.max_r_error === undefined
          ? "—" : (Number(opt.max_r_error) * 100).toFixed(0) + " %"],
        ["Requested nets", nets.length ? nets.join(", ") : "all"],
      ]);
      html += detailSection("Totals", [
        ["Nets in source", t.nets_in_source === undefined ? "—" : t.nets_in_source],
        ["Nets requested", t.nets_requested === undefined ? "—" : t.nets_requested],
        ["Nets processed", t.nets_processed === undefined ? "—" : t.nets_processed],
        ["Nets reduced / skipped", (t.nets_reduced === undefined ? "—" : t.nets_reduced) +
          " / " + (t.nets_skipped === undefined ? "—" : t.nets_skipped)],
        ["Source / reduced C", fmtC(t.source_c || 0) + " / " + fmtC(t.reduced_c || 0)],
        ["R branches", t.r_branches === undefined ? "—" : t.r_branches],
        ["Coupling pairs / C", (t.cc_pairs === undefined ? "—" : t.cc_pairs) +
          " / " + fmtC(t.cc_total || 0)],
        ["Max R error", errorText],
        ["Pre-merge nodes", t.series_merged
          ? (t.preprocess_input_nodes + " → " + t.preprocess_output_nodes +
             " (" + t.series_merged + " folded)") : "—"],
      ]);
      html += detailSection("Timing", [
        ["Parse", timing.parse_sec === undefined ? "—" : timing.parse_sec + " s"],
        ["Reduce", timing.reduce_sec === undefined ? "—" : timing.reduce_sec + " s"],
        ["Coupling", timing.coupling_sec === undefined ? "—" : timing.coupling_sec + " s"],
        ["Total", timing.total_sec === undefined ? "—" : timing.total_sec + " s"],
      ]);
      html += detailSection("Execution", [
        ["Workers", exec.workers === undefined ? "—" : exec.workers],
        ["Parallel", exec.parallel ? "yes" : "no"],
        ["Parallel fallback", exec.parallel_fallback ? "yes" : "no"],
      ]);
      html += detailSection("Coupling", [
        ["Applied KCC", cpl.applied_kcc === undefined ? "—" : cpl.applied_kcc],
        ["Pairs applied", cpl.pairs_applied === undefined ? "—" : cpl.pairs_applied],
        ["Coverage min / median / max", (cov.min === undefined ? "—" :
          fmtPct(cov.min) + " / " + fmtPct(cov.median) + " / " + fmtPct(cov.max))],
      ]);
      const skipped = data.skipped || [];
      if (skipped.length) {
        html += '<div class="plan-details-section"><h3>Skipped nets (' +
          skipped.length + ')</h3><table class="kv">' + skipped.map((item) =>
            '<tr><td class="k mono">' + esc(item.net || "—") + '</td>' +
            '<td class="v">' + esc(item.reason || "") + "</td></tr>").join("") +
          "</table></div>";
      }
      const warnings = data.warnings || [];
      if (warnings.length) {
        html += '<div class="plan-details-section"><h3>Warnings (' +
          warnings.length + ')</h3><ul class="plan-details-warnings">' +
          warnings.map((w) => "<li>" + esc(w) + "</li>").join("") +
          "</ul></div>";
      }
      body.innerHTML = html;
    } catch (err) {
      body.innerHTML = '<div class="plans-empty">Could not load plan details: ' +
        esc(err.message) + "</div>";
    }
  }

  function closePlanDetails() {
    $("plan-details-modal").hidden = true;
  }

  document.addEventListener("DOMContentLoaded", () => {
    $("red-close").addEventListener("click", closeReduction);
    $("red-docs").addEventListener("click", () => openDocs("rc-setup"));
    $("red-plans").addEventListener("click", openPlans);
    $("plans-close").addEventListener("click", closePlans);
    $("plan-details-close").addEventListener("click", closePlanDetails);
    $("plan-details-modal").addEventListener("click", (ev) => {
      if (ev.target === $("plan-details-modal")) closePlanDetails();
    });
    $("plans-modal").addEventListener("click", (ev) => {
      if (ev.target === $("plans-modal")) closePlans();
    });
    $("plans-body").addEventListener("click", (ev) => {
      const btn = ev.target.closest("button[data-plan-act]");
      if (!btn) return;
      const row = state.plansRows[Number(btn.dataset.idx)];
      if (!row) return;
      if (btn.dataset.planAct === "apply") applyPlan(row);
      if (btn.dataset.planAct === "details") showPlanDetails(row);
      if (btn.dataset.planAct === "delete") deletePlan(row);
    });
    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape" && !$("plan-details-modal").hidden) {
        closePlanDetails();
      } else if (ev.key === "Escape" && state.plansVisible) {
        closePlans();
      }
    });
    document.querySelectorAll("[data-red-close]").forEach((el) => {
      el.addEventListener("click", closeReduction);
    });
    $("red-preview-btn").addEventListener("click", startPlan);
    $("red-generate-btn").addEventListener("click", generate);
    $("red-processes").addEventListener("change", () => {
      localStorage.setItem("pex88.planProcesses", $("red-processes").value);
    });
    $("red-precision").addEventListener("change", () => {
      const gate = { conservative: 5, moderate: 25, liberal: 50 }[$("red-precision").value];
      if (gate !== undefined) $("red-rerr").value = gate;
      markPlanStale();
    });
    ["red-kcc", "red-nodes", "red-rerr", "red-precision", "red-algorithm", "red-ground"].forEach((id) => {
      const sync = () => {
        if (id === "red-kcc" || id === "red-precision" || id === "red-algorithm" || id === "red-ground") {
          autoViewName();
        }
      };
      $(id).addEventListener("input", () => { markPlanStale(); sync(); });
      $(id).addEventListener("change", () => { markPlanStale(); sync(); });
    });
    $("red-view").addEventListener("input", () => {
      state.viewDirty = $("red-view").value.trim() !== "";
    });
    ["red-view", "red-lib", "red-cell", "red-cdslib"].forEach((id) => {
      $(id).addEventListener("input", resetOverwrite);
    });
    $("red-all").addEventListener("change", () => {
      $("red-view").disabled = $("red-all").checked;
      resetOverwrite();
      updateGenerateLabel();
    });
  });
})();
