# Publishing releases

Repository links are configured for `waskosky/tmux-deep-history`.

## Verify the source tree

Run the complete local verification before publishing:

```bash
set -euo pipefail

./scripts/check.sh
python3 scripts/build_release.py --output-dir /tmp/tmux-deep-history-release-check --verify-only
```

## Recommended repository settings

- Require pull requests and passing `CI`, `CodeQL`, and dependency-review checks for `main`.
- Enable private vulnerability reporting.
- Enable secret scanning and push protection when available.
- Enable automatic deletion of merged branches.
- Disable wiki and projects unless they will be maintained.
- Add repository topics such as `tmux`, `terminal`, `scrollback`, `logging`, and `python`.

## Publish version 0.1.0

After the initial push and successful checks:

```bash
set -euo pipefail

git tag -a v0.1.0 -m 'tmux-deep-history 0.1.0'
git push origin v0.1.0
```

The release workflow verifies that the tag matches `VERSION`, reruns checks and the tmux smoke test, creates a deterministic ZIP and SHA-256 checksum, and publishes a GitHub Release with generated notes.

## Local release verification

```bash
set -euo pipefail

make dist
sha256sum -c dist/tmux-deep-history-v0.1.0.zip.sha256
unzip -l dist/tmux-deep-history-v0.1.0.zip
```

On macOS, use `shasum -a 256` to compare the displayed digest when `sha256sum` is unavailable.
