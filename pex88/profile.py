"""Technology and host profiles: load, merge, interpolate and validate.

The catalogue lives in ``config/technologies/*.yaml`` (package defaults) and
``site/technologies/*.yaml`` (site overrides).  Hosts live in
``config/hosts`` and ``site/hosts``.  Everything downstream reads the resolved
dictionary returned by :func:`resolve`; no other module parses YAML.
"""

from __future__ import annotations

import copy
import getpass
import hashlib
import json
import os
import re
import socket
from pathlib import Path

from .log import warn
from .util import ToolError

TOOL_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = Path(os.environ.get("PEX88_CONFIG_DIR") or (TOOL_ROOT / "config"))
SITE_DIR = Path(os.environ.get("PEX88_SITE") or (TOOL_ROOT.parent / "site"))

DEFAULT_CAPABILITIES = {
    "netlist_ext": None,
    "has_level": True,
    "clean_svdb": True,
    "starrc_outputs": False,
}

SUPPORTED_BACKENDS = ("starrc", "calibre_xrc", "calibre_xact")

_VAR_RE = re.compile(r"\$\{([^}]+)\}")

_TECH_CACHE = {}
_HOST_CACHE = {}



def _read_doc(path):
    """Read one YAML/JSON document; YAML needs PyYAML, JSON always works."""
    path = Path(path)
    try:
        if path.suffix in (".yaml", ".yml"):
            try:
                import yaml
            except ImportError:
                raise ToolError(
                    "PyYAML is required to read %s; install it or use .json"
                    % path)
            with path.open("r", encoding="utf-8") as handle:
                data = yaml.safe_load(handle)
        else:
            data = json.loads(path.read_text(encoding="utf-8"))
    except ToolError:
        raise
    except (OSError, ValueError) as exc:
        raise ToolError("cannot read profile %s: %s" % (path, exc))
    if not isinstance(data, dict):
        raise ToolError("profile %s must contain a mapping" % path)
    return data


def _cached(cache, path):
    path = Path(path)
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        return None
    hit = cache.get(str(path))
    if hit and hit[0] == stamp:
        return hit[1]
    data = _read_doc(path)
    cache[str(path)] = (stamp, data)
    return data


def deep_merge(base, overlay):
    """Recursive merge: maps merge, lists replace, ``None`` deletes."""
    result = copy.deepcopy(base)
    for key, value in (overlay or {}).items():
        if value is None:
            result.pop(key, None)
        elif isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _lookup(name, scope):
    if name.startswith("env:"):
        key = name[4:]
        if key not in os.environ:
            raise ToolError("environment variable %s is not set" % key)
        return os.environ[key]
    current = scope
    for part in name.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            raise ToolError("unknown config variable: ${%s}" % name)
    if current is None:
        raise ToolError("config variable ${%s} is empty" % name)
    return current


def interpolate(value, scope):
    """Replace ``${...}`` in every string; unknown names are hard errors."""
    if isinstance(value, dict):
        return {key: interpolate(item, scope) for key, item in value.items()}
    if isinstance(value, list):
        return [interpolate(item, scope) for item in value]
    if not isinstance(value, str):
        return value
    def repl(match):
        found = _lookup(match.group(1), scope)
        return found if isinstance(found, str) else str(found)
    return _VAR_RE.sub(repl, value)


def _profile_files(folder):
    files = []
    for base in (CONFIG_DIR / folder, SITE_DIR / folder):
        if not base.is_dir():
            continue
        for path in sorted(base.iterdir()):
            if path.suffix in (".yaml", ".yml", ".json") \
                    and not path.name.startswith("_"):
                files.append(path)
    return files


def _raw_technologies():
    """Package technology profiles keyed by id, site files merged on top."""
    items = {}
    sources = {}
    for path in _profile_files("technologies"):
        data = _cached(_TECH_CACHE, path)
        if not isinstance(data, dict) or not data.get("id"):
            warn("technology profile without id ignored: %s", path)
            continue
        tech_id = str(data["id"])
        items[tech_id] = deep_merge(items.get(tech_id, {}), data)
        sources.setdefault(tech_id, []).append(str(path))
    return items, sources


def _raw_hosts():
    items = {}
    sources = {}
    for path in _profile_files("hosts"):
        data = _cached(_HOST_CACHE, path)
        if not isinstance(data, dict) or not data.get("id"):
            warn("host profile without id ignored: %s", path)
            continue
        host_id = str(data["id"])
        items[host_id] = deep_merge(items.get(host_id, {}), data)
        sources.setdefault(host_id, []).append(str(path))
    return items, sources


def _with_defaults(tech):
    tech = copy.deepcopy(tech)
    caps = dict(DEFAULT_CAPABILITIES)
    caps.update(tech.get("capabilities") or {})
    tech["capabilities"] = caps
    tech.setdefault("enabled", True)
    tech.setdefault("show_power_nets", True)
    tech.setdefault("show_temperature", True)
    return tech


def builtin_technologies():
    """Package profiles, sorted by ``order``; used for catalogues and tests."""
    items, _ = _raw_technologies()
    result = [_with_defaults(item) for item in items.values()]
    result.sort(key=lambda item: (item.get("order", 999), item.get("id", "")))
    return result


def builtin_technology(tech_id):
    for item in builtin_technologies():
        if item.get("id") == tech_id:
            return item
    return None


def default_technology_id():
    items = builtin_technologies()
    return items[0]["id"] if items else ""


def technology_ids():
    return [item["id"] for item in builtin_technologies()]


def host_profiles():
    items, _ = _raw_hosts()
    result = list(items.values())
    result.sort(key=lambda item: (item.get("order", 999), item.get("id", "")))
    return result


def select_host(cfg, name=None):
    """Pick a host profile: explicit name, hostname match, then root probe."""
    hosts, sources = _raw_hosts()
    wanted = name or os.environ.get("PEX88_HOST") or (cfg or {}).get("host")
    if wanted:
        host = hosts.get(str(wanted))
        if not host:
            raise ToolError("host profile not found: %s" % wanted)
        return copy.deepcopy(host), sources.get(str(wanted), [])
    hostname = socket.gethostname()
    matches = []
    for host_id, host in hosts.items():
        names = ((host.get("match") or {}).get("hostnames") or [])
        if hostname in names or host_id == hostname:
            matches.append(host)
    if not matches:
        matches = [host for host in hosts.values()
                   if host.get("id") == "generic"] or list(hosts.values())
    if len(matches) > 1:
        def score(host):
            roots = (host.get("pdk_roots") or {}).values()
            return sum(1 for root in roots if Path(str(root)).is_dir())
        matches.sort(key=score, reverse=True)
    host = copy.deepcopy(matches[0]) if matches else {"id": "generic"}
    return host, sources.get(str(host.get("id")), [])


def _base_scope(cfg, host):
    return {
        "user": getpass.getuser(),
        "home": str(Path.home()),
        "pdk": dict(host.get("pdk_roots") or {}),
        "tools": dict(host.get("tools") or {}),
        "host": {"id": host.get("id", ""), "out_root": host.get("out_root", "")},
        "tech": {},
        "config": cfg or {},
    }


def _validate_tech(tech):
    errors = []
    if not tech.get("id"):
        errors.append("technology has no id")
    if tech.get("backend") not in SUPPORTED_BACKENDS:
        errors.append("backend must be one of %s, got %r"
                      % (", ".join(SUPPORTED_BACKENDS), tech.get("backend")))
    corners = tech.get("corners") or []
    if not corners:
        errors.append("corners must not be empty")
    elif tech.get("default_corner") not in corners:
        errors.append("default_corner %r is not in corners"
                      % tech.get("default_corner"))
    formats = tech.get("formats") or []
    if not formats:
        errors.append("formats must not be empty")
    else:
        ids = [item.get("id") for item in formats]
        if tech.get("default_format") not in ids:
            errors.append("default_format %r is not in formats"
                          % tech.get("default_format"))
        if len(ids) != len(set(ids)):
            errors.append("format ids must be unique")
    levels = tech.get("levels") or []
    if levels and tech.get("default_level") not in [i.get("id") for i in levels]:
        errors.append("default_level %r is not in levels"
                      % tech.get("default_level"))
    if not isinstance(tech.get("stages") or [], list):
        errors.append("stages must be a list")
    if not isinstance(tech.get("settings") or {}, dict):
        errors.append("settings must be a mapping")
    flavor = tech.get("backend_flavor")
    if flavor is not None and flavor not in ("tsmc", "gf22", "starrc"):
        errors.append("backend_flavor must be tsmc, gf22 or starrc, got %r"
                      % flavor)
    family = tech.get("deck_family")
    if family is not None and not isinstance(family, str):
        errors.append("deck_family must be a string")
    decks = tech.get("decks")
    if decks is not None and not isinstance(decks, dict):
        errors.append("decks must be a mapping of name -> template path")
    return errors


def _digest(tech, host):
    payload = {
        "tech": {key: value for key, value in tech.items()
                 if not key.startswith("_")},
        "host": {key: value for key, value in host.items()
                 if key not in ("match",)},
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                     ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def deck_path(tech, name):
    """Absolute path of one deck template declared by a technology profile."""
    rel = ((tech or {}).get("decks") or {}).get(str(name))
    if not rel:
        return None
    path = Path(str(rel)).expanduser()
    if path.is_absolute():
        return path if path.is_file() else None
    for source in (tech or {}).get("_sources") or []:
        candidate = Path(source).parent / path
        if candidate.is_file():
            return candidate
    candidate = CONFIG_DIR / "technologies" / path
    return candidate if candidate.is_file() else None


def resolve(cfg, tech_id, host_name=None, strict=False):
    """Return one fully merged technology profile, or ``None`` if unknown."""
    cfg = cfg or {}
    tech_id = str(tech_id or "")
    items, sources = _raw_technologies()
    base = items.get(tech_id)
    if base is None:
        return None
    host, host_sources = select_host(cfg, host_name)
    overlay = ((host.get("technologies") or {}).get(tech_id) or {})
    merged = deep_merge(base, overlay)
    merged = deep_merge(merged, ((cfg.get("technologies") or {}).get(tech_id)
                                 or {}))
    scope = _base_scope(cfg, host)
    scope["tech"] = {"id": tech_id}
    settings = interpolate(merged.get("settings") or {}, scope)
    merged["settings"] = settings
    scope["settings"] = settings
    merged = interpolate(merged, scope)
    merged["capabilities"] = deep_merge(
        DEFAULT_CAPABILITIES, merged.get("capabilities") or {})
    merged.setdefault("enabled", True)

    base_out = cfg.get("out_root") or host.get("out_root") or ""
    if base_out:
        base_out = interpolate(str(base_out), scope)
        subdir = merged.get("out_subdir") or ""
        merged["out_root"] = str(Path(base_out) / subdir) if subdir else base_out
    merged["_host"] = {
        "id": host.get("id", ""),
        "out_root": host.get("out_root", ""),
        "tools": dict(host.get("tools") or {}),
        "env": dict(host.get("env") or {}),
        "inherit_env": list(host.get("inherit_env") or []),
        "shell_hook": host.get("shell_hook"),
        "enabled_technologies": list(host.get("enabled_technologies") or []),
    }
    merged["_sources"] = list(sources.get(tech_id, [])) + list(host_sources)
    merged["_host_sources"] = list(host_sources)
    errors = _validate_tech(merged)
    if errors:
        if strict:
            raise ToolError("%s profile is invalid: %s"
                            % (tech_id, "; ".join(errors)))
        for message in errors:
            warn("profile %s: %s", tech_id, message)
    merged["_digest"] = _digest(merged, host)
    merged["_errors"] = errors
    return merged


def check_resolved(cfg, tech_id, host_name=None):
    """Return (resolved, errors) without raising for an unknown technology."""
    tech = resolve(cfg, tech_id, host_name, strict=False)
    if tech is None:
        return None, ["unknown technology: %s" % tech_id]
    return tech, list(tech.get("_errors") or [])


# Historical GF45 flat keys: still read by older call sites, but the
# profile is the only source. The one-time migration was removed in v0.8.3.
LEGACY_GF45_KEYS = {
    "pdk_home": "pdk_root",
    "models_dir": "models_dir",
    "lvs_deck": "lvs_deck",
    "techdir_lvs": "techdir_lvs",
    "subcircuit_cdl": "subcircuit_cdl",
    "layer_map": "layer_map",
    "starrc_template": "starrc_template",
    "techfiles": "techfiles",
}


def legacy_flat_keys(data):
    """Return the historical GF45 flat keys still present in one config."""
    if not isinstance(data, dict):
        return []
    return [key for key in LEGACY_GF45_KEYS if key in data]


def apply_gf45_projection(cfg):
    """Expose GF45 settings under the historical flat keys."""
    try:
        tech = resolve(cfg, "gf45")
    except ToolError as exc:
        warn("GF45 projection skipped: %s", exc)
        return
    if not tech:
        return
    settings = tech.get("settings") or {}
    for old, new in LEGACY_GF45_KEYS.items():
        value = settings.get(new)
        if value not in (None, ""):
            cfg[old] = value

_HOOK_CACHE = {}


def _hook_env(hook, base_env):
    """Run the optional shell hook and return only the variables it adds."""
    path = Path(str(hook)).expanduser()
    if not path.is_file():
        warn("shell hook not found: %s", path)
        return {}
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        return {}
    key = (str(path), stamp)
    cached = _HOOK_CACHE.get(key)
    if cached is not None:
        return dict(cached)
    import subprocess
    baseline = dict(os.environ)
    baseline.update({key: str(value) for key, value in (base_env or {}).items()})
    script = 'source "$1" >/dev/null 2>&1; env -0'
    try:
        proc = subprocess.run(["bash", "-c", script, "_", str(path)],
                              env=baseline, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        warn("shell hook failed (%s): %s", path, exc)
        return {}
    added = {}
    for item in proc.stdout.split(b"\x00"):
        if not item or b"=" not in item:
            continue
        name, value = item.split(b"=", 1)
        name = name.decode("utf-8", "replace")
        value = value.decode("utf-8", "replace")
        if baseline.get(name) != value:
            added[name] = value
    _HOOK_CACHE[key] = dict(added)
    return added


def environment(cfg, host=None):
    """Environment for tool subprocesses: inherited names + host env + hook."""
    host = host or select_host(cfg)[0]
    scope = _base_scope(cfg, host)
    env = {}
    for name in host.get("inherit_env") or []:
        if name in os.environ:
            env[name] = os.environ[name]
    for name, value in (host.get("env") or {}).items():
        env[str(name)] = interpolate(str(value), scope)
    hook = host.get("shell_hook")
    if hook:
        env.update(_hook_env(hook, env))
    return env


def tool_command(cfg, name, host=None):
    """Resolve one tool from the host profile, falling back to PATH."""
    host = host or select_host(cfg)[0]
    entry = (host.get("tools") or {}).get(name) or {}
    command = entry.get("command") or name
    candidate = Path(str(command)).expanduser()
    if candidate.is_absolute():
        return str(candidate)
    import shutil
    found = shutil.which(str(command))
    return found or str(command)


def tool_version(command, args=None, timeout=20):
    """Return the first version-looking string printed by a tool."""
    import subprocess
    args = list(args or ["--version"])
    try:
        proc = subprocess.run([command] + args, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return None, str(exc)
    text = proc.stdout.decode("utf-8", "replace")
    match = re.search(r"(\d+\.\d+(?:\.\d+)*)", text)
    return (match.group(1) if match else None), text.strip()


ACCESS_FILE = "access.yaml"


def _config_dir():
    return Path(os.environ.get("PEX88_CONFIG_DIR") or CONFIG_DIR)


def _site_dir():
    return Path(os.environ.get("PEX88_SITE") or SITE_DIR)


_SITE_PATHS_CACHE = {}


def site_paths():
    """Site-wide filesystem roots from ``site/site.yaml``.

    Keys: ``work_root`` (a format string, %s = account), ``kb_dir`` and
    ``backup_root``.  Missing keys fall back to account-relative values, so
    neither the package nor the public tree carries an absolute lab path;
    the site file is the only place that does.
    """
    data = {"work_root": "~/PEX88/%s", "kb_dir": "", "backup_root": ""}
    try:
        loaded = _cached(_SITE_PATHS_CACHE, SITE_DIR / "site.yaml")
    except Exception:
        loaded = None
    if isinstance(loaded, dict):
        for key in data:
            if loaded.get(key):
                data[key] = str(loaded[key])
    return data


def _validate_access_policy(policy):
    """Reject malformed policy data instead of silently broadening access."""
    if not isinstance(policy, dict):
        raise ToolError("access policy must be a mapping")
    if policy.get("default_policy") != "deny":
        raise ToolError("access policy default_policy must be deny")
    admins = policy.get("admins", [])
    accounts = policy.get("accounts", {})
    if isinstance(admins, (str, bytes)) or not isinstance(admins, list) or \
            any(not isinstance(name, str) or not name for name in admins):
        raise ToolError("access policy admins must be a list of account names")
    if not isinstance(accounts, dict):
        raise ToolError("access policy accounts must be a mapping")
    for account, techs in accounts.items():
        if (not isinstance(account, str) or not account or
                not isinstance(techs, list) or
                any(not isinstance(item, str) for item in techs)):
            raise ToolError("access policy accounts must map names to technology lists")
    return policy


def load_access():
    """Load technology policy; missing or invalid policy always fails closed."""
    override = os.environ.get("PEX88_ACCESS_FILE")
    config_dir, site_dir = _config_dir(), _site_dir()
    candidates = ([Path(override).expanduser()] if override else
                  [config_dir / ACCESS_FILE, site_dir / ACCESS_FILE])
    policy = {"default_policy": "deny", "admins": [], "accounts": {}}
    found = False
    for path in candidates:
        try:
            path.stat()
        except FileNotFoundError:
            if override or path == candidates[0]:
                raise ToolError("access policy unavailable: %s" % path)
            continue
        except OSError as exc:
            raise ToolError("access policy unavailable: %s" % path) from exc
        found = True
        try:
            loaded = _validate_access_policy(_read_doc(path))
        except Exception as exc:
            raise ToolError("access policy invalid: %s: %s" % (path, exc)) from exc
        # The package's built-in policy is the baseline; site overrides may
        # alter grants but are never permitted to weaken the default denial.
        requested_default = loaded.get("default_policy", "deny")
        if requested_default != "deny":
            raise ToolError("access policy default_policy must be deny")
        policy = deep_merge(policy, loaded)
        policy["default_policy"] = "deny"
    if not found:
        raise ToolError("no access policy found; refusing technology access")
    return _validate_access_policy(policy)


def allowed_technologies(cfg, account=None, host=None):
    """Technology ids visible to one account on the selected host."""
    account = account or getpass.getuser()
    policy = load_access()
    all_ids = technology_ids()
    if account in (policy.get("admins") or []):
        allowed = list(all_ids)
    elif account in (policy.get("accounts") or {}):
        allowed = list(policy["accounts"].get(account) or [])
    elif (policy.get("default_policy") or "deny") == "allow":
        allowed = list(all_ids)
    else:
        allowed = []
    host = host or select_host(cfg)[0]
    enabled = host.get("enabled_technologies") or []
    if enabled:
        allowed = [item for item in allowed if item in enabled]
    return [item for item in allowed if item in all_ids]


def is_allowed(cfg, tech_id, account=None, host=None):
    return tech_id in allowed_technologies(cfg, account, host)


def require_allowed(cfg, tech_id, account=None, host=None):
    account = account or getpass.getuser()
    if not is_allowed(cfg, tech_id, account, host):
        raise ToolError("technology %r is not enabled for account %s"
                        % (tech_id, account))
