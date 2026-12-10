"""Serialize view replacement using an operating-system file lock."""

import time
from contextlib import contextmanager
from pathlib import Path

from .util import try_file_lock


@contextmanager
def lock_for_path(target, timeout=30.0):
    target = Path(target)
    lock = target.with_name(target.name + ".pex88-view.lock")
    deadline = time.monotonic() + timeout
    while True:
        handle = try_file_lock(lock)
        if handle is not None:
            with handle:
                yield
            return
        if time.monotonic() >= deadline:
            raise TimeoutError("timed out waiting for lock: %s" % lock)
        time.sleep(0.05)
