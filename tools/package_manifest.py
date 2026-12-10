#!/usr/bin/env python3
"""Freeze the package inputs and verify every archived payload byte."""

import argparse
import hashlib
import io
import json
import re
import tarfile
from pathlib import Path

MANIFEST = "PACKAGE-MANIFEST.json"
EXCLUDED = {".git", ".pytest_cache", "__pycache__"}


def version(root):
    ver = (root / "VERSION").read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", ver):
        raise ValueError("invalid VERSION")
    markers = {
        "pex88/__init__.py": '__version__ = "%s"' % ver,
        "skill/pex88_menu.il": 'pex88Version "%s"' % ver,
        "pex88/web.py": 'server_version = "PEX88/%s" % __version__',
        "README.md": "PEX88 v%s " % ver,
    }
    for name, marker in markers.items():
        if marker not in (root / name).read_text(encoding="utf-8"):
            raise ValueError("version mismatch in %s" % name)
    return ver


def collect(root):
    files = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if rel.parts[0] == "site" or EXCLUDED.intersection(rel.parts) or path.suffix == ".pyc":
            continue
        if path.is_symlink():
            raise ValueError("package input must not be a link: %s" % rel)
        if path.is_dir():
            continue
        if not path.is_file() or rel.as_posix() == MANIFEST:
            raise ValueError("unsupported package input: %s" % rel)
        files[rel.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return files


def build(root, stream, payload):
    def checked_filter(info):
        if not info.isfile():
            raise ValueError("non-regular package input: %s" % info.name)
        return info

    with tarfile.open(fileobj=stream, mode="w:gz", dereference=True) as archive:
        for name in payload["sha256"]:
            archive.add(root / name, arcname=root.name + "/" + name,
                        recursive=False, filter=checked_filter)
        data = (json.dumps(payload, sort_keys=True, indent=2) + chr(10)).encode()
        info = tarfile.TarInfo(root.name + "/" + MANIFEST)
        info.size = len(data)
        archive.addfile(info, io.BytesIO(data))


def verify(stream, prefix, expected):
    observed = {}
    recorded = None
    with tarfile.open(fileobj=stream, mode="r:gz") as archive:
        for member in archive:
            if not member.isfile() or not member.name.startswith(prefix + "/"):
                raise ValueError("unexpected archive member: %s" % member.name)
            name = member.name[len(prefix) + 1:]
            with archive.extractfile(member) as handle:
                if name == MANIFEST and recorded is None:
                    recorded = json.load(handle)
                elif name in expected["sha256"] and name not in observed:
                    observed[name] = hashlib.sha256(handle.read()).hexdigest()
                else:
                    raise ValueError("unexpected or duplicate member: %s" % name)
    if recorded != expected or observed != expected["sha256"]:
        raise ValueError("archived contents differ from build inputs")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    files = collect(root)
    generated = [name for name in files if name == "web/docs/docs.json"
                 or name.startswith("web/docs/assets/")]
    payload = {"version": version(root), "generated": generated, "sha256": files}
    # Verify before opening the output file, so failures preserve an existing package.
    stream = io.BytesIO()
    build(root, stream, payload)
    stream.seek(0)
    verify(stream, root.name, payload)
    with args.output.open("wb" if args.force else "xb") as handle:
        handle.write(stream.getbuffer())
    print("verified %d package inputs with SHA-256" % len(payload["sha256"]))


if __name__ == "__main__":
    main()
