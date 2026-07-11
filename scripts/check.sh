#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON:-python3}"

cd "$ROOT_DIR"

"$PYTHON_BIN" -m compileall -q src tests scripts/build_release.py scripts/set_repository_owner.py
PYTHONPATH="$ROOT_DIR/src:$ROOT_DIR/tests${PYTHONPATH:+:$PYTHONPATH}" \
    "$PYTHON_BIN" -m unittest discover -s tests -v

bash -n bin/tmux-deep-history tmux-deep-history.tmux scripts/*.sh tests/integration/*.sh

if command -v ruff >/dev/null 2>&1; then
    ruff check src tests scripts/build_release.py scripts/set_repository_owner.py
    ruff format --check src tests scripts/build_release.py scripts/set_repository_owner.py
else
    printf '%s\n' 'ruff not installed; static Python lint skipped'
fi

if command -v shellcheck >/dev/null 2>&1; then
    shellcheck bin/tmux-deep-history tmux-deep-history.tmux scripts/*.sh tests/integration/*.sh
else
    printf '%s\n' 'shellcheck not installed; shell lint skipped'
fi

if command -v tmux >/dev/null 2>&1; then
    tests/integration/smoke_tmux.sh
else
    printf '%s\n' 'tmux not installed; integration smoke test skipped'
fi

"$PYTHON_BIN" scripts/build_release.py --output-dir "${TMPDIR:-/tmp}/tmux-deep-history-release-check" --verify-only
