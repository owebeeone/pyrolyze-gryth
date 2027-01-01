"""Keep application state in GRIP. Run with python -m unittest."""

import ast
import io
import re
import tokenize
import unittest
from pathlib import Path

BANNED = {"use_state", "use_effect", "use_memo"}
# Owner approval required. ID -> (relative file, hook, reason).
# Place "# grip-approval: ID" on the exact line. One ID per occurrence.
APPROVALS = {}


def violations(sources, approvals):
    errors = []
    used = set()
    for path, source in sources.items():
        markers = {}
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            if token.type == tokenize.COMMENT and "grip-approval:" in token.string:
                match = re.fullmatch(r"# grip-approval: ([\w-]+)\s*", token.string)
                if match:
                    markers[token.start[0]] = match[1]
                else:
                    errors.append(f"{path}:{token.start[0]} invalid approval")

        tree = ast.parse(source, filename=path)
        aliases = {
            node.asname: node.name
            for node in ast.walk(tree)
            if isinstance(node, ast.alias) and node.name in BANNED and node.asname
        }
        for node in ast.walk(tree):
            if isinstance(node, ast.alias):
                hook = node.name
                if hook == "*":
                    errors.append(f"{path}:{node.lineno} avoid wildcard imports")
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                hook = aliases.get(node.id, node.id)
            elif isinstance(node, ast.Attribute):
                hook = node.attr
            else:
                continue
            if hook not in BANNED:
                continue
            line = node.end_lineno
            key = markers.pop(line, None)
            entry = approvals.get(key)
            if (
                not entry
                or entry[:2] != (path, hook)
                or not entry[2].strip()
                or key in used
            ):
                errors.append(f"{path}:{line} unapproved {hook}")
            else:
                used.add(key)
        errors.extend(f"{path}:{line} unused approval" for line in markers)
    errors.extend(f"stale approval {key}" for key in sorted(approvals.keys() - used))
    return errors


class HookPolicy(unittest.TestCase):
    def test_application_sources(self):
        root = Path(__file__).resolve().parent
        sources = {
            file.relative_to(root).as_posix(): file.read_text(encoding="utf-8")
            for file in root.rglob("*.py")
            if file != Path(__file__).resolve()
            and not {".venv", ".git", "build", "dist", "__pycache__"}.intersection(
                file.relative_to(root).parts
            )
        }
        self.assertIn("app.py", sources)
        self.assertEqual(violations(sources, APPROVALS), [])

    def test_import_alias_and_qualified_use(self):
        code = (
            "from pyrolyze.api import use_state as state\n"
            "state(0)\napi.use_effect(fn)\nuse_memo(fn)\n"
            "# use_state\nmessage = 'use_effect'\n"
        )
        self.assertEqual(len(violations({"a.py": code}, {})), 4)

    def test_approval_matches_exactly_once(self):
        approved = {"A": ("a.py", "use_memo", "test fixture")}
        line = "use_memo(fn)  # grip-approval: A\n"
        self.assertEqual(violations({"a.py": line}, approved), [])
        for sources in (
            {"a.py": line * 2},
            {"b.py": line},
            {"a.py": line.replace("use_memo", "use_effect")},
            {"a.py": ""},
            {"a.py": "# grip-approval: A\nuse_memo(fn)"},
        ):
            with self.subTest(sources=sources):
                self.assertTrue(violations(sources, approved))
        self.assertTrue(violations({"a.py": line}, {}))
