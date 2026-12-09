"""Minimal stderr warnings for failures that must not break the user flow.

Cache writes, background diagnosis and similar best-effort steps should leave
a trace instead of disappearing.  The Web service already runs under a log
file, so stderr is the natural sink.
"""

import sys
from datetime import datetime


def warn(message, *args):
    if args:
        message = message % args
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    sys.stderr.write("[%s] PEX88 warning: %s\n" % (stamp, message))
    sys.stderr.flush()
