"""Test bootstrap: the build account is not part of the site policy."""

import json
import os
import tempfile
from pathlib import Path

_path = Path(tempfile.gettempdir()) / "pex88-test-access.json"
_path.write_text(json.dumps({"default_policy": "allow", "admins": [],
                             "accounts": {}}), encoding="utf-8")
os.environ.setdefault("PEX88_ACCESS_FILE", str(_path))
