/* Shared value formatters for the parasitic and reduction panels. */
(function () {
  function C(f, zeroText) {
    if (!isFinite(f)) return "-";
    if (f === 0) return zeroText === undefined ? "0" : zeroText;
    if (f < 1e-24) return zeroText === undefined ? "0" : zeroText;
    if (f >= 1e-12) return (f * 1e12).toFixed(3) + " pF";
    // UI floor is fF: never show aF or smaller units.
    return (f * 1e15).toFixed(3) + " fF";
  }

  function R(r, ascii) {
    if (!isFinite(r)) return "-";
    var units = ascii ? [" MOhm", " kOhm", " Ohm"] : [" MΩ", " kΩ", " Ω"];
    if (r >= 1e6) return (r / 1e6).toFixed(3) + units[0];
    if (r >= 1e3) return (r / 1e3).toFixed(3) + units[1];
    return r.toFixed(3) + units[2];
  }

  function Pct(x, digits) {
    if (!isFinite(x)) return "-";
    return (x * 100).toFixed(digits === undefined ? 1 : digits) + " %";
  }

  function Bytes(n) {
    if (!n && n !== 0) return "-";
    if (n >= 1048576) return (n / 1048576).toFixed(1) + " MB";
    if (n >= 1024) return (n / 1024).toFixed(1) + " KB";
    return n + " B";
  }

  window.PexFmt = {C: C, R: R, Pct: Pct, Bytes: Bytes};
})();
