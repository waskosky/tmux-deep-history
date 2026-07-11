# Contributing

Contributions are welcome for correctness, portability, terminal normalization, tmux integration, performance, documentation, and tests.

## Development setup

Python runtime dependencies are intentionally avoided. A local editable install is optional:

```bash
set -euo pipefail

python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
./scripts/check.sh
```

## Test commands

```bash
set -euo pipefail

PYTHONPATH=src:tests python3 -m unittest discover -s tests -v
python3 -m compileall -q src tests scripts/build_release.py
bash -n bin/tmux-deep-history tmux-deep-history.tmux scripts/*.sh tests/integration/*.sh
```

When tmux is installed, run the isolated integration test:

```bash
./tests/integration/smoke_tmux.sh
```

The test uses a dedicated tmux socket and temporary state directory. It does not attach to or modify the default tmux server.

## Pull requests

- Keep behavior backward-compatible unless the change is explicitly marked breaking.
- Add or update tests for observable behavior.
- Document new tmux options and commands.
- Do not add mandatory runtime packages without discussing the tradeoff first.
- Preserve private file permissions and foreign `pipe-pane` protection.
- Keep the raw stream lossless; normalization improvements belong only in the text mirror.

## Commit messages

Use a short imperative subject, followed by context when the reason is not obvious. Examples:

```text
Handle split UTF-8 sequences in the normalizer
Protect foreign pane pipes during hook startup
Document byte-watchdog low-disk behavior
```

## Reporting defects

Include tmux and Python versions, operating system, relevant `@deep-history-*` options, `doctor` output, and minimal reproduction steps. Remove secrets from logs and metadata before attaching them.
