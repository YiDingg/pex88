"""Pre-write snapshots for the PEX88 state that cannot be regenerated.

Covered on purpose (a few hundred KB in total):

* ``~/.pex88/config.json``, ``token``, ``stats/stage_times.json``
* the shared knowledge base (``kb_dir``)
* the site policy directory (``<tool root>/site``)

Deliberately not covered: job metadata, task directories, OA views, caches.
Those are either regenerable or too large to copy on every write.

Every snapshot is a plain file copy taken *before* the write, so the tool
never has to guess what the old value was.  Failures are swallowed by the
callers: a broken backup must not block a configuration save.
"""

import json
import os
import re
import stat
import tempfile
import shutil
import time
from pathlib import Path

KEEP_DAYS = 360
MAX_PER_KEY = 500

# A daily baseline should land at least every 24 h; 48 h leaves room for one
# missed night before the status command calls it stale.
STALE_HOURS = 48
HEARTBEAT = "heartbeat.json"
ERROR_LOG = "errors.log"
ERROR_LINES = 200

# Files inside ~/.pex88 that carry user state worth keeping.
HOME_FILES = ("config.json", "token")
HOME_SUBDIR_FILES = ("stats/stage_times.json",)

def _site_paths():
    from . import profile
    return profile.site_paths()


def default_root():
    """Snapshot root: env, then site/site.yaml, then ~/pex88_backup."""
    return (os.environ.get("PEX88_BACKUP_ROOT") or _site_paths()["backup_root"]
            or str(Path.home() / "pex88_backup"))


def default_kb():
    return _site_paths()["kb_dir"] or str(Path.home() / ".pex88" / "kb")


def default_site():
    from . import profile
    return str(profile.SITE_DIR)


def _user():
    from getpass import getuser
    try:
        return getuser()
    except Exception:
        return "unknown"


def store(site=False):
    """Per-user snapshot root; ``site`` selects the shared policy subtree."""
    base = default_root()
    candidate = Path(base).expanduser() / _user()
    try:
        return _private_store(candidate)
    except (OSError, ValueError):
        return _private_store(Path.home() / ".pex88" / "backup")


def _private_store(path):
    _bounded(path, missing=True)
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    _bounded(path)
    if hasattr(os, "getuid"):
        st = path.stat()
        if st.st_uid != os.getuid():
            raise PermissionError("snapshot store belongs to another user")
        if stat.S_IMODE(st.st_mode) != 0o700:
            path.chmod(0o700)
    if not os.access(path, os.W_OK | os.X_OK):
        raise PermissionError("snapshot store is not writable")
    return path


def _home():
    override = os.environ.get("PEX88_HOME")
    return Path(override).expanduser() if override else Path.home() / ".pex88"


def _registered(key):
    if key in HOME_FILES + HOME_SUBDIR_FILES:
        return True
    return bool(re.fullmatch(
        r"(?:kb/causes\.json|kb/(?:inbox|pending|archive)/[A-Za-z0-9_][A-Za-z0-9_.-]*\.json|"
        r"site/(?:access\.yaml|site\.yaml|(?:hosts|technologies)/[A-Za-z0-9_][A-Za-z0-9_.-]*\.(?:yaml|yml|json)))",
        key,
    ))


def key_for(path, kb_dir=None, site_dir=None):
    """Return the registered key of a state file."""
    path = Path(path).expanduser()
    for root, prefix in ((_home(), ""),
                         (Path(kb_dir or default_kb()).expanduser(), "kb/"),
                         (Path(site_dir or default_site()).expanduser(), "site/")):
        try:
            key = prefix + path.relative_to(root).as_posix()
        except ValueError:
            continue
        if _registered(key):
            return key
    return None


def _bounded(path, *, file=False, missing=False):
    """Require real directories and ordinary, unaliased files."""
    for component in (*reversed(path.parents), path):
        try:
            st = component.lstat()
        except FileNotFoundError:
            if missing:
                continue
            raise
        if component == path and file:
            valid = stat.S_ISREG(st.st_mode) and st.st_nlink == 1
        else:
            valid = stat.S_ISDIR(st.st_mode)
        if (not valid or getattr(st, "st_file_attributes", 0) & 0x400):
            raise ValueError("unsafe state path: %s" % component)
    return path


def _atomic_copy(source, target, *, metadata=None):
    fd, name = tempfile.mkstemp(prefix=".pex88-", dir=target.parent)
    try:
        with os.fdopen(fd, "r+b") as staged:
            shutil.copy2(source, name)
            os.fsync(staged.fileno())
        if metadata is not None:
            shutil.copystat(metadata, name)
            if hasattr(os, "chown"):
                st = metadata.stat()
                os.chown(name, st.st_uid, st.st_gid)
        if target.name == "token" or target.parent.name == "token":
            os.chmod(name, 0o600)
        os.replace(name, target)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _safe(text):
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in str(text))[:40]


def _dest_dir(key):
    if not _registered(key):
        raise ValueError("unregistered backup key: %s" % key)
    return _bounded(store() / "objects" / key, missing=True)


def _entries(directory):
    if not directory.is_dir():
        return []
    items = []
    for item in sorted(directory.iterdir()):
        if not re.fullmatch(r"[0-9]{8}-[0-9]{6}(?:-[0-9]{4})?__[\w.-]+", item.name):
            continue
        try:
            _bounded(item, file=True)
        except (OSError, ValueError):
            continue
        items.append(item)
    return items


def _latest(directory):
    items = _entries(directory)
    return items[-1] if items else None


def snapshot(path, reason="write", kb_dir=None, site_dir=None, force=False):
    """Copy ``path`` into the snapshot store; return the new file or None.

    A failure is recorded in ``errors.log`` instead of propagating: a broken
    backup store must never block a configuration save.
    """
    try:
        return _snapshot(path, reason, kb_dir=kb_dir, site_dir=site_dir,
                         force=force)
    except Exception as exc:
        log_error(path, exc)
        return None


def _snapshot(path, reason="write", kb_dir=None, site_dir=None, force=False, covered=None):
    path = Path(path).expanduser()
    if not path.is_file():
        return None
    key = key_for(path, kb_dir=kb_dir, site_dir=site_dir)
    if key is None:
        return None
    _bounded(path, file=True)
    directory = _dest_dir(key)
    directory.mkdir(parents=True, exist_ok=True)
    if not force:
        latest = _latest(directory)
        try:
            if latest is not None and path.read_bytes() == latest.read_bytes():
                if covered is not None:
                    covered.add(key)
                return None
        except OSError:
            pass
    stamp = time.strftime("%Y%m%d-%H%M%S") + "-%04d" % (time.time_ns() // 1000 % 10000)
    suffix = path.suffix if path.suffix else ""
    dest = directory / ("%s__%s%s" % (stamp, _safe(reason), suffix))
    _atomic_copy(path, dest)
    os.utime(dest, None)
    if not force:
        prune_key(directory)
    if covered is not None:
        covered.add(key)
    return dest


def snapshot_all(reason="cron", kb_dir=None, site_dir=None, site_only=False):
    """Snapshot every covered file; return a list of (key, snapshot path)."""
    written = []
    covered = set()
    kb = Path(kb_dir or default_kb()).expanduser()

    def take(path):
        key = key_for(path, kb_dir=str(kb), site_dir=site_dir)
        try:
            dest = _snapshot(path, reason, kb_dir=str(kb), site_dir=site_dir,
                             covered=covered)
        except Exception as exc:
            log_error(path, exc)
            return
        if dest and key:
            written.append((key, dest))

    if not site_only:
        home = _home()
        for name in HOME_FILES:
            take(home / name)
        for rel in HOME_SUBDIR_FILES:
            take(home / rel)
        if kb.is_dir():
            for current in sorted(kb.rglob("*")):
                if current.is_file() and not current.name.startswith("."):
                    take(current)
    policies = Path(site_dir or default_site()).expanduser()
    if policies.is_dir():
        for current in sorted(policies.rglob("*")):
            if current.is_file() and not current.name.startswith("."):
                take(current)
    if not site_only:
        write_heartbeat(reason, written, covered=covered)
    return written


def log_error(path, exc):
    """Record one failure; the store keeps a bounded history of them."""
    try:
        target = store() / ERROR_LOG
        target.parent.mkdir(parents=True, exist_ok=True)
        line = "%s\t%s\t%s: %s\n" % (
            time.strftime("%Y-%m-%d %H:%M:%S"), path, type(exc).__name__,
            str(exc).replace("\n", " ")[:300])
        with open(target, "a", encoding="utf-8") as handle:
            handle.write(line)
        _trim(target, ERROR_LINES)
    except OSError:
        pass


def _trim(path, keep):
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        if len(lines) > keep:
            path.write_text("\n".join(lines[-keep:]) + "\n", encoding="utf-8")
    except OSError:
        pass


def heartbeat_path():
    return store() / HEARTBEAT


def write_heartbeat(reason, written, covered=None):
    """Mark that the baseline machinery ran, so staleness is detectable."""
    data = {
        "at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "epoch": int(time.time()),
        "reason": reason,
        "written": len(written),
        "keys": sorted(covered if covered is not None else {key for key, _ in written}),
    }
    target = heartbeat_path()
    staged = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False,
                                         dir=target.parent, prefix=".heartbeat-") as handle:
            staged = Path(handle.name)
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write(chr(10))
        os.replace(staged, target)
    except OSError as exc:
        log_error(target, exc)
    finally:
        if staged is not None and staged.exists():
            staged.unlink()


def read_heartbeat():
    try:
        path = _bounded(heartbeat_path(), file=True)
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def health(stale_hours=STALE_HOURS):
    """Return {ok, reasons, ...} so a silent failure becomes visible."""
    reasons = []
    hb = read_heartbeat()
    age = None
    if hb.get("epoch"):
        try:
            age = (time.time() - float(hb["epoch"])) / 3600.0
        except (TypeError, ValueError):
            age = None
    if not hb:
        reasons.append("no baseline heartbeat yet (the daily job has not run)")
    elif age is None or not 0 <= age < float("inf"):
        reasons.append("invalid baseline heartbeat time")
        age = None
    elif age > stale_hours:
        reasons.append("last baseline %.1f h ago (limit %d h)" % (age, stale_hours))

    try:
        lines = (store() / ERROR_LOG).read_text(encoding="utf-8",
                                                 errors="replace").splitlines()
    except OSError:
        lines = []
    cutoff = time.time() - 86400
    recent = 0
    for line in lines:
        try:
            when = time.mktime(time.strptime(line.split("\t")[0], "%Y-%m-%d %H:%M:%S"))
        except Exception:
            continue
        if when >= cutoff:
            recent += 1
    if recent:
        reasons.append("%d snapshot error(s) in the last 24 h" % recent)

    try:
        store()
    except (OSError, ValueError):
        reasons.append("store is not writable")

    keys = hb.get("keys", [])
    if not isinstance(keys, list) or not all(isinstance(key, str) for key in keys):
        keys = []
        reasons.append("invalid baseline coverage keys")
    required = {key for key in HOME_FILES if (_home() / key).is_file()}
    if hb and not required.issubset(keys):
        reasons.append("baseline missing keys: %s" % ", ".join(sorted(required - set(keys))))
    return {
        "keys": keys,
        "ok": not reasons,
        "reasons": reasons,
        "heartbeat": hb.get("at", ""),
        "age_hours": round(age, 1) if age is not None else None,
        "written_last": hb.get("written"),
        "errors_recent": recent,
        "error_last": lines[-1] if lines else "",
    }


def prune_key(directory, keep_days=KEEP_DAYS, keep_max=MAX_PER_KEY):
    items = _entries(directory)
    cutoff = time.time() - keep_days * 86400
    removed = 0
    for item in items:
        try:
            if item.stat().st_mtime < cutoff:
                item.unlink()
                removed += 1
        except OSError:
            pass
    items = _entries(directory)
    if keep_max and len(items) > keep_max:
        for item in items[:len(items) - keep_max]:
            try:
                item.unlink()
                removed += 1
            except OSError:
                pass
    return removed


def prune(keep_days=KEEP_DAYS):
    root = store() / "objects"
    removed = 0
    if root.is_dir():
        for directory in sorted(root.rglob("*")):
            if directory.is_dir() and _registered(directory.relative_to(root).as_posix()):
                removed += prune_key(_bounded(directory), keep_days=keep_days)
    return removed


def entries(key=None):
    """Return {key: [(stamp, reason, size, path), ...]} for one or all keys."""
    root = store() / "objects"
    keys = [key] if key else ([str(p.relative_to(root)).replace(os.sep, "/")
                               for p in sorted(root.rglob("*")) if p.is_dir()]
                              if root.is_dir() else [])
    result = {}
    for name in keys:
        if not _registered(name):
            continue
        directory = _bounded(root / name, missing=True)
        rows = []
        for item in _entries(directory):
            stamp, _, rest = item.name.partition("__")
            reason = rest.rsplit(".", 1)[0] if "." in rest else rest
            try:
                size = item.stat().st_size
            except OSError:
                size = 0
            rows.append((stamp, reason, size, item))
        if rows:
            result[name] = rows
    return result


def restore(key, stamp, kb_dir=None, site_dir=None):
    """Write one snapshot back over the live file; the live file is kept first."""
    target = _bounded(_live_path(key, kb_dir=kb_dir, site_dir=site_dir),
                      file=True, missing=True)
    if not re.fullmatch(r"[0-9]{8}-[0-9]{6}(?:-[0-9]{4})?", stamp):
        raise ValueError("invalid snapshot stamp")
    directory = _dest_dir(key)
    matches = [p for p in _entries(directory) if p.name.partition("__")[0] == stamp]
    if len(matches) != 1:
        raise FileNotFoundError("no unique snapshot %s for %s" % (stamp, key))
    source = _bounded(matches[0], file=True)
    if target.suffix and source.suffix != target.suffix:
        raise ValueError("snapshot suffix does not match backup key")
    if target.suffix == ".json":
        with source.open(encoding="utf-8") as handle:
            if not isinstance(json.load(handle), dict):
                raise ValueError("snapshot must contain a JSON object")
    elif target.suffix in {".yaml", ".yml"}:
        import yaml
        with source.open(encoding="utf-8") as handle:
            if not isinstance(yaml.safe_load(handle), dict):
                raise ValueError("snapshot must contain a YAML mapping")
    elif not source.read_text(encoding="utf-8").strip():
        raise ValueError("empty token snapshot")
    exists = target.is_file()
    if exists and _snapshot(target, "before-restore", kb_dir=kb_dir,
                            site_dir=site_dir, force=True) is None:
        raise OSError("could not preserve the current object")
    target.parent.mkdir(parents=True, exist_ok=True)
    _atomic_copy(source, target, metadata=target if exists else None)
    return target


def _live_path(key, kb_dir=None, site_dir=None):
    if not _registered(key):
        raise ValueError("unregistered backup key: %s" % key)
    home = _home()
    if key in HOME_FILES or key in HOME_SUBDIR_FILES:
        return home / key
    if key.startswith("kb/"):
        return Path(kb_dir or default_kb()).expanduser() / key[3:]
    if key.startswith("site/"):
        return Path(site_dir or default_site()).expanduser() / key[5:]
    return None


def status(kb_dir=None, site_dir=None):
    data = entries()
    total = sum(len(rows) for rows in data.values())
    size = 0
    for rows in data.values():
        size += sum(row[2] for row in rows)
    return {
        "store": str(store()),
        "keys": len(data),
        "snapshots": total,
        "bytes": size,
        "objects": {name: {"snapshots": len(rows),
                           "latest": rows[-1][0] if rows else "",
                           "bytes": sum(r[2] for r in rows)}
                    for name, rows in sorted(data.items())},
    }
