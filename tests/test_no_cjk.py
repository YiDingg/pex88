"""Guard the English-only rule for every user-visible Python string.

``web/`` is covered by ``test_ui_language``; failure diagnosis is assembled in
Python (``details._analyze``, ``kb`` fallbacks), so those string constants need
the same rule.  Docstrings and comments may stay in any language.
"""

import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CJK = re.compile(r"[一-鿿]")


def _docstring_ids(tree):
    ids = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef,
                             ast.AsyncFunctionDef, ast.ClassDef)):
            body = getattr(node, "body", None) or []
            if (body and isinstance(body[0], ast.Expr)
                    and isinstance(body[0].value, ast.Constant)
                    and isinstance(body[0].value.value, str)):
                ids.add(id(body[0].value))
    return ids


class PythonStrings(unittest.TestCase):
    def test_user_visible_strings_are_english(self):
        offenders = []
        for path in sorted((ROOT / "pex88").rglob("*.py")):
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source)
            docs = _docstring_ids(tree)
            for node in ast.walk(tree):
                if (isinstance(node, ast.Constant)
                        and isinstance(node.value, str)
                        and id(node) not in docs
                        and CJK.search(node.value)):
                    offenders.append("%s:%d" % (path.relative_to(ROOT), node.lineno))
        self.assertEqual(offenders, [],
                         "CJK in user-visible Python strings:\n" + "\n".join(offenders))


if __name__ == "__main__":
    unittest.main()
