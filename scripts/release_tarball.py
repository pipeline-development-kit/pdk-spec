#!/usr/bin/env python3
"""Build the pdk-spec release tarball and its checksum (ADR 015).

Writes `<out-dir>/pdk-spec-<version>.tar.gz` with `schema/` and
`conformance/` at the archive root (no top-level directory) and
`<out-dir>/pdk-spec-<version>.tar.gz.sha256` in `sha256sum` format.

The build is deterministic, so two builds of the same tree are
byte-identical: entries are sorted, every mtime is 0, owner and group are
0 with empty names, modes are 0755 for directories and 0644 for files, and
the gzip header carries no timestamp or file name. Hidden files (names
starting with `.`) are skipped. Stdlib only.

Usage: python3 scripts/release_tarball.py VERSION [--root DIR] [--out-dir DIR]
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import re
import sys
import tarfile
from pathlib import Path
from typing import List

REPO_ROOT = Path(__file__).resolve().parent.parent
CONTENT_DIRS = ("schema", "conformance")
# Semantic Versioning 2.0.0, without a leading `v`.
SEMVER = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-((?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)"
    r"(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?"
    r"(?:\+([0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*))?$"
)


def tarball_name(version: str) -> str:
    return f"pdk-spec-{version}.tar.gz"


def collect(root: Path) -> List[Path]:
    """Every directory and file under the content dirs, relative to root, sorted."""
    entries = []
    for top in CONTENT_DIRS:
        base = root / top
        if not base.is_dir():
            raise FileNotFoundError(f"{base} is missing")
        entries.append(Path(top))
        for path in base.rglob("*"):
            rel = path.relative_to(root)
            if any(part.startswith(".") for part in rel.parts):
                continue
            if path.is_symlink():
                raise ValueError(f"{rel}: symlinks are not allowed in a release")
            entries.append(rel)
    return sorted(entries, key=lambda p: p.as_posix())


def _info(name: str, is_dir: bool, size: int = 0) -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.type = tarfile.DIRTYPE if is_dir else tarfile.REGTYPE
    info.mode = 0o755 if is_dir else 0o644
    info.size = size
    info.mtime = 0
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    return info


def build_tar_bytes(root: Path) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for rel in collect(root):
            path = root / rel
            if path.is_dir():
                tar.addfile(_info(rel.as_posix() + "/", True))
            else:
                data = path.read_bytes()
                tar.addfile(_info(rel.as_posix(), False, len(data)), io.BytesIO(data))
    return buffer.getvalue()


def gzip_bytes(data: bytes) -> bytes:
    buffer = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buffer, mtime=0, compresslevel=9) as gz:
        gz.write(data)
    return buffer.getvalue()


def build(version: str, root: Path = REPO_ROOT, out_dir: Path = REPO_ROOT / "dist") -> Path:
    if not SEMVER.match(version):
        raise ValueError(
            f"version {version!r} is not a semantic version without a leading 'v'"
        )
    out_dir.mkdir(parents=True, exist_ok=True)
    tarball = out_dir / tarball_name(version)
    data = gzip_bytes(build_tar_bytes(root))
    tarball.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    Path(str(tarball) + ".sha256").write_text(f"{digest}  {tarball.name}\n", encoding="utf-8")
    return tarball


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("version")
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    parser.add_argument("--out-dir", type=Path, default=REPO_ROOT / "dist")
    args = parser.parse_args(argv)
    try:
        tarball = build(args.version, args.root, args.out_dir)
    except (ValueError, FileNotFoundError) as err:
        print(f"release_tarball: {err}", file=sys.stderr)
        return 1
    print(tarball)
    print(str(tarball) + ".sha256")
    return 0


if __name__ == "__main__":
    sys.exit(main())
