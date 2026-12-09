"""Job-store checks: concurrent persistence must never lose the temp file."""

import json
import shutil
import tempfile
import threading
import unittest
from pathlib import Path

from pex88.util import atomic_write_json


class AtomicJson(unittest.TestCase):
    def test_concurrent_writers_same_target(self):
        root = Path(tempfile.mkdtemp(prefix="pex88-store-", dir=Path(__file__).parent))
        try:
            target = root / "job.json"
            errors = []

            def writer(n):
                try:
                    for i in range(50):
                        atomic_write_json(target, {"writer": n, "i": i})
                except Exception as exc:  # noqa: BLE001 - the test reports it
                    errors.append(exc)

            threads = [threading.Thread(target=writer, args=(n,)) for n in range(6)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(errors, [])
            self.assertIn("writer", json.loads(target.read_text(encoding="utf-8")))
            self.assertEqual(list(root.glob("*.tmp")), [])
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
