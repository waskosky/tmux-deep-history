#!/usr/bin/env python3
"""Build a deterministic source ZIP with a single top-level repository directory."""

from __future__ import annotations

import argparse
import hashlib
import stat
import tempfile
import zipfile
from pathlib import Path

PROJECT_NAME = "tmux-deep-history"
EXCLUDED_PARTS = {
    ".git",
    ".github-release",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "build",
    "dist",
}
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".swp"}
ZIP_TIMESTAMP = (2020, 1, 1, 0, 0, 0)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=Path("dist"))
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="build and verify in the output directory, then remove the generated files",
    )
    return parser.parse_args()


def included(path: Path, root: Path) -> bool:
    relative = path.relative_to(root)
    if any(part in EXCLUDED_PARTS or part.endswith(".egg-info") for part in relative.parts):
        return False
    if path.suffix in EXCLUDED_SUFFIXES or path.name == ".DS_Store":
        return False
    return path.is_file() and not path.is_symlink()


def add_file(archive: zipfile.ZipFile, path: Path, archive_name: str) -> None:
    data = path.read_bytes()
    info = zipfile.ZipInfo(archive_name, ZIP_TIMESTAMP)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    mode = path.stat().st_mode
    permissions = 0o755 if mode & stat.S_IXUSR else 0o644
    info.external_attr = (stat.S_IFREG | permissions) << 16
    archive.writestr(info, data, compresslevel=9)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_archive(archive_path: Path, root: Path) -> None:
    with zipfile.ZipFile(archive_path) as archive:
        bad = archive.testzip()
        if bad:
            raise RuntimeError(f"corrupt ZIP member: {bad}")
        names = archive.namelist()
        if not names or any(not name.startswith(f"{PROJECT_NAME}/") for name in names):
            raise RuntimeError("release ZIP does not have the expected top-level directory")
        required = {
            f"{PROJECT_NAME}/README.md",
            f"{PROJECT_NAME}/LICENSE",
            f"{PROJECT_NAME}/VERSION",
            f"{PROJECT_NAME}/tmux-deep-history.tmux",
            f"{PROJECT_NAME}/bin/tmux-deep-history",
        }
        missing = sorted(required.difference(names))
        if missing:
            raise RuntimeError(f"release ZIP is missing: {', '.join(missing)}")
        executable_info = archive.getinfo(f"{PROJECT_NAME}/bin/tmux-deep-history")
        executable_mode = (executable_info.external_attr >> 16) & 0o777
        if executable_mode & 0o111 == 0:
            raise RuntimeError("executable bit was not preserved for bin/tmux-deep-history")

    with tempfile.TemporaryDirectory(prefix="tmux-deep-history-verify-") as directory:
        destination = Path(directory)
        with zipfile.ZipFile(archive_path) as archive:
            archive.extractall(destination)
        extracted = destination / PROJECT_NAME
        version = (extracted / "VERSION").read_text(encoding="utf-8").strip()
        if version != (root / "VERSION").read_text(encoding="utf-8").strip():
            raise RuntimeError("extracted VERSION does not match source")


def main() -> int:
    args = parse_args()
    root = Path(__file__).resolve().parents[1]
    version = (root / "VERSION").read_text(encoding="utf-8").strip()
    if not version:
        raise RuntimeError("VERSION is empty")
    requested_output_dir = args.output_dir.expanduser().resolve()
    requested_output_dir.mkdir(parents=True, exist_ok=True)
    temporary_output = (
        tempfile.TemporaryDirectory(prefix=".tmux-deep-history-verify-", dir=requested_output_dir)
        if args.verify_only
        else None
    )
    output_dir = Path(temporary_output.name) if temporary_output is not None else requested_output_dir
    try:
        archive_path = output_dir / f"{PROJECT_NAME}-v{version}.zip"
        checksum_path = archive_path.with_suffix(archive_path.suffix + ".sha256")

        files = sorted(path for path in root.rglob("*") if included(path, root))
        with zipfile.ZipFile(archive_path, "w", allowZip64=True) as archive:
            for path in files:
                relative = path.relative_to(root).as_posix()
                add_file(archive, path, f"{PROJECT_NAME}/{relative}")

        verify_archive(archive_path, root)
        digest = sha256(archive_path)
        checksum_path.write_text(f"{digest}  {archive_path.name}\n", encoding="utf-8")
        print(archive_path)
        print(checksum_path)
    finally:
        if temporary_output is not None:
            temporary_output.cleanup()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
