#!/usr/bin/env python3
"""Replace publication placeholders with a GitHub owner name."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

PLACEHOLDER = "OWNER/tmux-deep-history"
PLACEHOLDER_RE = re.compile(rf"(?<![A-Za-z0-9_$-]){re.escape(PLACEHOLDER)}(?![A-Za-z0-9_-])")
OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")
EXCLUDED_PARTS = {".git", ".ruff_cache", ".venv", "dist", "build", "__pycache__"}
TEXT_SUFFIXES = {".cff", ".conf", ".md", ".toml", ".txt", ".yml", ".yaml"}


def configure_repository_owner(root: Path, owner: str) -> list[Path]:
    replacement = f"{owner}/tmux-deep-history"
    changed: list[Path] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        relative = path.relative_to(root)
        if any(part in EXCLUDED_PARTS or part.endswith(".egg-info") for part in relative.parts):
            continue
        if path.suffix not in TEXT_SUFFIXES:
            continue
        text = path.read_text(encoding="utf-8")
        updated = PLACEHOLDER_RE.sub(replacement, text)
        if updated != text:
            path.write_text(updated, encoding="utf-8")
            changed.append(relative)
    return changed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("owner", help="GitHub user or organization, without a URL")
    args = parser.parse_args()
    owner = args.owner.strip()
    if not OWNER_RE.fullmatch(owner):
        parser.error("owner must be a valid GitHub user or organization name")

    root = Path(__file__).resolve().parents[1]
    replacement = f"{owner}/tmux-deep-history"
    changed = configure_repository_owner(root, owner)
    if not changed:
        print(f"No {PLACEHOLDER!r} placeholders remained.")
        return 0
    print(f"Configured repository references for {replacement}:")
    for path in changed:
        print(f"  {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
