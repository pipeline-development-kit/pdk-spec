"""Acceptance tests for WP-03: the deterministic release tarball (ADR 015)."""

from __future__ import annotations

import gzip
import hashlib
import io
import os
import shutil
import tarfile
import tempfile
import unittest
from pathlib import Path

from tests.helpers import REPO_ROOT, import_script, just_dump, recipe_body_text, run

VERSION = "1.2.3-rc.1"


def repo_files(root: Path) -> dict:
    out = {}
    for top in ("schema", "conformance"):
        for path in sorted((root / top).rglob("*")):
            rel = path.relative_to(root)
            if path.is_file() and not any(p.startswith(".") for p in rel.parts):
                out[rel.as_posix()] = path.read_bytes()
    return out


class ReleaseTarballTests(unittest.TestCase):
    def setUp(self):
        self.release = import_script("release_tarball")
        self.tmp = Path(tempfile.mkdtemp(prefix="pdk-spec-wp03-tarball-"))
        self.addCleanup(shutil.rmtree, self.tmp)

    def build(self, out: str, root: Path = REPO_ROOT) -> Path:
        return self.release.build(VERSION, root, self.tmp / out)

    def members(self, tarball: Path):
        with tarfile.open(tarball, "r:gz") as tar:
            return tar.getmembers()

    def test_tarball_and_checksum_are_named_for_the_version(self):
        tarball = self.build("a")
        self.assertEqual(tarball.name, f"pdk-spec-{VERSION}.tar.gz")
        self.assertTrue((self.tmp / "a" / f"pdk-spec-{VERSION}.tar.gz.sha256").is_file())

    def test_tarball_has_schema_and_conformance_at_root_with_no_top_level_dir(self):
        names = [m.name for m in self.members(self.build("a"))]
        tops = {name.split("/")[0] for name in names}
        self.assertEqual(tops, {"schema", "conformance"})
        self.assertIn("schema/ir/v1/ir.schema.json", names)
        self.assertIn("conformance/ir/needs-from-output-token/ir.json", names)
        self.assertIn("conformance/ir-invalid/unknown-field/README.md", names)
        for name in names:
            with self.subTest(name=name):
                self.assertFalse(name.startswith(("/", "./")) or ".." in name.split("/"))

    def test_entries_are_sorted_with_zero_mtime_owner_and_normalised_modes(self):
        members = self.members(self.build("a"))
        names = [m.name.rstrip("/") for m in members]
        self.assertEqual(names, sorted(names))
        for member in members:
            with self.subTest(name=member.name):
                self.assertEqual(member.mtime, 0)
                self.assertEqual((member.uid, member.gid, member.uname, member.gname), (0, 0, "", ""))
                self.assertEqual(member.mode, 0o755 if member.isdir() else 0o644)
                self.assertTrue(member.isdir() or member.isfile())

    def test_gzip_header_has_no_timestamp_or_filename(self):
        data = self.build("a").read_bytes()
        self.assertEqual(data[:3], b"\x1f\x8b\x08")
        flags = data[3]
        self.assertEqual(flags & 0x08, 0, "FNAME must not be set")
        self.assertEqual(data[4:8], b"\x00\x00\x00\x00", "MTIME must be zero")

    def test_two_builds_are_byte_identical_even_after_touching_source_mtimes(self):
        root = self.tmp / "src"
        for top in ("schema", "conformance"):
            shutil.copytree(REPO_ROOT / top, root / top)
        first = self.build("a", root).read_bytes()
        for path in root.rglob("*"):
            os.utime(path, (1_000_000_000, 1_000_000_000))
            if path.is_file():
                path.chmod(0o600)
        second = self.build("b", root).read_bytes()
        self.assertEqual(first, second)
        self.assertEqual(self.build("c").read_bytes(), first)

    def test_hidden_files_are_left_out(self):
        root = self.tmp / "src"
        for top in ("schema", "conformance"):
            shutil.copytree(REPO_ROOT / top, root / top)
        (root / "conformance" / ".DS_Store").write_bytes(b"junk")
        names = [m.name for m in self.members(self.build("a", root))]
        self.assertNotIn("conformance/.DS_Store", names)

    def test_sha256_file_matches_tarball_in_sha256sum_format(self):
        tarball = self.build("a")
        digest = hashlib.sha256(tarball.read_bytes()).hexdigest()
        checksum = Path(str(tarball) + ".sha256").read_text(encoding="utf-8")
        self.assertEqual(checksum, f"{digest}  {tarball.name}\n")

    def test_extracted_tree_matches_the_repository_files(self):
        with tarfile.open(self.build("a"), "r:gz") as tar:
            extracted = {
                m.name: tar.extractfile(m).read() for m in tar.getmembers() if m.isfile()
            }
        self.assertEqual(extracted, repo_files(REPO_ROOT))

    def test_version_must_be_semver_without_leading_v(self):
        for bad in ["v1.0.0", "1.0", "1.0.0.0", "01.0.0", "", "1.0.0/../x"]:
            with self.subTest(version=bad):
                with self.assertRaises(ValueError):
                    self.release.build(bad, REPO_ROOT, self.tmp / "bad")
        self.assertFalse((self.tmp / "bad").exists() and any((self.tmp / "bad").iterdir()))

    def test_cli_builds_into_out_dir_and_rejects_bad_version(self):
        result = run(["python3", "scripts/release_tarball.py", "0.1.0", "--out-dir", str(self.tmp / "cli")])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.tmp / "cli" / "pdk-spec-0.1.0.tar.gz").is_file())
        bad = run(["python3", "scripts/release_tarball.py", "v0.1.0", "--out-dir", str(self.tmp / "cli")])
        self.assertEqual(bad.returncode, 1)
        self.assertIn("leading 'v'", bad.stderr)

    def test_just_release_tarball_recipe_takes_a_version(self):
        recipe = just_dump()["recipes"]["release-tarball"]
        self.assertEqual([p["name"] for p in recipe["parameters"]], ["version"])
        self.assertIn("scripts/release_tarball.py", recipe_body_text(recipe))

    def test_dist_is_gitignored(self):
        ignored = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("dist/", ignored)
        self.assertIn(".venv/", ignored)

    def test_gzip_payload_is_a_plain_tar(self):
        raw = gzip.decompress(self.build("a").read_bytes())
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as tar:
            self.assertGreater(len(tar.getmembers()), 0)


if __name__ == "__main__":
    unittest.main()
