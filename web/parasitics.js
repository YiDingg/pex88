/* PEX88 parasitic viewer.  Kept in its own file so app.js stays focused on
 * the extraction form and the job queue.  It is plain ES2017 + SVG: the
 * server is often offline from the public internet, so no chart library. */
(function () {
  "use strict";

  const state = {
    jobId: "",
    summary: null,
    tab: "overview",
    topMetric: "c",
    nets: { offset: 0, limit: 50, sort: "c_total", desc: true, q: "", minC: "", minR: "", minCoupling: "" },
    netTotal: 0,
    detail: null,
    currentNet: "",
    termA: "",
    termB: "",
    layoutOn: true,
    portNamesOn: true,
    topo: null,
  };

  const $ = (id) => document.getElementById(id);

  function esc(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, (ch) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[ch]));
  }

  function shortName(name, max) {
    const text = String(name || "");
    max = max || 28;
    return text.length > max ? text.slice(0, max - 1) + "…" : text;
  }

  /* Order the nodes of a two-terminal path so the first and the last entry are
   * its endpoints: d.path.edges is a set of resistors, not necessarily a chain. */
  function pathNodeOrder(edges, start) {
    const adj = {};
    edges.forEach((e) => {
      (adj[e[0]] = adj[e[0]] || []).push(e[1]);
      (adj[e[1]] = adj[e[1]] || []).push(e[0]);
    });
    const names = Object.keys(adj);
    if (!names.length) return [];
    const first = (start && adj[start]) ? start
      : (names.filter((n) => adj[n].length === 1)[0] || names[0]);
    const seen = {};
    seen[first] = true;
    const order = [first];
    let cur = first, next = null;
    do {
      next = (adj[cur] || []).filter((n) => !seen[n])[0];
      if (next) { seen[next] = true; order.push(next); cur = next; }
    } while (next);
    return order;
  }

  /* Terminal label: keep the trailing pin suffix (":s", ":d", ":b") and the
   * last part of the hierarchy, dropping the head with a leading ellipsis. */
  function portLabel(name, max) {
    const text = String(name || "");
    max = max || 22;
    if (text.length <= max) return text;
    const m = text.match(/(:[^:/]+)$/);
    const tail = m ? m[1] : "";
    const body = m ? text.slice(0, text.length - tail.length) : text;
    const keep = Math.max(4, max - tail.length - 1);
    return "…" + body.slice(-keep) + tail;
  }

  const fmtC = (f) => window.PexFmt.C(f);
  const fmtR = (r) => window.PexFmt.R(r, false);

  function fmtT(s) {
    if (!isFinite(s)) return "-";
    if (s >= 1e-9) return (s * 1e9).toFixed(3) + " ns";
    return (s * 1e12).toFixed(3) + " ps";
  }

  const fmtPct = (x) => window.PexFmt.Pct(x, 1);
  const fmtRatioC = (ratio, c) => fmtPct(ratio) + " (" + fmtC(c) + ")";

  function fmtBytes(n) {
    if (!n && n !== 0) return "-";
    if (n >= 1048576) return (n / 1048576).toFixed(1) + " MB";
    if (n >= 1024) return (n / 1024).toFixed(1) + " KB";
    return n + " B";
  }

  async function api(path) {
    const res = await fetch(path, { credentials: "same-origin" });
    const text = await res.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch (e) { data = null; }
    if (!res.ok) {
      const msg = (data && data.error) || text || ("HTTP " + res.status);
      throw new Error(msg);
    }
    return data;
  }

  function setHeader(job, meta, source, cache) {
    const tech = (job && job.technology) ? job.technology.toUpperCase() : "";
    const corner = (job && job.corner) ? job.corner : "";
    const temp = (job && job.temp != null) ? job.temp + " °C" : "";
    const cell = (job && (job.cell || job.id)) || "unknown cell";
    $("paras-title").textContent = "RC results — " + cell;
    $("paras-badge").textContent = (job && job.status) || "";
    const parts = [];
    if (job && job.id) parts.push(job.id);
    [tech, corner, temp].filter(Boolean).forEach((value) => parts.push(value));
    if (meta) {
      const prog = [meta.program, meta.version].filter(Boolean).join(" ");
      if (prog) parts.push(prog);
      if (meta.net_count != null) parts.push(meta.net_count + " nets");
      if (meta.resistor_count != null) parts.push(meta.resistor_count + " R");
      if (meta.capacitor_count != null) parts.push(meta.capacitor_count + " C");
    }
    if (source) parts.push(source.name + " (" + fmtBytes(source.bytes) + ")");
    if (cache) parts.push(cache.hit ? "cache hit" : "parsed " + (cache.seconds || 0) + " s");
    $("paras-meta").textContent = parts.join(" · ");
  }

  function showError(message) {
    $("paras-body").innerHTML =
      '<div class="paras-error"><strong>Unable to load RC data</strong><br>' +
      esc(message) + '</div>';
  }

  async function openParasitics(id, refresh) {
    state.jobId = id;
    state.summary = null;
    state.tab = "overview";
    state.topMetric = "c";
    state.detail = null;
    state.currentNet = "";
    state.termA = "";
    state.termB = "";
    $("paras-drawer").hidden = true;
    $("paras-drawer").innerHTML = "";
    $("paras-modal").hidden = false;
    document.body.classList.add("paras-open");
    $("paras-title").textContent = "RC results";
    $("paras-meta").textContent = "Loading…";
    $("paras-badge").textContent = "";
    $("paras-body").innerHTML = '<div class="paras-loading">Loading parasitic data…</div>';
    renderTabs();
    try {
      const url = "/api/parasitics/" + encodeURIComponent(id) + (refresh ? "?refresh=1" : "");
      const summary = await api(url);
      state.summary = summary;
      setHeader(summary.job, summary.meta, summary.source, summary.cache);
      renderBody();
    } catch (e) {
      setHeader({ id: id }, null, null, null);
      showError(e.message || String(e));
    }
  }

  function closeParasitics() {
    const modal = $("paras-modal");
    if (!modal || modal.hidden) return;
    modal.hidden = true;
    document.body.classList.remove("paras-open");
    $("paras-drawer").hidden = true;
  }

  function renderTabs() {
    document.querySelectorAll("#paras-tabs button").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.parasTab === state.tab);
    });
  }

  function renderBody() {
    renderTabs();
    if (state.tab === "nets") renderNets();
    else if (state.tab === "coupling") renderCoupling();
    else renderOverview();
  }

  function metricMeta(metric) {
    return {
      c: { field: "c_total", label: "Total C", fmt: fmtC },
      coupling: { field: "c_coupling", label: "Coupling C", fmt: fmtC },
      ground: { field: "c_ground", label: "Ground C", fmt: fmtC },
      r: { field: "r_path", label: "Path R", fmt: fmtR },
      rc: { field: "rc", label: "RC estimate", fmt: fmtT },
    }[metric] || { field: "c_total", label: "Total C", fmt: fmtC };
  }

  function kpi(label, value, sub, tone) {
    return '<div class="paras-kpi ' + (tone || "") + '">' +
      '<div class="paras-kpi-label">' + esc(label) + '</div>' +
      '<div class="paras-kpi-value">' + esc(value) + '</div>' +
      '<div class="paras-kpi-sub">' + esc(sub || "") + '</div></div>';
  }

  function renderOverview() {
    const s = state.summary;
    const t = s.totals || {};
    const topR = (s.top && s.top.r && s.top.r[0]) || null;
    const topRC = (s.top && s.top.rc && s.top.rc[0]) || null;
    const warns = s.warnings || [];
    let html = '<div class="paras-kpis">' +
      kpi("R / C elements", (t.r_elements || 0) + " R / " + (t.c_elements || 0) + " C",
          (t.nodes || 0) + " nodes") +
      kpi("Total C", fmtC(t.c_total), (t.nets || 0) + " nets") +
      kpi("Coupling C", fmtPct(t.coupling_ratio),
          fmtC(t.c_coupling) + " · ground " + fmtC(t.c_ground)) +
      kpi("Max path R", topR ? fmtR(topR.r_path) : "-", topR ? shortName(topR.name, 22) : "no R") +
      kpi("Max RC", topRC ? fmtT(topRC.rc) : "-", topRC ? shortName(topRC.name, 22) : "no RC") +
      kpi("Warnings", String(warns.length), warns.length ? "see warnings below" : "no warnings",
          warns.length ? "warn" : "ok") +
      '</div>';

    html += '<div class="paras-grid">';
    html += '<section class="paras-panel"><div class="paras-panel-head"><h3>Top nets</h3>' +
      '<div class="paras-metrics">' +
      ["c", "coupling", "ground", "r", "rc"].map((m) =>
        '<button type="button" data-paras-metric="' + m + '"' +
        (state.topMetric === m ? ' class="active"' : '') + '>' +
        esc(metricMeta(m).label) + '</button>').join("") +
      '</div></div><div id="paras-bars" class="paras-bars"></div></section>';
    html += '<section class="paras-panel"><div class="paras-panel-head"><h3>Capacitance–resistance map</h3>' +
      '<span class="paras-hint">Click a point to open the net</span></div>' +
      '<div id="paras-scatter" class="paras-scatter"></div></section>';
    html += '</div>';
    if (warns.length) {
      html += '<section class="paras-panel paras-warnings"><h3>Warnings</h3><ul>' +
        warns.slice(0, 20).map((w) => "<li>" + esc(w) + "</li>").join("") +
        '</ul></section>';
    }
    $("paras-body").innerHTML = html;
    renderBars();
    drawScatter();
    document.querySelectorAll("[data-paras-metric]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.topMetric = btn.dataset.parasMetric;
        renderOverview();
      });
    });
  }

  function renderBars() {
    const s = state.summary;
    const meta = metricMeta(state.topMetric);
    const items = (s.top && s.top[state.topMetric]) || [];
    const max = Math.max.apply(null, items.map((n) => n[meta.field] || 0).concat([1e-30]));
    const box = $("paras-bars");
    if (!box) return;
    box.innerHTML = items.map((n) => {
      const value = n[meta.field] || 0;
      const width = (Math.max(0.1, Math.round(1000 * value / max) / 10))
        .toFixed(1);
      return '<button type="button" class="paras-bar-row" data-paras-net="' + esc(n.name) + '">' +
        '<span class="paras-bar-label" title="' + esc(n.name) + '">' + esc(shortName(n.name, 24)) + '</span>' +
        '<span class="paras-bar-track"><span style="width:' + width + '%"></span></span>' +
        '<span class="paras-bar-value">' + esc(meta.fmt(value)) + '</span></button>';
    }).join("") || '<div class="paras-empty">No nets</div>';
    box.querySelectorAll("[data-paras-net]").forEach((btn) => {
      btn.addEventListener("click", () => openNet(btn.dataset.parasNet));
    });
  }

  function drawScatter() {
    const box = $("paras-scatter");
    if (!box) return;
    const all = (state.summary.scatter || []);
    const data = all.slice(0, 1500).filter((n) => n.c_total > 0);
    if (!data.length) {
      box.innerHTML = '<div class="paras-empty">No data</div>';
      return;
    }
    const w = 760, h = 300, left = 58, right = 18, top = 16, bottom = 38;
    const xs = data.map((n) => Math.log10(Math.max(n.c_total * 1e15, 1e-6)));
    const ys = data.map((n) => Math.log10(Math.max(n.r_path, 1e-3)));
    let x0 = Math.min.apply(null, xs), x1 = Math.max.apply(null, xs);
    let y0 = Math.min.apply(null, ys), y1 = Math.max.apply(null, ys);
    if (x1 - x0 < 0.5) { x0 -= 0.5; x1 += 0.5; }
    if (y1 - y0 < 0.5) { y0 -= 0.5; y1 += 0.5; }
    const px = (v) => left + (v - x0) / (x1 - x0) * (w - left - right);
    const py = (v) => top + (y1 - v) / (y1 - y0) * (h - top - bottom);
    const ticks = (a, b) => {
      const out = [];
      for (let i = 0; i <= 4; i++) out.push(a + (b - a) * i / 4);
      return out;
    };
    let svg = '<svg class="paras-scatter-svg" viewBox="0 0 ' + w + ' ' + h + '" role="img">';
    svg += '<rect x="0" y="0" width="' + w + '" height="' + h + '" fill="none"/>';
    ticks(y0, y1).forEach((v) => {
      const y = py(v);
      svg += '<line x1="' + left + '" y1="' + y + '" x2="' + (w - right) + '" y2="' + y + '" class="paras-grid"/>';
      svg += '<text x="' + (left - 8) + '" y="' + (y + 3) + '" class="paras-axis-text" text-anchor="end">10^' + v.toFixed(1) + '</text>';
    });
    ticks(x0, x1).forEach((v) => {
      const x = px(v);
      svg += '<line x1="' + x + '" y1="' + top + '" x2="' + x + '" y2="' + (h - bottom) + '" class="paras-grid"/>';
      svg += '<text x="' + x + '" y="' + (h - bottom + 16) + '" class="paras-axis-text" text-anchor="middle">10^' + v.toFixed(1) + '</text>';
    });
    svg += '<line x1="' + left + '" y1="' + (h - bottom) + '" x2="' + (w - right) + '" y2="' + (h - bottom) + '" class="paras-axis"/>';
    svg += '<line x1="' + left + '" y1="' + top + '" x2="' + left + '" y2="' + (h - bottom) + '" class="paras-axis"/>';
    svg += '<text x="' + (left + (w - left - right) / 2) + '" y="' + (h - 4) + '" class="paras-axis-title" text-anchor="middle">C_total (fF, log)</text>';
    svg += '<text x="14" y="' + (top + (h - top - bottom) / 2) + '" class="paras-axis-title" transform="rotate(-90 14 ' + (top + (h - top - bottom) / 2) + ')" text-anchor="middle">R_path (Ω, log)</text>';
    data.forEach((n) => {
      const x = px(Math.log10(Math.max(n.c_total * 1e15, 1e-6)));
      const y = py(Math.log10(Math.max(n.r_path, 1e-3)));
      const fill = n.coupling_ratio >= 0.8 ? "#b2761f" : "#2a7f8f";
      svg += '<circle data-paras-net="' + esc(n.name) + '" cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) +
        '" r="3" fill="' + fill + '" opacity=".72"><title>' + esc(n.name) + " · " +
        esc(fmtC(n.c_total)) + " · " + esc(fmtR(n.r_path)) + '</title></circle>';
    });
    svg += '</svg>';
    box.innerHTML = svg + (all.length > data.length
      ? '<div class="paras-hint">Showing first ' + data.length + ' / ' + all.length + ' nets</div>' : "");
    box.querySelector("svg").addEventListener("click", (ev) => {
      const circle = ev.target.closest("circle[data-paras-net]");
      if (circle) openNet(circle.dataset.parasNet);
    });
  }

  function netsQuery() {
    const n = state.nets;
    const params = new URLSearchParams();
    params.set("offset", n.offset);
    params.set("limit", n.limit);
    params.set("sort", n.sort);
    params.set("desc", n.desc ? "1" : "0");
    if (n.q) params.set("q", n.q);
    if (n.minC) params.set("min_c", n.minC);
    if (n.minR) params.set("min_r", n.minR);
    if (n.minCoupling) params.set("min_coupling", parseFloat(n.minCoupling) / 100);
    return params.toString();
  }

  async function renderNets() {
    $("paras-body").innerHTML = '<div class="paras-loading">Loading nets…</div>';
    try {
      const data = await api("/api/parasitics/" + encodeURIComponent(state.jobId) + "/nets?" + netsQuery());
      state.netTotal = data.total;
      const n = state.nets;
      const head = [
        ["name", "Net"], ["c_total", "C_total"], ["c_ground", "ground"],
        ["c_coupling", "coupling"], ["coupling_ratio", "Coupling %"],
        ["fanout", "Fanout"], ["r_edges", "R count"], ["c_edges", "C count"],
        ["r_path", "R_path"], ["rc", "RC"],
      ];
      let html = '<div class="paras-toolbar">' +
        '<input id="paras-q" placeholder="Search nets…" value="' + esc(n.q) + '">' +
        '<input id="paras-min-c" type="number" step="any" placeholder="min C (fF)" value="' + esc(n.minC) + '">' +
        '<input id="paras-min-r" type="number" step="any" placeholder="min R (Ω)" value="' + esc(n.minR) + '">' +
        '<input id="paras-min-k" type="number" step="any" placeholder="min coupling %" value="' + esc(n.minCoupling) + '">' +
        '<button type="button" id="paras-apply">Apply</button>' +
        '<button type="button" id="paras-reset">Reset</button>' +
        '<a class="paras-link" href="/api/parasitics/' + encodeURIComponent(state.jobId) + '/export?type=nets">CSV</a>' +
        '</div>';
      html += '<div class="paras-table-wrap"><table class="paras-table"><thead><tr>' +
        head.map(([key, label]) => '<th data-paras-sort="' + key + '"' +
          (n.sort === key ? ' class="sorted"' : '') + '>' + esc(label) +
          (n.sort === key ? (n.desc ? " ↓" : " ↑") : "") + '</th>').join("") +
        '</tr></thead><tbody>';
      html += (data.items || []).map((row) => {
        return '<tr data-paras-net="' + esc(row.name) + '">' +
          '<td title="' + esc(row.name) + '">' + esc(shortName(row.name, 34)) + '</td>' +
          '<td>' + esc(fmtC(row.c_total)) + '</td>' +
          '<td>' + esc(fmtC(row.c_ground)) + '</td>' +
          '<td>' + esc(fmtC(row.c_coupling)) + '</td>' +
          '<td>' + esc(fmtPct(row.coupling_ratio)) + '</td>' +
          '<td>' + esc(row.fanout) + '</td>' +
          '<td>' + esc(row.r_edges) + '</td>' +
          '<td>' + esc(row.c_edges) + '</td>' +
          '<td>' + esc(fmtR(row.r_path)) + '</td>' +
          '<td>' + esc(fmtT(row.rc)) + '</td></tr>';
      }).join("") || '<tr><td colspan="10" class="paras-empty">No matching nets</td></tr>';
      html += '</tbody></table></div>';
      const pages = Math.max(1, Math.ceil(data.total / n.limit));
      const page = Math.floor(n.offset / n.limit) + 1;
      html += '<div class="paras-pager"><button type="button" id="paras-prev"' +
        (n.offset <= 0 ? " disabled" : "") + '>Prev</button>' +
        '<span>' + page + ' / ' + pages + ' · ' + data.total + ' nets</span>' +
        '<button type="button" id="paras-next"' + (n.offset + n.limit >= data.total ? " disabled" : "") +
        '>Next</button></div>';
      $("paras-body").innerHTML = html;
      bindNets();
    } catch (e) {
      showError(e.message || String(e));
    }
  }

  function bindNets() {
    const n = state.nets;
    const apply = () => {
      n.q = ($("paras-q") || {}).value || "";
      n.minC = ($("paras-min-c") || {}).value || "";
      n.minR = ($("paras-min-r") || {}).value || "";
      n.minCoupling = ($("paras-min-k") || {}).value || "";
      n.offset = 0;
      renderNets();
    };
    if ($("paras-apply")) $("paras-apply").addEventListener("click", apply);
    if ($("paras-reset")) $("paras-reset").addEventListener("click", () => {
      state.nets = { offset: 0, limit: 50, sort: "c_total", desc: true, q: "", minC: "", minR: "", minCoupling: "" };
      renderNets();
    });
    if ($("paras-q")) $("paras-q").addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") apply();
    });
    document.querySelectorAll("[data-paras-sort]").forEach((th) => {
      th.addEventListener("click", () => {
        const key = th.dataset.parasSort;
        n.desc = n.sort === key ? !n.desc : true;
        n.sort = key;
        n.offset = 0;
        renderNets();
      });
    });
    if ($("paras-prev")) $("paras-prev").addEventListener("click", () => {
      n.offset = Math.max(0, n.offset - n.limit);
      renderNets();
    });
    if ($("paras-next")) $("paras-next").addEventListener("click", () => {
      n.offset += n.limit;
      renderNets();
    });
    document.querySelectorAll("tr[data-paras-net]").forEach((tr) => {
      tr.addEventListener("click", () => openNet(tr.dataset.parasNet));
    });
  }

  function renderCoupling() {
    const s = state.summary;
    const pairs = s.coupling_pairs || [];
    const cm = s.coupling_matrix || null;
    let names = [];
    const matrix = {};
    let max = 1e-30;
    if (cm && cm.nets && cm.nets.length) {
      names = cm.nets.slice();
      names.forEach((a, i) => names.forEach((b, j) => {
        const value = (cm.values[i] && cm.values[i][j]) || 0;
        if (value > 0) matrix[a + "\u0000" + b] = value;
        if (value > max) max = value;
      }));
    } else {
      const score = {};
      pairs.forEach((p) => {
        score[p.a] = (score[p.a] || 0) + p.c;
        score[p.b] = (score[p.b] || 0) + p.c;
      });
      names = Object.keys(score).sort((a, b) => score[b] - score[a]).slice(0, 12);
      pairs.forEach((p) => { matrix[p.a + "\u0000" + p.b] = p.c; matrix[p.b + "\u0000" + p.a] = p.c; });
      max = Math.max.apply(null, pairs.map((p) => p.c).concat([1e-30]));
    }
    let html = '<div class="paras-toolbar"><span class="paras-hint">Top pairs sorted by total Cc; matrix shows every pair among the top ' +
      names.length + ' related nets.</span>' +
      '<a class="paras-link" href="/api/parasitics/' + encodeURIComponent(state.jobId) +
      '/export?type=coupling">CSV</a></div>';
    html += '<div class="paras-coupling-layout">';
    html += '<section class="paras-panel"><h3>Top coupling pairs</h3><div class="paras-table-wrap"><table class="paras-table"><thead><tr>' +
      '<th>Net A</th><th>Net B</th><th>Cc</th><th>% of A total C</th></tr></thead><tbody>' +
      (pairs.slice(0, 60).map((p) => {
        return '<tr><td data-paras-net="' + esc(p.a) + '" class="clickable">' + esc(shortName(p.a, 22)) + '</td>' +
          '<td data-paras-net="' + esc(p.b) + '" class="clickable">' + esc(shortName(p.b, 22)) + '</td>' +
          '<td>' + esc(fmtC(p.c)) + '</td><td>' + esc(fmtPct(p.ratio_a || 0)) + '</td></tr>';
      }).join("") || '<tr><td colspan="4" class="paras-empty">No coupling pairs</td></tr>') +
      '</tbody></table></div></section>';
    html += '<section class="paras-panel"><h3>Coupling matrix</h3><div class="paras-table-wrap"><table class="paras-matrix"><thead><tr><th></th>' +
      names.map((n) => '<th title="' + esc(n) + '">' + esc(shortName(n, 8)) + '</th>').join("") + '</tr></thead><tbody>';
    names.forEach((row) => {
      html += '<tr><th title="' + esc(row) + '">' + esc(shortName(row, 10)) + '</th>';
      names.forEach((col) => {
        if (row === col) {
          html += '<td class="diag"></td>';
          return;
        }
        const value = matrix[row + "\u0000" + col] || 0;
        const alpha = value > 0 ? Math.min(0.9, 0.12 + 0.78 * value / max) : 0;
        html += '<td data-paras-net="' + esc(row) + '" title="' + esc(row + " ↔ " + col + " · " + fmtC(value)) +
          '" class="clickable" style="background:rgba(42,127,143,' + alpha.toFixed(2) + ')">' +
          (value ? esc((value * 1e15).toFixed(2)) : "") + '</td>';
      });
      html += '</tr>';
    });
    html += '</tbody></table></div><div class="paras-hint">Cells show Cc (fF); click a cell to open the row net.</div></section>';
    html += '</div>';
    $("paras-body").innerHTML = html;
    document.querySelectorAll("[data-paras-net]").forEach((el) => {
      el.addEventListener("click", () => openNet(el.dataset.parasNet));
    });
  }

  async function openNet(name) {
    state.currentNet = name;
    state.termA = "";
    state.termB = "";
    const drawer = $("paras-drawer");
    drawer.hidden = false;
    drawer.innerHTML = '<div class="paras-loading">Loading ' + esc(shortName(name, 30)) + '…</div>';
    try {
      const data = await api("/api/parasitics/" + encodeURIComponent(state.jobId) +
        "/net?name=" + encodeURIComponent(name));
      state.detail = data;
      renderDrawer();
    } catch (e) {
      drawer.innerHTML = '<div class="paras-error">' + esc(e.message || String(e)) + '</div>';
    }
  }

  async function reloadNetPath() {
    if (!state.currentNet) return;
    const url = "/api/parasitics/" + encodeURIComponent(state.jobId) +
      "/net?name=" + encodeURIComponent(state.currentNet) +
      (state.termA ? "&a=" + encodeURIComponent(state.termA) : "") +
      (state.termB ? "&b=" + encodeURIComponent(state.termB) : "");
    try {
      const oldScroll = document.querySelector("#paras-drawer .paras-drawer-scroll");
      const scrollTop = oldScroll ? oldScroll.scrollTop : 0;
      state.detail = await api(url);
      renderDrawer();
      const newScroll = document.querySelector("#paras-drawer .paras-drawer-scroll");
      if (newScroll) newScroll.scrollTop = scrollTop;
    } catch (e) {
      const box = $("paras-path-result");
      if (box) box.innerHTML = '<span class="paras-error">' + esc(e.message || String(e)) + '</span>';
    }
  }

  function renderDrawer() {
    const d = state.detail;
    if (!d) return;
    const n = d.net;
    const terms = (d.terminals || []).slice(0, 60);
    let html = '<div class="paras-drawer-head"><div><h3 title="' + esc(n.name) + '">' +
      esc(shortName(n.name, 34)) + '</h3><div class="paras-hint">' + esc(fmtC(n.c_total)) +
      ' · R ' + esc(fmtR(n.r_path)) + ' · RC ' + esc(fmtT(n.rc)) +
      ' · R ' + esc(n.r_edges || 0) + ' / C ' + esc(n.c_edges || 0) +
      ' / nodes ' + esc(n.nodes || 0) + '</div></div>' +
      '<div class="paras-drawer-actions">' +
      '<button type="button" class="paras-window-btn" id="paras-drawer-window" ' +
      'title="Open this panel in a separate window">Open window</button>' +
      '<button type="button" id="paras-drawer-close" aria-label="Close">×</button>' +
      '</div></div>';
    html += '<div class="paras-drawer-scroll">';
    html += '<div class="paras-kpis compact">' +
      kpi("C_total", fmtC(n.c_total), n.split_source === "report" ? "extractor report" : "DSPF") +
      kpi("ground", fmtC(n.c_ground), "") +
      kpi("Coupling C", fmtRatioC(n.coupling_ratio, n.c_coupling), "of total C") +
      kpi("fanout", String(n.fanout), n.nodes + " nodes") + '</div>';
    html += '<section class="paras-subsection"><h4>Coupling partners</h4><div class="paras-table-wrap"><table class="paras-table small"><thead><tr><th>Partner</th><th>Cc</th><th>Count</th></tr></thead><tbody>' +
      ((d.coupling || []).slice(0, 20).map((p) =>
        '<tr><td data-paras-net="' + esc(p.name) + '" class="clickable" title="' + esc(p.name) + '">' +
        esc(shortName(p.name, 24)) + '</td><td>' + esc(fmtC(p.c)) + '</td><td>' + esc(p.count) + '</td></tr>'
      ).join("") || '<tr><td colspan="3" class="paras-empty">No coupling partner</td></tr>') +
      '</tbody></table></div></section>';
    html += '<section class="paras-subsection"><h4>Two-terminal path resistance</h4>' +
      '<div class="paras-terms">' + terms.map((t) =>
        '<button type="button" class="paras-term' + (state.termA === t ? " a" : "") +
        (state.termB === t ? " b" : "") + '" data-paras-term="' + esc(t) + '" title="' + esc(t) + '">' +
        esc(shortName(t, 18)) + '</button>').join("") + '</div>' +
      '<div id="paras-path-result" class="paras-path-result"></div></section>';
    html += '<section class="paras-subsection"><h4>RC topology</h4><div id="paras-topology" class="paras-topology"></div></section>';
    html += '<section class="paras-subsection"><h4>Elements <span class="paras-hint">' +
      d.elements.resistor_total + ' R / ' + d.elements.capacitor_total + ' C' +
      (d.elements.truncated ? " · truncated" : "") + '</span></h4>' +
      '<div class="paras-table-wrap"><table class="paras-table small"><thead><tr><th>R</th><th>Node</th><th>Ω</th></tr></thead><tbody>' +
      d.elements.resistors.slice(0, 80).map((e) =>
        '<tr><td>R</td><td title="' + esc(e.a + " — " + e.b) + '">' + esc(shortName(e.a, 16)) + " — " +
        esc(shortName(e.b, 16)) + '</td><td>' + esc(fmtR(e.r)) + '</td></tr>').join("") +
      '</tbody></table></div>' +
      '<a class="paras-link" href="/api/parasitics/' + encodeURIComponent(state.jobId) +
      '/export?type=elements&net=' + encodeURIComponent(n.name) + '">Export net elements CSV</a></section>';
    html += '</div>';
    $("paras-drawer").innerHTML = html;
    $("paras-drawer-close").addEventListener("click", () => {
      $("paras-drawer").hidden = true;
    });
    $("paras-drawer-window").addEventListener("click", openDrawerWindow);
    document.querySelectorAll("#paras-drawer [data-paras-net]").forEach((el) => {
      el.addEventListener("click", () => openNet(el.dataset.parasNet));
    });
    document.querySelectorAll("#paras-drawer [data-paras-term]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const term = btn.dataset.parasTerm;
        if (!state.termA || (state.termA && state.termB)) {
          state.termA = term;
          state.termB = "";
        } else {
          state.termB = term;
        }
        reloadNetPath();
      });
    });
    drawPathResult();
    drawTopology();
  }

  function drawPathResult() {
    const box = $("paras-path-result");
    const d = state.detail;
    if (!box || !d) return;
    const a = state.termA, b = state.termB;
    if (!a || !b) {
      box.innerHTML = a ? '<span class="paras-hint">A = ' + esc(a) + " selected; pick B</span>"
        : '<span class="paras-hint">Pick two terminals to measure path resistance</span>';
      return;
    }
    const path = d.path;
    if (!path) {
      box.innerHTML = '<span class="paras-error">The two terminals are not connected in the resistance graph</span>';
      return;
    }
    box.innerHTML = '<strong>' + esc(shortName(a, 18)) + " → " + esc(shortName(b, 18)) + '</strong> · ' +
      'Path R = ' + esc(fmtR(path.r)) + ' · R_eff = ' +
      (d.r_eff == null ? "not computed (net too large or disconnected)" : esc(fmtR(d.r_eff)));
  }

  const TOPO_W = 820;
  const TOPO_H = 360;
  const TOPO_PAD = 30;

  function topoApi(path) {
    return "/api/parasitics/" + encodeURIComponent(state.jobId) + path;
  }

  function layoutUrl(bbox) {
    const q = [
      "x0=" + encodeURIComponent(bbox.x0), "y0=" + encodeURIComponent(bbox.y0),
      "x1=" + encodeURIComponent(bbox.x1), "y1=" + encodeURIComponent(bbox.y1),
      "w=" + TOPO_W, "h=" + TOPO_H, "pad=" + TOPO_PAD,
    ].join("&");
    return topoApi("/layout?" + q);
  }

  function setLayoutButton(on) {
    const btn = document.querySelector('#paras-topology [data-topo="layout"]');
    if (!btn) return;
    btn.classList.toggle("active", !!on);
    btn.setAttribute("aria-pressed", on ? "true" : "false");
  }

  function applyLayout(on) {
    const topo = state.topo;
    if (!topo) return;
    const g = topo.svg.querySelector("#paras-topo-g");
    if (!g) return;
    let img = g.querySelector(".paras-layout-bg");
    if (on && !img) {
      img = document.createElementNS("http://www.w3.org/2000/svg", "image");
      img.setAttribute("class", "paras-layout-bg");
      img.setAttribute("x", "0");
      img.setAttribute("y", "0");
      img.setAttribute("width", String(TOPO_W));
      img.setAttribute("height", String(TOPO_H));
      img.setAttribute("preserveAspectRatio", "none");
      img.setAttribute("href", layoutUrl(topo.bbox));
      img.setAttribute("xlink:href", layoutUrl(topo.bbox));
      img.addEventListener("error", () => {
        img.style.display = "none";
        const btn = document.querySelector('#paras-topology [data-topo="layout"]');
        if (btn) {
          btn.classList.remove("active");
          btn.title = "No layout GDS found for this job";
        }
      });
      g.insertBefore(img, g.firstChild);
    }
    if (img) img.style.display = on ? "" : "none";
    state.layoutOn = !!on;
    setLayoutButton(on);
  }

  function drawTopology() {
    const box = $("paras-topology");
    const d = state.detail;
    if (!box || !d) return;
    const topo = d.topology;
    if (!topo || !topo.nodes || !topo.nodes.length) {
      box.innerHTML = '<div class="paras-empty">No topology data</div>';
      return;
    }
    const w = TOPO_W, h = TOPO_H, pad = TOPO_PAD;
    let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
    topo.nodes.forEach((n) => {
      if (!isFinite(n.x) || !isFinite(n.y)) return;
      x0 = Math.min(x0, n.x); x1 = Math.max(x1, n.x);
      y0 = Math.min(y0, n.y); y1 = Math.max(y1, n.y);
    });
    if (!isFinite(x0)) { x0 = 0; x1 = 1; y0 = 0; y1 = 1; }
    if (x1 - x0 < 1e-9) { x1 += 1; }
    if (y1 - y0 < 1e-9) { y1 += 1; }
    const mx = (x1 - x0) * 0.08, my = (y1 - y0) * 0.08;
    x0 -= mx; x1 += mx; y0 -= my; y1 += my;
    const sx = (w - 2 * pad) / (x1 - x0);
    const sy = (h - 2 * pad) / (y1 - y0);
    const px = (x) => pad + (x - x0) * sx;
    const py = (y) => h - pad - (y - y0) * sy;
    const nodeMap = {};
    topo.nodes.forEach((n) => { nodeMap[n.name] = n; });
    const maxC = Math.max.apply(null, topo.nodes.map((n) => n.c || 0).concat([1e-30]));
    const pathEdges = {};
    if (d.path && d.path.edges) {
      d.path.edges.forEach((e) => { pathEdges[e[0] + "\u0000" + e[1]] = true; pathEdges[e[1] + "\u0000" + e[0]] = true; });
    }
    const lineSvg = (e, a, b, onPath) =>
      '<line x1="' + px(a.x).toFixed(1) + '" y1="' + py(a.y).toFixed(1) +
      '" x2="' + px(b.x).toFixed(1) + '" y2="' + py(b.y).toFixed(1) +
      '" class="' + (onPath ? "paras-topo-path" : "paras-topo-edge") +
      '" data-a="' + esc(e.a) + '" data-b="' + esc(e.b) + '"><title>' +
      esc(e.a + " — " + e.b + " · " + fmtR(e.r)) + '</title></line>';
    let edgeOut = "", pathOut = "";
    topo.edges.forEach((e) => {
      const a = nodeMap[e.a], b = nodeMap[e.b];
      if (!a || !b || !isFinite(a.x) || !isFinite(b.x)) return;
      if (pathEdges[e.a + "\u0000" + e.b]) pathOut += lineSvg(e, a, b, true);
      else edgeOut += lineSvg(e, a, b, false);
    });
    let nodeOut = "", labelOut = "";
    topo.nodes.forEach((n) => {
      if (!isFinite(n.x)) return;
      const r = 2.5 + 7 * Math.sqrt((n.c || 0) / maxC);
      const cls = n.terminal ? "paras-topo-node terminal" : "paras-topo-node";
      nodeOut += '<circle cx="' + px(n.x).toFixed(1) + '" cy="' + py(n.y).toFixed(1) +
        '" r="' + r.toFixed(1) + '" class="' + cls + '" data-node="' + esc(n.name) +
        '"><title>' + esc(n.name + (n.c ? " · " + fmtC(n.c) : "")) + '</title></circle>';
      if (n.terminal) {
        const lx = px(n.x), ly = py(n.y);
        const flip = lx > w * 0.6;
        labelOut += '<text x="' + (flip ? lx - 5 : lx + 5).toFixed(1) +
          '" y="' + (ly < 18 ? ly + 15 : ly - 5).toFixed(1) +
          '" class="paras-topo-label"' + (flip ? ' text-anchor="end"' : '') + '>' +
          esc(portLabel(n.name, 22)) + '</text>';
      }
    });
    /* Dots mark every node the selected path runs through: solid on the inner
     * nodes, a larger hollow ring on the two endpoints. */
    let dotOut = "";
    if (d.path && d.path.edges && d.path.edges.length) {
      const order = pathNodeOrder(d.path.edges, state.termA);
      order.forEach((name, i) => {
        const n = nodeMap[name];
        if (!n || !isFinite(n.x) || !isFinite(n.y)) return;
        const end = i === 0 || i === order.length - 1;
        dotOut += '<circle cx="' + px(n.x).toFixed(1) + '" cy="' + py(n.y).toFixed(1) +
          '" r="' + (end ? 6.3 : 4.5) + '" class="paras-topo-dot' +
          (end ? " end" : "") + '"></circle>';
      });
    }
    /* Path edges go into their own layer after the nodes so a shorted node
     * cannot hide the highlighted R path; labels stay above both. */
    const svg = '<svg class="paras-topo-svg" viewBox="0 0 ' + w + ' ' + h + '" role="img">' +
      '<g id="paras-topo-g">' +
      '<g class="paras-topo-edges">' + edgeOut + '</g>' +
      '<g class="paras-topo-nodes">' + nodeOut + '</g>' +
      '<g class="paras-topo-paths">' + pathOut + '</g>' +
      '<g class="paras-topo-dots">' + dotOut + '</g>' +
      '<g class="paras-topo-labels' + (state.portNamesOn ? "" : " off") + '">' +
      labelOut + '</g>' +
      '</g></svg>';
    box.innerHTML = '<div class="paras-topo-tools">' +
      '<button type="button" data-topo="layout" title="Show layout GDS under the RC graph">Layout</button>' +
      '<button type="button" data-topo="fit" title="Fit RC topology to the window">Fit</button>' +
      '<button type="button" data-topo="names" title="Show port names on terminal nodes">Port names</button>' +
      '</div>' + svg +
      '<div class="paras-topo-legend"><span><i class="dot"></i>Node</span>' +
      '<span><i class="dot terminal"></i>Terminal</span><span><i class="line"></i>R</span>' +
      '<span><i class="line path"></i>Selected path</span>' +
      (topo.simplified ? '<span class="paras-warn">Large net simplified</span>' : '') +
      '</div>';
    const svgEl = box.querySelector("svg");
    const view = enableTopoZoom(svgEl);
    state.topo = {svg: svgEl, bbox: {x0: x0, y0: y0, x1: x1, y1: y1}, view: view};
    box.querySelector('[data-topo="layout"]').addEventListener("click", () => {
      applyLayout(!state.layoutOn);
    });
    box.querySelector('[data-topo="fit"]').addEventListener("click", () => {
      view.fit();
    });
    box.querySelector('[data-topo="names"]').addEventListener("click", () => {
      setPortNames(!state.portNamesOn);
    });
    setLayoutButton(state.layoutOn);
    setPortNames(state.portNamesOn);
    bindTopoHover(svgEl);
    if (state.layoutOn) applyLayout(true);
  }

  function setPortNames(on) {
    state.portNamesOn = !!on;
    const g = document.querySelector("#paras-topology .paras-topo-labels");
    if (g) g.classList.toggle("off", !on);
    const btn = document.querySelector('#paras-topology [data-topo="names"]');
    if (btn) {
      btn.classList.toggle("active", !!on);
      btn.setAttribute("aria-pressed", on ? "true" : "false");
    }
  }

  /* Hovering a node grows it and highlights every resistor touching it, so an
   * internal node can be located without printing all labels at once. */
  function bindTopoHover(svg) {
    if (!svg) return;
    const adj = {};
    Array.prototype.forEach.call(svg.querySelectorAll("line[data-a]"), (ln) => {
      [ln.getAttribute("data-a"), ln.getAttribute("data-b")].forEach((key) => {
        (adj[key] = adj[key] || []).push(ln);
      });
    });
    Array.prototype.forEach.call(svg.querySelectorAll("circle[data-node]"), (c) => {
      const name = c.getAttribute("data-node");
      const r0 = parseFloat(c.getAttribute("r")) || 3;
      c.addEventListener("mouseenter", () => {
        c.setAttribute("r", (r0 * 1.7).toFixed(1));
        c.classList.add("hover");
        (adj[name] || []).forEach((ln) => ln.classList.add("hl"));
      });
      c.addEventListener("mouseleave", () => {
        c.setAttribute("r", r0.toFixed(1));
        c.classList.remove("hover");
        (adj[name] || []).forEach((ln) => ln.classList.remove("hl"));
      });
    });
  }

  function svgPoint(svg, ev) {
    try {
      const pt = svg.createSVGPoint();
      pt.x = ev.clientX; pt.y = ev.clientY;
      const ctm = svg.getScreenCTM();
      if (ctm) {
        const p = pt.matrixTransform(ctm.inverse());
        return {x: p.x, y: p.y};
      }
    } catch (e) { /* fall through */ }
    const rect = svg.getBoundingClientRect();
    return {x: (ev.clientX - rect.left) * TOPO_W / rect.width,
            y: (ev.clientY - rect.top) * TOPO_H / rect.height};
  }

  function enableTopoZoom(svg) {
    if (!svg) return {fit: function () {}};
    const g = svg.querySelector("#paras-topo-g");
    let scale = 1, tx = 0, ty = 0, drag = null;
    const apply = () => {
      g.setAttribute("transform", "translate(" + tx + "," + ty + ") scale(" + scale + ")");
    };
    const fit = () => { scale = 1; tx = 0; ty = 0; apply(); };
    svg.addEventListener("wheel", (ev) => {
      ev.preventDefault();
      const p = svgPoint(svg, ev);
      const next = Math.min(8, Math.max(0.4, scale * (ev.deltaY < 0 ? 1.12 : 0.89)));
      const k = next / scale;
      tx = p.x - (p.x - tx) * k;
      ty = p.y - (p.y - ty) * k;
      scale = next;
      apply();
    }, { passive: false });
    svg.addEventListener("mousedown", (ev) => {
      drag = { x: ev.clientX, y: ev.clientY, tx: tx, ty: ty };
      if (svg.setPointerCapture) {
        try { svg.setPointerCapture(ev.pointerId); } catch (e) { /* mouse event */ }
      }
    });
    svg.addEventListener("mousemove", (ev) => {
      if (!drag) return;
      tx = drag.tx + (ev.clientX - drag.x);
      ty = drag.ty + (ev.clientY - drag.y);
      apply();
    });
    svg.addEventListener("mouseup", () => { drag = null; });
    svg.addEventListener("mouseleave", () => { drag = null; });
    return {fit: fit, apply: apply};
  }

  function openDrawerWindow() {
    const net = state.detail && state.detail.net && state.detail.net.name;
    if (!state.jobId || !net) return;
    const url = "/paras-window.html?job=" + encodeURIComponent(state.jobId) +
      "&net=" + encodeURIComponent(net);
    const geometry = window.PexWindowGeometry
      ? window.PexWindowGeometry.features()
      : "width=760,height=900";
    window.open(url, "_pex88_drawer", geometry);
  }

  function boot() {
    if (!$("paras-modal")) return;
    document.querySelectorAll("[data-paras-close]").forEach((el) => {
      el.addEventListener("click", closeParasitics);
    });
    document.querySelectorAll("#paras-tabs button").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.tab = btn.dataset.parasTab;
        renderBody();
      });
    });
    $("paras-refresh").addEventListener("click", () => {
      if (state.jobId) openParasitics(state.jobId, true);
    });
  }

  window.openParasiticNet = openNet;
  window.openParasitics = openParasitics;
  window.closeParasitics = closeParasitics;
  boot();
})();
