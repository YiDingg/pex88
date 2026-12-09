from pathlib import Path

p = Path("web/parasitics.js")
s = p.read_text(encoding="utf-8")
s = s.replace('''    detail: null,
    currentNet: "",
    termA: "",
    termB: "",
  };''', '''    detail: null,
    currentNet: "",
    termA: "",
    termB: "",
    layoutOn: false,
    topo: null,
  };''')
start = s.index("  function drawTopology() {")
end = s.index("\n  function boot() {", start)
new = r'''  const TOPO_W = 820;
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
    let svg = '<svg class="paras-topo-svg" viewBox="0 0 ' + w + ' ' + h + '" role="img">' +
      '<g id="paras-topo-g">';
    topo.edges.forEach((e) => {
      const a = nodeMap[e.a], b = nodeMap[e.b];
      if (!a || !b || !isFinite(a.x) || !isFinite(b.x)) return;
      const onPath = pathEdges[e.a + "\u0000" + e.b];
      svg += '<line x1="' + px(a.x).toFixed(1) + '" y1="' + py(a.y).toFixed(1) +
        '" x2="' + px(b.x).toFixed(1) + '" y2="' + py(b.y).toFixed(1) +
        '" class="' + (onPath ? "paras-topo-path" : "paras-topo-edge") + '"><title>' +
        esc(e.a + " — " + e.b + " · " + fmtR(e.r)) + '</title></line>';
    });
    topo.nodes.forEach((n) => {
      if (!isFinite(n.x)) return;
      const r = 2.5 + 7 * Math.sqrt((n.c || 0) / maxC);
      const cls = n.terminal ? "paras-topo-node terminal" : "paras-topo-node";
      svg += '<circle cx="' + px(n.x).toFixed(1) + '" cy="' + py(n.y).toFixed(1) +
        '" r="' + r.toFixed(1) + '" class="' + cls + '"><title>' +
        esc(n.name + (n.c ? " · " + fmtC(n.c) : "")) + '</title></circle>';
      if (n.terminal) {
        svg += '<text x="' + (px(n.x) + 5).toFixed(1) + '" y="' + (py(n.y) - 5).toFixed(1) +
          '" class="paras-topo-label">' + esc(shortName(n.name, 18)) + '</text>';
      }
    });
    svg += '</g></svg>';
    box.innerHTML = '<div class="paras-topo-tools">' +
      '<button type="button" data-topo="layout" title="Show layout GDS under the RC graph">Layout</button>' +
      '<button type="button" data-topo="fit" title="Fit RC topology to the window">Fit</button>' +
      '<button type="button" data-topo="window" title="Open this topology in a separate window">Open window</button>' +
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
    box.querySelector('[data-topo="window"]').addEventListener("click", openTopoWindow);
    setLayoutButton(state.layoutOn);
    if (state.layoutOn) applyLayout(true);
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

  function openTopoWindow() {
    const topo = state.topo;
    if (!topo) return;
    const win = window.open("", "_pex88_topo", "width=1200,height=760");
    if (!win) return;
    const svg = topo.svg.cloneNode(true);
    const g = svg.querySelector("#paras-topo-g");
    if (g) g.setAttribute("transform", "translate(0,0) scale(1)");
    svg.setAttribute("width", "100%");
    svg.setAttribute("height", "100%");
    const css = [
      "html,body{margin:0;height:100%;background:#f8fbfc;overflow:hidden}",
      "body{font-family:Arial,Helvetica,sans-serif}",
      "svg{display:block;width:100vw;height:100vh;cursor:grab}",
      "svg:active{cursor:grabbing}",
      ".paras-topo-edge{stroke:#9fb3c2;stroke-width:.8}",
      ".paras-topo-path{stroke:#c0392b;stroke-width:1.8}",
      ".paras-topo-node{fill:#2a7f8f;opacity:.75}",
      ".paras-topo-node.terminal{fill:#d68910;stroke:#7a4e0d;stroke-width:.7;opacity:1}",
      ".paras-topo-label{font-size:12px;fill:#243746;paint-order:stroke;stroke:#f8fbfc;stroke-width:2px}",
      ".paras-layout-bg{pointer-events:none}",
    ].join("");
    const script = [
      "(function(){",
      "var svg=document.querySelector('svg');var g=svg.querySelector('#paras-topo-g');",
      "var s=1,tx=0,ty=0,drag=null;",
      "function apply(){g.setAttribute('transform','translate('+tx+','+ty+') scale('+s+')');}",
      "function pt(ev){var p=svg.createSVGPoint();p.x=ev.clientX;p.y=ev.clientY;",
      "var m=svg.getScreenCTM();return m?p.matrixTransform(m.inverse()):{x:ev.offsetX,y:ev.offsetY};}",
      "svg.addEventListener('wheel',function(ev){ev.preventDefault();var p=pt(ev);",
      "var n=Math.min(8,Math.max(.4,s*(ev.deltaY<0?1.12:.89)));var k=n/s;",
      "tx=p.x-(p.x-tx)*k;ty=p.y-(p.y-ty)*k;s=n;apply();},{passive:false});",
      "svg.addEventListener('mousedown',function(ev){drag={x:ev.clientX,y:ev.clientY,tx:tx,ty:ty};});",
      "svg.addEventListener('mousemove',function(ev){if(!drag)return;tx=drag.tx+ev.clientX-drag.x;ty=drag.ty+ev.clientY-drag.y;apply();});",
      "svg.addEventListener('mouseup',function(){drag=null;});",
      "svg.addEventListener('mouseleave',function(){drag=null;});",
      "svg.addEventListener('dblclick',function(){s=1;tx=0;ty=0;apply();});",
      "})();",
    ].join("");
    win.document.open();
    win.document.write('<!doctype html><html><head><meta charset="utf-8">' +
      '<base href="' + window.location.origin + '/"><style>' + css + '</style></head><body>' +
      svg.outerHTML + '<script>' + script + '<\/script></body></html>');
    win.document.close();
  }
'''
s = s[:start] + new + s[end:]
p.write_text(s, encoding="utf-8")
print("replaced", len(new))
