"""Small deck-template renderer.

Templates use ``${name}`` placeholders only; there is no expression
language and no Jinja dependency.  A missing placeholder is an error, so a
typo cannot silently leave ``${...}`` in a Calibre or StarRC deck.
"""

import re

from .util import ToolError

_VAR = re.compile(r"\$\{([A-Za-z0-9_.]+)\}")


def render(text, values, source=""):
    """Replace every ``${key}`` with ``values[key]`` or raise ToolError."""
    missing = []

    def replace(match):
        key = match.group(1)
        if key not in values:
            missing.append(key)
            return match.group(0)
        value = values[key]
        return "" if value is None else str(value)

    rendered = _VAR.sub(replace, text)
    if missing:
        unique = sorted(set(missing))
        where = (" in %s" % source) if source else ""
        raise ToolError("deck template%s is missing placeholders: %s"
                        % (where, ", ".join(unique)))
    return rendered
