/* Remember the PEX88 net window geometry (one global position + size). */
(function () {
  var KEY = "pex88.parasWindow.v1";
  var MIN_W = 520;
  var MIN_H = 460;
  var DEFAULT_W = 760;
  var DEFAULT_H = 900;

  function clamp(v, lo, hi) {
    return Math.min(Math.max(v, lo), hi);
  }

  function isNum(v) {
    return typeof v === "number" && isFinite(v);
  }

  function load() {
    try {
      var g = JSON.parse(localStorage.getItem(KEY) || "null");
      return g && typeof g === "object" ? g : null;
    } catch (e) {
      return null;
    }
  }

  function save(g) {
    try {
      localStorage.setItem(KEY, JSON.stringify(g));
    } catch (e) {
      /* private mode or quota: geometry is only a convenience */
    }
  }

  /* Fit a stored rectangle onto the current screen. */
  function sanitize(g) {
    g = g || {};
    var sw = window.screen.availWidth || window.screen.width || 1280;
    var sh = window.screen.availHeight || window.screen.height || 800;
    var w = clamp(isNum(g.width) ? Math.round(g.width) : DEFAULT_W, MIN_W, sw);
    var h = clamp(isNum(g.height) ? Math.round(g.height) : DEFAULT_H, MIN_H, sh);
    var left = isNum(g.left) ? Math.round(g.left) : Math.round((sw - w) / 2);
    var top = isNum(g.top) ? Math.round(g.top) : Math.round((sh - h) / 2);
    return {
      left: clamp(left, 0, Math.max(0, sw - w)),
      top: clamp(top, 0, Math.max(0, sh - h)),
      width: w,
      height: h
    };
  }

  /* window.open feature string built from the remembered geometry. */
  function features() {
    var g = sanitize(load());
    return "left=" + g.left + ",top=" + g.top +
      ",width=" + g.width + ",height=" + g.height;
  }

  /* Inside the popup: persist size on resize and position on close. */
  function track() {
    var timer = null;
    function snapshot() {
      var w = window.outerWidth;
      var h = window.outerHeight;
      if (!w || !h) return;
      save({
        left: window.screenX,
        top: window.screenY,
        width: w,
        height: h
      });
    }
    function schedule() {
      clearTimeout(timer);
      timer = setTimeout(snapshot, 250);
    }
    window.addEventListener("resize", schedule);
    window.addEventListener("beforeunload", snapshot);
    window.addEventListener("pagehide", snapshot);
  }

  window.PexWindowGeometry = {features: features, track: track, sanitize: sanitize};
})();
