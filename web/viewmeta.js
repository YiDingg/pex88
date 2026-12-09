/* Render pex88_info.json (existing view) and the diff against this run. */
(function () {
  function esc(text) {
    return String(text === null || text === undefined ? "" : text).replace(
      /[&<>"']/g,
      function (ch) {
        return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
      });
  }

  function value(v) {
    if (v === null || v === undefined || v === "") return "—";
    return String(v);
  }

  function summaryLines(s) {
    var parts = [];
    if (!s) return parts;
    var head = ["PEX88 " + (s.version || "?")];
    if (s.created) head.push(s.created);
    if (s.label) head.push(s.label);
    if (s.job_id) head.push("job " + s.job_id);
    var spec = [s.technology, s.level, s.corner].filter(Boolean).join(" / ");
    if (s.temp !== null && s.temp !== undefined) {
      spec = spec ? spec + " / " + s.temp + " °C" : s.temp + " °C";
    }
    if (spec) head.push(spec);
    parts.push('<p class="meta-line"><b>' + esc(head.join(" · ")) + "</b></p>");
    if (s.algorithm) {
      var red = "RC reduction: " + s.algorithm + " / " + s.ground_mode +
        " / K=" + s.kcc;
      if (s.nets_reduced !== null && s.nets_reduced !== undefined) {
        red += " · " + s.nets_reduced + " nets, " + value(s.r_elements) +
          " R, " + value(s.c_elements) + " C, " + value(s.cc_pairs) + " CC pairs";
      }
      parts.push('<p class="meta-line">' + esc(red) + "</p>");
    }
    if (s.netlist) parts.push('<p class="meta-line mono">' + esc(s.netlist) + "</p>");
    return parts;
  }

  function render(container, info) {
    if (!container) return;
    if (!info || !info.exists) {
      container.innerHTML = "";
      container.hidden = true;
      return;
    }
    var parts = [];
    if (info.pex88_missing) {
      parts.push('<p class="meta-note">No pex88_info.json in this view (created ' +
        "before PEX88 0.6.14). Its settings cannot be compared; the overwrite " +
        "will still replace the view.</p>");
    } else {
      parts = parts.concat(summaryLines(info.pex88_summary));
    }
    var rows = info.pex88_diff || [];
    if (rows.length) {
      parts.push('<table class="meta-table"><thead><tr><th>Field</th>' +
        "<th>Existing view</th><th>This run</th></tr></thead><tbody>");
      rows.forEach(function (row) {
        var cls = row.changed ? ' class="diff"' : "";
        parts.push("<tr" + cls + "><td>" + esc(row.label) + "</td><td>" +
          esc(value(row.old)) + "</td><td>" + esc(value(row.new)) + "</td></tr>");
      });
      parts.push("</tbody></table>");
      var count = rows.filter(function (row) { return row.changed; }).length;
      parts.push('<p class="meta-note">' + (count
        ? count + " field(s) differ from this run (highlighted)."
        : "No field differs from this run.") + "</p>");
    }
    container.innerHTML = parts.join("");
    container.hidden = false;
  }

  window.PexMeta = { render: render };
})();
