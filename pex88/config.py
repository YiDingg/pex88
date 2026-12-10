"""Configuration loading for single-user and shared installs."""

import getpass
import json
import os
import re
import secrets
from pathlib import Path

from . import __version__
from . import profile
from .log import warn

# Site-wide defaults. Per-user values live in ~/.pex88/config.json; this file
# is never copied into the shared install with a user's paths baked in.
DEFAULTS = {
    "out_root": "",
    # Select a host profile by id; empty means match by hostname.
    "host": "",
    "vars": {},
    "default_threads": 8,
    "default_temp": 27,
    "default_corner": "nominal",
    "max_parallel": 4,
    # Upper bound for RC plan worker processes (0 or auto uses this cap).
    "plan_processes": 8,
    "web_host": "127.0.0.1",
    "web_port": 8765,
    "cdslib": "",
    "stage_timeout_sec": 3600,
    "token_file": "",
    "lvs_last": {},
    "last_technology": "",
    "form_last": {},
    "kb_dir": "",
    "kb_report": True,
    "kb_inbox": "",
    "power_aliases": [],
    "power_excludes": [],
    # Per-technology overrides: {"t28": {"settings": {"deck": "..."}}}
    "technologies": {},
}

TOOL_ROOT = Path(__file__).resolve().parent.parent


def user_name():
    return getpass.getuser()


def user_home():
    """Per-user state directory, ~/.pex88 by default (override: PEX88_HOME)."""
    override = os.environ.get("PEX88_HOME")
    return Path(override).expanduser() if override else Path.home() / ".pex88"


def default_out_root(user=None):
    """Default job root; the site file supplies the lab path."""
    pattern = profile.site_paths()["work_root"]
    return os.path.expanduser(pattern % (user or user_name()))


def menu_root():
    """Install path the Virtuoso menu and launcher should reference."""
    current = TOOL_ROOT.parent / "current"
    return str(current if current.exists() else TOOL_ROOT)


def installed_version():
    try:
        text = (TOOL_ROOT / "VERSION").read_text(encoding="utf-8").strip()
        return text or __version__
    except Exception:
        return __version__


def load_config(path=None):
    """Merge defaults, the per-user config, and the legacy tool-root config."""
    cfg = dict(DEFAULTS)
    candidates = []
    if path:
        candidates.append(Path(path).expanduser())
    elif os.environ.get("PEX88_CONFIG"):
        candidates.append(Path(os.environ["PEX88_CONFIG"]).expanduser())
    candidates.append(user_home() / "config.json")
    candidates.append(TOOL_ROOT / "config.json")

    cfg["_config_source"] = ""
    source_path = None
    source_data = None
    for candidate in candidates:
        data = None
        try:
            if candidate.is_file():
                with open(candidate, "r", encoding="utf-8") as f:
                    data = json.load(f)
        except Exception:
            data = None
        if isinstance(data, dict):
            cfg.update(data)
            cfg["_config_source"] = str(candidate)
            source_path = candidate
            source_data = dict(data)
            break

    # v0.8.3: the one-time migration into technologies.gf45.settings is gone.
    # A config that still carries the flat keys is reported and then ignored,
    # so the profile stays the only source of GF45 paths.
    legacy = profile.legacy_flat_keys(source_data)
    if legacy:
        warn("config %s still uses the historical GF45 flat keys (%s); they "
             "are ignored -- move them into technologies.gf45.settings",
             source_path, ", ".join(legacy))
        for key in legacy:
            cfg.pop(key, None)

    if not cfg.get("out_root"):
        cfg["out_root"] = default_out_root()
    if not cfg.get("kb_dir"):
        cfg["kb_dir"] = (profile.site_paths()["kb_dir"]
                         or str(user_home() / "kb"))
    if os.environ.get("PEX88_OUT_ROOT"):
        cfg["out_root"] = os.environ["PEX88_OUT_ROOT"]
    if not cfg.get("token_file"):
        cfg["token_file"] = str(user_home() / "token")
    # GF45 used to live under flat top-level keys; expose the resolved profile
    # values there until the remaining call sites move to ``settings``.
    profile.apply_gf45_projection(cfg)
    return cfg


def token_path(cfg=None):
    if cfg and cfg.get("token_file"):
        return Path(cfg["token_file"]).expanduser()
    return user_home() / "token"


def read_token(cfg=None):
    env = os.environ.get("PEX88_TOKEN")
    if env:
        return env.strip()
    try:
        return token_path(cfg).read_text(encoding="utf-8").strip()
    except Exception:
        return ""


def ensure_token(cfg=None):
    token = read_token(cfg)
    if token:
        return token
    path = token_path(cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        from . import backup as snapshot_store
        snapshot_store.snapshot(path, "token")
    except Exception:
        pass
    token = secrets.token_hex(16)
    path.write_text(token + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return token


def corner_file(cfg, corner):
    """Return the nxtgrd path for an extraction corner."""
    return str(
        Path(cfg["techfiles"])
        / ("45spclo_9LM_5Mx_1Bx_2Ux_LB_%s.nxtgrd" % corner)
    )


def mapping_file(cfg):
    return str(
        Path(cfg["techfiles"])
        / "45spclo_9LM_5Mx_1Bx_2Ux_LB_StarRC_CalLVS.map"
    )


# Short English hints shown after each corner name in the web dropdown.
CORNER_LABELS = {
    "nominal": "nominal RC: the PDK default corner",
    "typical": "typical RC: nominal extraction corner",
    "FuncCmax": "functional, max C: slowest wire delay, setup",
    "FuncCmin": "functional, min C: fastest wire, hold",
    "FuncRCmax": "functional, max R and max C: worst delay",
    "FuncRCmin": "functional, min R and min C: best delay",
    "SigCmax": "signal integrity, max coupling C: crosstalk",
    "SigCmin": "signal integrity, min coupling C: best-case noise",
    "cbest": "C best: minimum coupling capacitance",
    "cworst": "C worst: maximum coupling capacitance",
    "rcbest": "R best and C best: fastest RC",
    "rcworst": "R worst and C worst: slowest RC",
}

CORNER_CHOICES = [
    "nominal",
    "FuncCmax",
    "FuncCmin",
    "FuncRCmax",
    "FuncRCmin",
    "SigCmax",
    "SigCmin",
]


# --- LVS options -----------------------------------------------------------
# Virtual connect mode per job; the last choice is remembered per technology
# in the user's config.json so the form opens the way it was left.

LVS_VC_MODES = ("off", "power_ground", "all_nets")
LVS_VC_LABELS = {
    "off": "OFF",
    "power_ground": "POWER_GROUND_NETS",
    "all_nets": "ALL_NETS",
}


def clean_lvs_filter(value):
    """Keep only well-formed '<device> OPEN' LVS FILTER entries."""
    if isinstance(value, str):
        value = [part.strip() for part in re.split(r"[,;]+", value)]
    if not isinstance(value, (list, tuple)):
        return []
    out = []
    for entry in value:
        if not isinstance(entry, str):
            continue
        entry = entry.strip()
        if re.fullmatch(r"[A-Za-z0-9_.]+ OPEN", entry) and entry not in out:
            out.append(entry)
    return out


def lvs_settings(cfg, tech_id):
    """Last-used LVS settings for one technology (mode defaults to power nets)."""
    stored = ((cfg.get("lvs_last") or {}).get(tech_id) or {})
    mode = stored.get("virtual_connect")
    if mode not in LVS_VC_MODES:
        mode = "power_ground"
    return {"virtual_connect": mode, "lvs_filter": clean_lvs_filter(stored.get("lvs_filter"))}


def _update_user_config(mutate):
    """Read the per-user config.json, let mutate() edit it, write it back."""
    path = user_home() / "config.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except Exception:
        data = {}
    if not isinstance(data, dict):
        data = {}
    mutate(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(str(tmp), str(path))
    return True


def save_lvs_settings(tech_id, settings):
    """Persist the last-used LVS settings for one technology."""
    mode = (settings or {}).get("virtual_connect")
    if mode not in LVS_VC_MODES:
        return False

    filters = clean_lvs_filter((settings or {}).get("lvs_filter"))

    def mutate(data):
        last = data.get("lvs_last")
        if not isinstance(last, dict):
            last = {}
        last[tech_id] = {"virtual_connect": mode, "lvs_filter": filters}
        data["lvs_last"] = last

    return _update_user_config(mutate)


FORM_KEYS = ("format", "level", "threads", "temp")


def form_settings(cfg, tech_id):
    """Stored Format / Level / Threads / cell / library / cds.lib for one technology."""
    from .temperature import ParameterError, resolve_temperature, resolve_threads
    stored = ((cfg.get("form_last") or {}).get(tech_id) or {})
    out = {}
    for key in ("format", "level", "cell", "lib", "cdslib"):
        value = stored.get(key)
        if isinstance(value, str) and value:
            out[key] = value
    try:
        out["threads"] = resolve_threads(stored.get("threads"), 0)
    except ParameterError:
        pass
    try:
        out["temp"] = resolve_temperature(stored.get("temp"), 999)
    except ParameterError:
        pass
    if isinstance(stored.get("auto_plan"), bool):
        out["auto_plan"] = stored["auto_plan"]
    return out


def save_form_prefs(tech_id, settings=None, remember_technology=False):
    """Persist Format / Level / Threads / cell / library / cds.lib per technology."""
    from .temperature import ParameterError, resolve_temperature, resolve_threads
    def mutate(data):
        if remember_technology:
            data["last_technology"] = tech_id
        if settings is None:
            return
        last = data.get("form_last")
        if not isinstance(last, dict):
            last = {}
        entry = last.get(tech_id)
        if not isinstance(entry, dict):
            entry = {}
        for key in ("format", "level", "cell", "lib", "cdslib"):
            value = settings.get(key)
            if isinstance(value, str) and value:
                entry[key] = value[:4096]
        try:
            threads = resolve_threads(settings.get("threads"), 0)
        except ParameterError:
            threads = None
        if threads:
            entry["threads"] = threads
        try:
            temp = resolve_temperature(settings.get("temp"), 999)
        except ParameterError:
            temp = None
        if temp is not None:
            entry["temp"] = temp
        if "auto_plan" in settings:
            if isinstance(settings["auto_plan"], bool):
                entry["auto_plan"] = settings["auto_plan"]
        last[tech_id] = entry
        data["form_last"] = last

    return _update_user_config(mutate)
