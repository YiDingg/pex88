"""Render a GDS layout crop as a transparent SVG background.

The RC topology viewer already has DSPF node coordinates in micrometres.
The task directory keeps the submitted GDS, so the same coordinates can be
used to draw the layout underneath the RC graph without opening Virtuoso.
Only polygons and paths are rendered; text and properties are ignored.

The GDS reader is deliberately small: it supports BOUNDARY, PATH, SREF and
AREF, which cover the standard-cell and analog layouts submitted to PEX88.
"""

import math
import re
import struct
from pathlib import Path

from ..log import warn

MAX_ELEMENTS = 250000
MAX_DEPTH = 16

# Muted editorial palette; each layer keeps one colour at 15 % fill.
PALETTE = [
    "#4C78A8", "#E45756", "#54A24B", "#F58518", "#72B7B2", "#B279A2",
    "#EECA3B", "#9D755D", "#BAB0AC", "#FF9DA6", "#79706E", "#D67195",
]

_REC = {
    0x00: "HEADER", 0x01: "BGNLIB", 0x02: "LIBNAME", 0x03: "UNITS",
    0x04: "ENDLIB", 0x05: "BGNSTR", 0x06: "STRNAME", 0x07: "ENDSTR",
    0x08: "BOUNDARY", 0x09: "PATH", 0x0A: "SREF", 0x0B: "AREF",
    0x0C: "TEXT", 0x0D: "LAYER", 0x0E: "DATATYPE", 0x0F: "WIDTH",
    0x10: "XY", 0x11: "ENDEL", 0x12: "SNAME", 0x13: "COLROW",
    0x16: "TEXTTYPE", 0x17: "PRESENTATION", 0x19: "STRING",
    0x1A: "STRANS", 0x1B: "MAG", 0x1C: "ANGLE", 0x21: "PATHTYPE",
}


def _real8(raw):
    """Decode a GDSII 8-byte real (excess-64 exponent, 56-bit mantissa)."""
    if len(raw) < 8:
        return 0.0
    sign = -1.0 if raw[0] & 0x80 else 1.0
    exponent = (raw[0] & 0x7F) - 64
    mantissa = int.from_bytes(raw[1:8], "big") / float(1 << 56)
    return sign * mantissa * (16.0 ** exponent)


def _ints(raw):
    return [int.from_bytes(raw[i:i + 4], "big", signed=True)
            for i in range(0, len(raw) - 3, 4)]


def _pairs(values):
    return [(values[i], values[i + 1]) for i in range(0, len(values) - 1, 2)]


def read_gds(path):
    """Return ``(units, structures)``; units are micrometres per DB unit."""
    data = Path(path).read_bytes()
    units = 0.001
    structures = {}
    current = None
    element = None
    unsupported = 0
    i = 0
    total = len(data)
    while i + 4 <= total:
        length = int.from_bytes(data[i:i + 2], "big")
        if length < 4 or i + length > total:
            break
        kind = data[i + 2]
        payload = data[i + 4:i + length]
        i += length
        if kind == 0x03:                      # UNITS
            units = _real8(payload[:8]) or units
        elif kind == 0x06:                    # STRNAME
            name = payload.decode("ascii", "replace").rstrip("\x00")
            current = {"name": name, "elements": [], "refs": []}
            structures[name] = current
            element = None
        elif kind == 0x08:                    # BOUNDARY
            element = {"kind": "boundary", "layer": 0, "datatype": 0,
                       "points": [], "width": 0, "pathtype": 0}
            current["elements"].append(element)
        elif kind == 0x09:                    # PATH
            element = {"kind": "path", "layer": 0, "datatype": 0,
                       "points": [], "width": 0, "pathtype": 0}
            current["elements"].append(element)
        elif kind in (0x0A, 0x0B):            # SREF / AREF
            element = {"kind": "sref" if kind == 0x0A else "aref",
                       "name": "", "points": [], "strans": 0, "mag": 1.0,
                       "angle": 0.0, "colrow": (1, 1)}
            current["refs"].append(element)
        elif kind == 0x0D and element is not None and "layer" in element:
            element["layer"] = int.from_bytes(payload[:2], "big", signed=True)
        elif kind == 0x0E and element is not None and "datatype" in element:
            element["datatype"] = int.from_bytes(payload[:2], "big", signed=True)
        elif kind == 0x0F and element is not None:
            element["width"] = int.from_bytes(payload[:4], "big", signed=True)
        elif kind == 0x10 and element is not None:
            element["points"] = _pairs(_ints(payload))
        elif kind == 0x12 and element is not None:
            element["name"] = payload.decode("ascii", "replace").rstrip("\x00")
        elif kind == 0x13 and element is not None:
            if len(payload) >= 4:
                element["colrow"] = struct.unpack(">hh", payload[:4])
        elif kind == 0x1A and element is not None:
            element["strans"] = int.from_bytes(payload[:2], "big")
        elif kind == 0x1B and element is not None:
            element["mag"] = _real8(payload[:8]) or 1.0
        elif kind == 0x1C and element is not None:
            element["angle"] = _real8(payload[:8])
        elif kind == 0x21 and element is not None:
            element["pathtype"] = int.from_bytes(payload[:2], "big", signed=True)
        elif kind in (0x0C, 0x15, 0x2D):      # TEXT / NODE / BOX
            unsupported += 1
            element = None
    if unsupported:
        warn("GDS %s: %d TEXT/NODE/BOX element(s) are not rendered", path, unsupported)
    return units, structures

_KEY_LAYER = re.compile(r"^(OD|PO|CO|M\d+|VIA\d+|V\d+)$")


def key_layers(tech_id, cfg=None):
    """Stream numbers of OD/PO/CO/M*/VIA* drawing layers from the PDK map.

    Falls back to ``None`` (keep every layer) when the map cannot be read,
    so the viewer still works for a site without a layer map.
    """
    try:
        from .. import technologies
        tech = technologies.technology(cfg or {}, tech_id or "")
    except Exception:
        return None
    path = tech.get("layer_map") or (tech.get("settings") or {}).get("layer_map")
    if not path:
        return None
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    keep = set()
    for line in lines:
        parts = line.split()
        if len(parts) < 4:
            continue
        if not _KEY_LAYER.match(parts[0]):
            continue
        if not parts[1].startswith("drawing"):
            continue
        try:
            keep.add(int(parts[2]))
        except ValueError:
            continue
    return keep or None


def find_gds(job):
    """Locate the GDS used by a completed job."""
    task = Path(job.get("task_dir") or "")
    spec = job.get("spec") or {}
    cell = job.get("cell") or spec.get("cell") or ""
    candidates = []
    if cell:
        candidates.append(task / "in" / ("%s.gds" % cell))
    candidates.extend(sorted((task / "in").glob("*.gds"))
                      if (task / "in").is_dir() else [])
    raw = spec.get("gds")
    if raw:
        candidates.append(Path(raw))
    for path in candidates:
        try:
            if path.is_file():
                return path
        except OSError:
            continue
    return None


def _mat_mul(a, b):
    """Compose two affine matrices ``a * b`` (apply b first, then a)."""
    a0, a1, a2, a3, a4, a5 = a
    b0, b1, b2, b3, b4, b5 = b
    return (
        a0 * b0 + a1 * b2, a0 * b1 + a1 * b3,
        a2 * b0 + a3 * b2, a2 * b1 + a3 * b3,
        a0 * b4 + a1 * b5 + a4, a2 * b4 + a3 * b5 + a5,
    )


def _point(mat, x, y):
    return (mat[0] * x + mat[1] * y + mat[4],
            mat[2] * x + mat[3] * y + mat[5])


def _ref_matrix(ref):
    angle = math.radians(ref.get("angle") or 0.0)
    mag = ref.get("mag") or 1.0
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    # reflect X first, then rotate, then scale
    sx = -1.0 if (ref.get("strans") or 0) & 1 else 1.0
    return (mag * cos_a * sx, -mag * sin_a,
            mag * sin_a * sx, mag * cos_a,
            0.0, 0.0)


def _flatten(structures, top, bbox, units, keep_layers=None):
    """Yield transformed elements intersecting ``bbox`` (micrometres)."""
    x0, y0, x1, y1 = bbox
    out = []
    seen = set()

    def walk(name, mat, depth):
        if depth > MAX_DEPTH or len(out) >= MAX_ELEMENTS:
            return
        key = (name, mat)
        if key in seen:
            return
        seen.add(key)
        struct_def = structures.get(name)
        if not struct_def:
            return
        for el in struct_def["elements"]:
            if keep_layers is not None and el["layer"] not in keep_layers:
                continue
            pts = [_point(mat, x * units, y * units) for x, y in el["points"]]
            if not pts:
                continue
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            if max(xs) < x0 or min(xs) > x1 or max(ys) < y0 or min(ys) > y1:
                continue
            out.append((el, pts))
        for ref in struct_def["refs"]:
            child = ref.get("name")
            if not child or child not in structures:
                continue
            base = _ref_matrix(ref)
            pts = ref.get("points") or []
            if ref["kind"] == "sref":
                if pts:
                    local = (base[0], base[1], base[2], base[3],
                             pts[0][0] * units, pts[0][1] * units)
                    walk(child, _mat_mul(mat, local), depth + 1)
                continue
            cols, rows = ref.get("colrow") or (1, 1)
            if len(pts) < 3 or cols <= 0 or rows <= 0:
                continue
            ox, oy = pts[0]
            cx = (pts[1][0] - ox) / float(cols)
            cy = (pts[1][1] - oy) / float(rows)
            rx = (pts[2][0] - ox) / float(cols)
            ry = (pts[2][1] - oy) / float(rows)
            for i in range(cols):
                for j in range(rows):
                    tx = (ox + i * cx + j * rx) * units
                    ty = (oy + i * cy + j * ry) * units
                    local = (base[0], base[1], base[2], base[3], tx, ty)
                    walk(child, _mat_mul(mat, local), depth + 1)

    walk(top, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0), 0)
    if len(out) >= MAX_ELEMENTS:
        warn("layout crop truncated at %d elements", MAX_ELEMENTS)
    return out


def _fmt(value):
    return ("%.2f" % value).rstrip("0").rstrip(".")


def render_svg(job, bbox, width=820, height=360, pad=30, cfg=None):
    """Return an SVG document of the layout crop for ``bbox``."""
    path = find_gds(job)
    if not path:
        return None
    units, structures = _read_cached(path)
    if not structures:
        return None
    spec = job.get("spec") or {}
    cell = job.get("cell") or spec.get("cell") or ""
    top = cell if cell in structures else None
    if top is None:
        children = {ref.get("name") for item in structures.values()
                    for ref in item["refs"]}
        roots = [name for name in structures if name not in children]
        top = roots[-1] if roots else next(reversed(structures))
    x0, y0, x1, y1 = [float(v) for v in bbox]
    if not (x1 > x0 and y1 > y0):
        return None
    sx = (width - 2 * pad) / (x1 - x0)
    sy = (height - 2 * pad) / (y1 - y0)
    px = lambda x: pad + (x - x0) * sx
    py = lambda y: height - pad - (y - y0) * sy

    keep = key_layers(spec.get("technology") or "", cfg)
    try:
        stat = path.stat()
        stamp = (stat.st_mtime_ns, stat.st_size)
    except OSError:
        stamp = (0, 0)
    cache_key = (str(path), stamp,
                 tuple(round(v, 3) for v in (x0, y0, x1, y1)),
                 width, height,
                 None if keep is None else tuple(sorted(keep)))
    cached = _SVG_CACHE.get(cache_key)
    if cached:
        return cached
    elements = _flatten(structures, top, (x0, y0, x1, y1), units,
                        keep_layers=keep)
    layers = sorted({el["layer"] for el, _ in elements})
    color_of = {layer: PALETTE[layer % len(PALETTE)] for layer in layers}
    by_layer = {}
    for el, pts in elements:
        item = by_layer.setdefault(el["layer"], {"polys": [], "paths": []})
        if el["kind"] == "boundary":
            item["polys"].append(pts)
        else:
            item["paths"].append((el, pts))

    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
             'viewBox="0 0 %d %d">' % (width, height, width, height)]
    for layer in layers:
        color = color_of[layer]
        polys = by_layer[layer]["polys"]
        paths = by_layer[layer]["paths"]
        if polys:
            d = []
            for pts in polys:
                d.append("M" + " L".join("%s,%s" % (_fmt(px(x)), _fmt(py(y)))
                                         for x, y in pts) + "Z")
            parts.append('<path d="%s" fill="%s" stroke="%s" '
                         'stroke-width="0.35" fill-opacity="0.15" '
                         'stroke-opacity="0.30"/>' % ("".join(d), color, color))
        if paths:
            d = []
            widths = []
            for el, pts in paths:
                d.append("M" + " L".join("%s,%s" % (_fmt(px(x)), _fmt(py(y)))
                                         for x, y in pts))
                widths.append(max(0.1, (el.get("width") or 0) * units
                                  * 0.5 * (sx + sy)))
            parts.append('<path d="%s" fill="none" stroke="%s" '
                         'stroke-width="%s" stroke-opacity="0.30" '
                         'stroke-linecap="round"/>'
                         % ("".join(d), color,
                            _fmt(sum(widths) / max(1, len(widths)))))
    parts.append("</svg>")
    svg = "".join(parts)
    _SVG_CACHE[cache_key] = svg
    while len(_SVG_CACHE) > _SVG_CACHE_MAX:
        _SVG_CACHE.pop(next(iter(_SVG_CACHE)))
    return svg


_GDS_CACHE = {}
_GDS_CACHE_MAX = 2
_SVG_CACHE = {}
_SVG_CACHE_MAX = 16


def _read_cached(path):
    path = Path(path)
    try:
        stat = path.stat()
    except OSError:
        return 0.001, {}
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    if key in _GDS_CACHE:
        return _GDS_CACHE[key]
    result = read_gds(path)
    _GDS_CACHE[key] = result
    while len(_GDS_CACHE) > _GDS_CACHE_MAX:
        _GDS_CACHE.pop(next(iter(_GDS_CACHE)))
    return result
