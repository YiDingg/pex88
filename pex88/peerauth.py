"""Identify the OS account behind a loopback connection.

The web UI runs as the account it serves and listens on 127.0.0.1 only.  A
browser started by that account opens a TCP connection owned by the same
uid, and the kernel records that uid against the client socket in
/proc/net/tcp (or /proc/net/tcp6).  Matching the client's ephemeral port
against our own listening port therefore proves the caller runs as this
account -- a caller cannot forge a uid.

Every failure path (table missing, socket not listed, uid zeroed because the
kernel hides it) returns "not the owner", so access fails closed and the
token/cookie path still applies.
"""

import os

DEFAULT_TABLES = ("/proc/net/tcp", "/proc/net/tcp6")
ESTABLISHED = "01"


def _port(field):
    """Return the port of a ``0100007F:1F90`` address field."""
    _, _, port = field.rpartition(":")
    try:
        return int(port, 16)
    except ValueError:
        return None


def peer_uid(client_port, server_port, tables=DEFAULT_TABLES):
    """Return the uid owning the loopback socket ``client_port -> server_port``.

    ``None`` means the socket is not visible from this account, which callers
    must treat as "different user".
    """
    for path in tables:
        try:
            with open(path, encoding="ascii", errors="replace") as fh:
                next(fh, None)  # header
                for line in fh:
                    fields = line.split()
                    if len(fields) < 8 or fields[3] != ESTABLISHED:
                        continue
                    if _port(fields[1]) != client_port:
                        continue
                    if _port(fields[2]) != server_port:
                        continue
                    try:
                        return int(fields[7])
                    except ValueError:
                        return None
        except OSError:
            continue
    return None


def same_user(client_port, server_port, uid=None, tables=DEFAULT_TABLES):
    """True when the client socket belongs to ``uid`` (default: this process)."""
    if uid is None:
        geteuid = getattr(os, "geteuid", None)
        if geteuid is None:  # not Linux; nothing to compare against
            return False
        uid = geteuid()
    seen = peer_uid(client_port, server_port, tables)
    return seen is not None and seen == uid
