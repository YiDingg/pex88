/* PEX88 page bootstrap: URL prefill, bindings, docs and init. */
const urlParams = new URLSearchParams(location.search);
const authReady = (async () => {
  try {
    const current = await fetch("/api/memory", { cache: "no-store" });
    if (current.ok) return true;
    if (current.status !== 401) return false;
    const token = window.prompt("Enter the PEX88 access token:") || "";
    if (!token) return false;
    const res = await fetch("/api/auth", { method: "POST",
      headers: { "X-PEX88-Token": token }, credentials: "same-origin" });
    return res.ok;
  } catch (e) {
    return false;
  }
})();
async function prefillFromUrl() {
  const q = urlParams;
  const prefillKeys = ["cell", "gds", "cdl", "lib", "cdslib", "task_dir"];
  const hasPrefill = prefillKeys.some((key) => (q.get(key) || "").trim());
  if (hasPrefill) state.prefillGuard = true;

  // Resolve Technology before writing any field.  An explicit tech wins; a
  // legacy/menu URL without it falls back to the library's data.dm techLibName.
  const ids = (state.config.technologies || []).map((item) => item.id);
  let tech = (q.get("tech") || "").trim().toLowerCase();
  if (!ids.includes(tech)) {
    const lib = (q.get("lib") || "").trim();
    const cdslib = (q.get("cdslib") || "").trim();
    if (lib || cdslib) {
      let url = "/api/infer-tech?lib=" + encodeURIComponent(lib) +
                "&cdslib=" + encodeURIComponent(cdslib);
      try {
        const inferred = await api(url);
        if (ids.includes(inferred.technology)) tech = inferred.technology;
      } catch (e) {
        console.warn("Technology inference failed:", e.message);
      }
    }
  }
  if (ids.includes(tech)) {
    $("technology").value = tech;
    applyTechnology();
    state.prefillTech = tech;
    state.prefillGuard = false;
  } else if (hasPrefill) {
    setMsg("Technology could not be inferred for this library; select it before extraction. " +
           "Prefilled fields will not be saved until then.", "warn");
  }

  const mode = q.get("mode");
  if (mode === "lib" || mode === "file") setMode(mode);
  const pathKeys = new Set(["gds", "cdl", "cdslib", "out_root"]);
  for (const key of ["cell", "gds", "cdl", "lib", "view", "cdl_view", "cdslib", "out_root", "task_dir"]) {
    const v = q.get(key);
    if (!v) continue;
    if (pathKeys.has(key)) setPath(key, v);
    else $(key).value = v;
  }
  if (q.get("task_dir")) {
    setMsg("GDS/CDL exported from Virtuoso; confirm the parameters and click Start extraction.", "ok");
  }
  if (q.get("job")) {
    setTimeout(() => selectJob(q.get("job")), 400);
  }
  if (q.get("details")) {
    setTimeout(() => showDetails(q.get("details")), 500);
  }
}

function bind() {
  document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));
  PATH_IDS.forEach((id) => {
    const el = $(id);
    if (!el) return;
    el.addEventListener("focus", () => {
      const v = el.dataset.full || "";
      el.value = v;
      try { el.setSelectionRange(v.length, v.length); } catch (e) {}
    });
    el.addEventListener("input", () => { el.dataset.full = el.value; });
    el.addEventListener("blur", () => { setPath(id, el.dataset.full || ""); });
  });
  document.querySelectorAll(".copy-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const el = $(btn.dataset.copy);
      const v = fullPath(el);
      try {
        await navigator.clipboard.writeText(v);
        setMsg("Copied path: " + v, "ok");
      } catch (e) {
        setMsg("Copy failed; select the field manually: " + v, "error");
      }
    });
  });
  // Capture the old technology's fields before applyTechnology() overwrites them,
  // and send that snapshot without the debounce so it cannot be swallowed.
  $("technology").addEventListener("change", () => {
    clearTimeout(prefsTimer);
    const prev = Object.assign({}, prefsPending || prefsBody(false));
    prefsPending = null;
    delete prev.remember_technology;
    // A menu prefill may have written T12 fields while the old technology was
    // still selected.  In that case the old snapshot is polluted: drop it
    // instead of saving it as the old technology's memory.
    const guarded = state.prefillGuard;
    state.prefillGuard = false;
    applyTechnology();
    const next = prefsBody(true);
    // Chain so the new technology's snapshot is the last write server-side.
    if (guarded) sendPrefs(next);
    else sendPrefs(prev).then(() => sendPrefs(next));
  });
  ["format", "level", "threads", "temp"].forEach((id) => {
    $(id).addEventListener("change", () => {
      if (id === "format") updateAutoPlanField();
      savePrefs(false);
    });
  });
  $("auto_plan").addEventListener("change", () => savePrefs(false));
  ["threads", "temp"].forEach((id) => {
    $(id).addEventListener("input", () => savePrefs(false));
  });
  ["cell", "lib", "cdslib"].forEach((id) => {
    $(id).addEventListener("input", () => savePrefs(false));
  });
  window.addEventListener("resize", () => {
    document.querySelectorAll(".job-title").forEach(updateTitleBar);
  });
  $("power_nets").addEventListener("input", () => { state.powerConfirmed = false; });
  $("detect-btn").addEventListener("click", detect);
  $("extract-btn").addEventListener("click", extractInputs);
  $("run-form").addEventListener("submit", submitForm);
  $("refresh-btn").addEventListener("click", refreshJobs);
  $("jobs").addEventListener("wheel", (ev) => {
    const pane = ev.target.closest && ev.target.closest(".job-title, .job-path");
    if (!pane || pane.scrollWidth <= pane.clientWidth) return;
    if (Math.abs(ev.deltaY) > Math.abs(ev.deltaX)) {
      pane.scrollLeft += ev.deltaY;
      ev.preventDefault();
      if (pane.classList.contains("job-title")) {
        pane.classList.add("scrolling");
        clearTimeout(pane._scrollTimer);
        pane._scrollTimer = setTimeout(() => pane.classList.remove("scrolling"), 800);
      }
    }
  }, { passive: false });
  $("jobs").addEventListener("click", (ev) => {
    const btn = ev.target.closest("button[data-act]");
    if (btn) {
      ev.stopPropagation();
      const id = btn.dataset.id;
      if (btn.dataset.act === "cancel") cancelJob(id);
      if (btn.dataset.act === "copy") copyTask(id);
      if (btn.dataset.act === "open") openFolder(id);
      if (btn.dataset.act === "apply") applyJobSetup(id);
      if (btn.dataset.act === "details") showDetails(id);
      if (btn.dataset.act === "parasitics" && window.openParasitics) window.openParasitics(id);
      if (btn.dataset.act === "reduction" && window.openReduction) window.openReduction(id);
      if (btn.dataset.act === "createview") openCreateView(id);
      if (btn.dataset.act === "log") selectJob(id);
      if (btn.dataset.act === "showall") {
        state.showAllJobs = !state.showAllJobs;
        renderJobs();
      }
      return;
    }
    const job = ev.target.closest(".job");
    if (!job) return;
    // Dragging to select text fires mouseup then click; selecting the job here
    // would re-render the list and destroy the selection before it is copied.
    if (selectionInside(job)) return;
    selectJob(job.dataset.id);
  });
  $("details-close").addEventListener("click", closeDetails);
  $("details-modal").addEventListener("click", (ev) => {
    if (ev.target === $("details-modal")) closeDetails();
  });
  $("details-body").addEventListener("click", (ev) => {
    const btn = ev.target.closest("button[data-rc-open]");
    if (!btn) return;
    closeDetails();
    if (window.openReduction) window.openReduction(btn.dataset.rcOpen);
  });
  $("details-body").addEventListener("click", (ev) => {
    const btn = ev.target.closest("button[data-view-open]");
    if (!btn) return;
    closeDetails();
    openCreateView(btn.dataset.viewOpen);
  });
  const openLvs = () => {
    $("lvs-mode").value = (state.lvs || {}).virtual_connect || "power_ground";
    $("lvs-filter").value = ((state.lvs || {}).lvs_filter || []).join(", ");
    $("lvs-note").textContent = lvsNote($("lvs-mode").value);
    $("lvs-msg").textContent = "";
    $("lvs-modal").hidden = false;
  };
  const closeLvs = () => { $("lvs-modal").hidden = true; };
  $("lvs-btn").addEventListener("click", openLvs);
  $("lvs-close").addEventListener("click", closeLvs);
  $("lvs-modal").addEventListener("click", (ev) => {
    if (ev.target === $("lvs-modal")) closeLvs();
  });
  $("lvs-mode").addEventListener("change", () => {
    $("lvs-note").textContent = lvsNote($("lvs-mode").value);
  });
  $("lvs-save").addEventListener("click", async () => {
    const mode = $("lvs-mode").value;
    const filters = $("lvs-filter").value.split(/[,\s;]+/)
      .map((x) => x.trim()).filter(Boolean);
    for (const entry of filters) {
      if (!/^[A-Za-z0-9_.]+ OPEN$/.test(entry)) {
        $("lvs-msg").textContent = "LVS FILTER entries must look like 'egncap OPEN'";
        $("lvs-msg").className = "hint error";
        return;
      }
    }
    try {
      await api("/api/lvs", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ technology: state.technology,
                               lvs: { virtual_connect: mode, lvs_filter: filters } }),
      });
    } catch (e) {
      $("lvs-msg").textContent = "Save failed: " + e.message;
      $("lvs-msg").className = "hint error";
      return;
    }
    state.lvs = { virtual_connect: mode, lvs_filter: filters };
    state.config.lvs_last = state.config.lvs_last || {};
    state.config.lvs_last[state.technology] = state.lvs;
    updateLvsSummary();
    closeLvs();
  });
  $("power_nets").addEventListener("input", updateLvsSummary);
  $("overwrite-ok").addEventListener("click", () => closeOverwriteModal(true));
  $("overwrite-cancel").addEventListener("click", () => closeOverwriteModal(false));
  $("overwrite-modal").addEventListener("click", (ev) => {
    if (ev.target === $("overwrite-modal")) closeOverwriteModal(false);
  });
  $("ask-ok").addEventListener("click", () => closeAskModal(true));
  $("ask-cancel").addEventListener("click", () => closeAskModal(false));
  $("ask-modal").addEventListener("click", (ev) => {
    if (ev.target === $("ask-modal")) closeAskModal(false);
  });
  $("xcell-gate").addEventListener("click", () => closeXcellModal("gate"));
  $("xcell-continue").addEventListener("click", () => closeXcellModal("continue"));
  $("xcell-cancel").addEventListener("click", () => closeXcellModal(null));
  $("xcell-modal").addEventListener("click", (ev) => {
    if (ev.target === $("xcell-modal")) closeXcellModal(null);
  });
  $("ok-close").addEventListener("click", closeOkModal);
  $("ok-modal").addEventListener("click", (ev) => {
    if (ev.target === $("ok-modal")) closeOkModal();
  });
  $("view-close").addEventListener("click", closeCreateView);
  $("view-create-btn").addEventListener("click", createSpfView);
  $("view-modal").addEventListener("click", (ev) => {
    if (ev.target === $("view-modal")) closeCreateView();
  });
  document.querySelectorAll("[data-browse]").forEach((btn) => {
    btn.addEventListener("click", () => openBrowse(btn.dataset.browse));
  });
  $("browse-close").addEventListener("click", closeBrowse);
  $("browse-cancel").addEventListener("click", closeBrowse);
  $("browse-up").addEventListener("click", () => {
    if (browseState.parent) browseTo(browseState.parent);
  });
  $("browse-use").addEventListener("click", useBrowsedPath);
  $("browse-list").addEventListener("click", (ev) => {
    const row = ev.target.closest(".browse-row");
    if (!row) return;
    if (row.dataset.dir === "1") {
      browseTo(row.dataset.path);
      return;
    }
    if (browseState.mode === "dir") {
      $("browse-msg").textContent = "Open a folder, then use the button below.";
      return;
    }
    $("browse-list").querySelectorAll(".browse-row.sel").forEach((el) => el.classList.remove("sel"));
    row.classList.add("sel");
    browseState.selected = row.dataset.path;
    $("browse-use").disabled = false;
  });
  $("browse-list").addEventListener("dblclick", (ev) => {
    const row = ev.target.closest(".browse-row");
    if (row && row.dataset.dir !== "1" && browseState.mode !== "dir") {
      browseState.selected = row.dataset.path;
      useBrowsedPath();
    }
  });
  $("browse-modal").addEventListener("click", (ev) => {
    if (ev.target === $("browse-modal")) closeBrowse();
  });
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") {
      const ow = $("overwrite-modal");
      if (ow && !ow.hidden) { closeOverwriteModal(false); return; }
      closeDetails(); closeCreateView(); closeOkModal(); closeAskModal(false); closeBrowse(); closeDocs();
      if (window.closeParasitics) window.closeParasitics();
    }
    if (ev.key === "F1") {
      ev.preventDefault();
      openDocs("");
    }
  });
  $("docs-btn").addEventListener("click", () => openDocs(""));
  const restartBtn = $("restart-btn");
  if (restartBtn) restartBtn.addEventListener("click", restartService);
  const docsLangBtn = document.getElementById("docs-lang");
  if (docsLangBtn) {
    docsLangBtn.addEventListener("click", () => {
      setDocsLang(docsLang() === "zh" ? "en" : "zh");
    });
  }
  const docsBody = document.getElementById("docs-body");
  if (docsBody) {
    docsBody.addEventListener("click", (ev) => {
      const a = ev.target.closest("a");
      if (!a) return;
      const m = (a.getAttribute("href") || "").match(/^([\w.-]+)\.md(?:#.*)?$/);
      if (!m) return;
      ev.preventDefault();
      loadDoc(m[1]);
    });
  }
  document.querySelectorAll("[data-doc-close]").forEach((el) => {
    el.addEventListener("click", closeDocs);
  });
  window.addEventListener("resize", refreshPaths);
}

const DOCS_LANG_KEY = "pex88.docs.lang";
const DOCS_LANG_LABEL = { en: "切换为中文", zh: "Change to English" };
const docsState = { docs: [], loaded: false, current: "", lang: "" };

function docsLangDefault() {
  const q = new URLSearchParams(location.search).get("lang");
  if (q === "en" || q === "zh") return q;
  let saved = "";
  try { saved = localStorage.getItem(DOCS_LANG_KEY) || ""; } catch (e) { saved = ""; }
  if (saved === "en" || saved === "zh") return saved;
  return (navigator.language || "").toLowerCase().startsWith("zh") ? "zh" : "en";
}

function docsLang() {
  if (!docsState.lang) docsState.lang = docsLangDefault();
  return docsState.lang;
}

function docsTitle(doc) {
  const titles = doc.titles || { en: doc.title || "" };
  return titles[docsLang()] || titles.en || doc.title || doc.id;
}

function docsBody(doc) {
  const bodies = doc.html;
  if (typeof bodies === "string") return bodies;
  if (!bodies || typeof bodies !== "object") return "";
  return bodies[docsLang()] || bodies.en || "";
}

function updateDocsLangButton() {
  const btn = document.getElementById("docs-lang");
  if (!btn) return;
  const lang = docsLang();
  btn.textContent = DOCS_LANG_LABEL[lang] || "中文";
  btn.title = lang === "zh" ? "Switch documentation to English" : "切换文档为中文";
  btn.setAttribute("aria-label", btn.title);
}

function renderDocsNav() {
  const nav = document.getElementById("docs-nav");
  if (!nav) return;
  nav.innerHTML = "";
  docsState.docs.forEach((doc) => {
    const a = document.createElement("a");
    a.href = "#";
    a.textContent = docsTitle(doc);
    a.dataset.doc = doc.id;
    a.addEventListener("click", (ev) => {
      ev.preventDefault();
      loadDoc(doc.id);
    });
    nav.appendChild(a);
  });
  nav.querySelectorAll("a").forEach((a) => {
    a.classList.toggle("active", a.dataset.doc === docsState.current);
  });
  updateDocsLangButton();
}

function setDocsLang(lang) {
  if (lang !== "en" && lang !== "zh") return;
  docsState.lang = lang;
  try { localStorage.setItem(DOCS_LANG_KEY, lang); } catch (e) { /* private mode */ }
  renderDocsNav();
  if (docsState.current) loadDoc(docsState.current);
  else updateDocsLangButton();
}

async function loadDocIndex() {
  if (docsState.loaded) return docsState.docs;
  const idx = await api("/api/docs");
  docsState.docs = idx.docs || [];
  docsState.loaded = true;
  const generated = document.getElementById("docs-generated");
  if (generated) generated.textContent = idx.generated ? "built " + idx.generated : "";
  renderDocsNav();
  return docsState.docs;
}

async function loadDoc(id) {
  await loadDocIndex();
  const doc = await api("/api/docs/" + encodeURIComponent(id));
  docsState.current = doc.id;
  document.getElementById("docs-page-title").textContent = docsTitle(doc);
  document.getElementById("docs-body").innerHTML = docsBody(doc);
  document.getElementById("docs-nav").querySelectorAll("a").forEach((a) => {
    a.classList.toggle("active", a.dataset.doc === doc.id);
  });
  const full = document.getElementById("docs-full");
  if (full) full.href = "/docs/" + encodeURIComponent(doc.id);
  setDocParam(doc.id);
  document.getElementById("docs-body").scrollTop = 0;
}

function docIdFromParam() {
  return new URLSearchParams(location.search).get("doc") || "";
}

function setDocParam(id) {
  const u = new URL(location.href);
  if (id) u.searchParams.set("doc", id); else u.searchParams.delete("doc");
  history.replaceState(null, "", u.pathname + u.search + u.hash);
}

function openDocs(id) {
  const modal = document.getElementById("docs-modal");
  modal.hidden = false;
  document.body.classList.add("docs-open");
  loadDoc(id || docIdFromParam() || "readme").catch((e) => {
    document.getElementById("docs-body").innerHTML =
      '<p class="docs-error">Cannot load documentation: ' +
      esc(e.message || String(e)) + "</p>";
  });
}

function closeDocs() {
  const modal = document.getElementById("docs-modal");
  if (!modal || modal.hidden) return;
  modal.hidden = true;
  document.body.classList.remove("docs-open");
  setDocParam("");
}

async function init() {
  bind();
  if (!(await authReady)) {
    setMsg("Authentication failed. Reload and provide a valid token.", "error");
    return;
  }
  if (docIdFromParam()) openDocs("");
  try { await loadConfig(); } catch (e) { setMsg("Failed to load configuration: " + e.message, "error"); }
  await prefillFromUrl();
  await refreshJobs();
  const scheduleRefresh = () => {
    const active = state.jobs.some((j) => j.status === "queued" ||
      j.status === "running" || j.status === "cancelling");
    setTimeout(async () => {
      await refreshJobs();
      scheduleRefresh();
    }, active ? 2000 : 5000);
  };
  scheduleRefresh();
  refreshMemory();
  setInterval(refreshMemory, 5000);
  setInterval(tickElapsed, 1000);
  setInterval(() => pollLog(false), 1000);
}

init();
