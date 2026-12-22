"""Acceptance and property tests for WP-01: the JSON well-formedness gate."""

from __future__ import annotations

import json
import random
import sys
import tempfile
import unittest
from pathlib import Path

from tests.helpers import REPO_ROOT, run

SCRIPT = REPO_ROOT / "scripts" / "check_json.py"
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "lint"


def check(root: Path):
    return run([sys.executable, str(SCRIPT), str(root)])


def random_json(rng: random.Random, depth: int = 0):
    """Generate an arbitrary JSON value (seeded, so failures reproduce)."""
    scalars = [
        lambda: None,
        lambda: rng.choice([True, False]),
        lambda: rng.randint(-(10**12), 10**12),
        lambda: rng.uniform(-1e6, 1e6),
        lambda: "".join(
            rng.choice('abcXYZ \t"\\/é☃\U0001f600{}[],:')
            for _ in range(rng.randint(0, 12))
        ),
    ]
    if depth >= 4 or rng.random() < 0.3:
        return rng.choice(scalars)()
    if rng.random() < 0.5:
        return [random_json(rng, depth + 1) for _ in range(rng.randint(0, 5))]
    return {
        f"k{rng.randint(0, 99)}": random_json(rng, depth + 1)
        for _ in range(rng.randint(0, 5))
    }


class CheckJsonTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(SCRIPT.is_file(), f"{SCRIPT} is missing")
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_json_check_accepts_well_formed_files(self):
        (self.root / "a.json").write_text('{"a": [1, 2, {"b": null}]}\n')
        (self.root / "nested").mkdir()
        (self.root / "nested" / "b.json").write_text("[]\n")
        result = check(self.root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_json_check_rejects_malformed_file_and_names_file_and_line(self):
        target = self.root / "schema" / "broken.json"
        target.parent.mkdir()
        target.write_text((FIXTURES / "malformed.json").read_text())
        result = check(self.root)
        self.assertNotEqual(result.returncode, 0)
        self.assertRegex(result.stderr, r"schema/broken\.json:4:\d+: ")

    def test_json_check_rejects_duplicate_keys(self):
        (self.root / "dup.json").write_text('{"a": 1, "a": 2}\n')
        result = check(self.root)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("dup.json", result.stderr)
        self.assertIn("duplicate key", result.stderr)

    def test_json_check_reports_duplicate_key_at_its_enclosing_object(self):
        (self.root / "dup.json").write_text(
            '{\n  "outer": 1,\n  "inner": {"a": 1,\n            "a": 2}\n}\n'
        )
        result = check(self.root)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("dup.json:3:12: duplicate key 'a'", result.stderr)

    def test_json_check_lints_target_and_pdk_out_directories(self):
        bad = (FIXTURES / "malformed.json").read_text()
        for directory in ["target", "pdk.out"]:
            with self.subTest(directory=directory):
                with tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp) / directory
                    path.mkdir()
                    (path / "bad.json").write_text(bad)
                    result = check(Path(tmp))
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(f"{directory}/bad.json", result.stderr)

    def test_json_check_skips_node_modules_and_lint_fixtures(self):
        bad = (FIXTURES / "malformed.json").read_text()
        for skipped in ["node_modules/pkg", "tests/fixtures/lint", ".git"]:
            path = self.root / skipped
            path.mkdir(parents=True)
            (path / "bad.json").write_text(bad)
        result = check(self.root)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_repository_json_is_well_formed(self):
        result = check(REPO_ROOT)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_property_every_serialised_json_value_passes(self):
        rng = random.Random(20261222)
        for i in range(300):
            value = random_json(rng)
            (self.root / f"case{i}.json").write_text(
                json.dumps(value, ensure_ascii=rng.random() < 0.5,
                           indent=rng.choice([None, 2]))
            )
        result = check(self.root)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_property_every_strict_prefix_of_a_container_fails(self):
        rng = random.Random(122026)
        cases = 0
        while cases < 60:
            value = random_json(rng)
            if not isinstance(value, (list, dict)):
                continue
            text = json.dumps(value)
            cut = rng.randint(0, len(text) - 1)
            with self.subTest(text=text, cut=cut):
                with tempfile.TemporaryDirectory() as tmp:
                    (Path(tmp) / "prefix.json").write_text(text[:cut])
                    result = check(Path(tmp))
                    self.assertNotEqual(result.returncode, 0, text[:cut])
            cases += 1


if __name__ == "__main__":
    unittest.main()
