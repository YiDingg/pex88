"""Technology catalogue facade.

The catalogue is data, not code: profiles live in ``config/technologies``
(package defaults) and ``site/technologies`` (site overrides).  This module
keeps the historical API so call sites do not need to know where the values
come from.
"""

from __future__ import annotations

from . import profile
from .config import CORNER_CHOICES


# Raw package profiles, ordered as shipped.  Tests and the view layer use this
# list for capability defaults; runtime code should call ``technology(cfg, id)``
# so host overrides and interpolation are applied.
TECHNOLOGIES = profile.builtin_technologies()
DEFAULT_TECHNOLOGY = profile.default_technology_id() or "gf45"

DEFAULT_CAPABILITIES = dict(profile.DEFAULT_CAPABILITIES)


def technology(cfg, tech_id):
    """Return one catalogue entry with host, site and user overrides merged."""
    return profile.resolve(cfg or {}, tech_id)


def capabilities(tech):
    """Capability flags for one catalogue entry, with site overrides."""
    caps = dict(DEFAULT_CAPABILITIES)
    tech = tech or {}
    caps.update(tech.get("capabilities") or {})
    caps.update((tech.get("settings") or {}).get("capabilities") or {})
    return caps


def capability(cfg, tech_id, key, default=None):
    return capabilities(technology(cfg, tech_id)).get(key, default)


def builtin_capabilities(tech_id):
    """Capabilities from the shipped catalogue, ignoring site overrides."""
    for item in TECHNOLOGIES:
        if item["id"] == tech_id:
            return capabilities(item)
    return dict(DEFAULT_CAPABILITIES)


def public_technologies(cfg, account=None):
    """Enabled technologies this account may use on the selected host."""
    allowed = set(profile.allowed_technologies(cfg, account))
    items = []
    for item in profile.builtin_technologies():
        if item["id"] not in allowed:
            continue
        try:
            merged = technology(cfg, item["id"])
        except Exception as exc:
            from .log import warn
            warn("technology %s skipped in the catalogue: %s", item["id"], exc)
            continue
        if merged and merged.get("enabled", True):
            items.append(merged)
    return items


def corner_choices():
    """Union of corner ids, kept for callers that only need the labels."""
    seen = []
    for item in TECHNOLOGIES:
        for corner in item.get("corners") or []:
            if corner not in seen:
                seen.append(corner)
    return seen or list(CORNER_CHOICES)


def host_info(cfg):
    """Selected host profile in the small shape the UI needs."""
    tech = technology(cfg, DEFAULT_TECHNOLOGY) or {}
    return tech.get("_host") or {}
