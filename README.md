# tmux-deep-history

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![tmux 3.2+](https://img.shields.io/badge/tmux-3.2%2B-green.svg)](https://github.com/tmux/tmux)

**Bounded tmux memory, durable disk transcripts, and fast access to history older than the tmux scrollback buffer.**

`tmux-deep-history` keeps tmux's native copy-mode history at a practical size while continuously recording pane output to private, rotated files. Press one key at the top of copy mode to browse older history in a popup, search across panes, follow a live transcript, export a session, or archive and clear the in-memory buffer.

> [!IMPORTANT]
> This plugin does not modify tmux's internal grid and cannot insert disk rows into native copy mode. It provides the closest safe external handoff: native copy mode for recent history, then a popup pager positioned near the disk/random-access-memory boundary for older history.

## Highlights

- **Bounded random-access memory (RAM):** optionally sets a conservative `history-limit`, with an opt-in byte watchdog for pathological terminal output.
- **Automatic recording:** captures existing scrollback, then records current and future panes using named tmux hooks.
- **Two transcript formats:** preserves the raw terminal stream in `.ansi` files and writes a normalized, searchable `.txt` mirror.
- **Disk lifecycle management:** rotates segments, compresses closed segments, and prunes by age, run count, and total bytes.
- **Popup workflow:** browse everything, jump near the older-than-RAM boundary, tail live output, search one pane or all panes, and export.
- **Fast interactive search:** uses `fzf` when available and falls back to a pager-friendly report without requiring it.
- **Conflict protection:** refuses to replace an existing `pipe-pane` consumer unless takeover is explicitly enabled.
- **Private by default:** state directories are mode `0700`; transcript and metadata files are mode `0600`.
- **Operational visibility:** status tables, machine-readable JSON, event logs, a doctor command, and an optional status-line indicator.
- **No Python runtime packages:** the plugin uses only the Python standard library.

## Requirements

- tmux 3.2 or newer.
- Python 3.10 or newer.
- Linux or macOS.
- `less` is recommended. `fzf` is optional.

## Install from the release ZIP

Run this block from the directory containing `tmux-deep-history-v0.1.0.zip`:

```bash
set -euo pipefail

mkdir -p "$HOME/.tmux/plugins"
unzip -o tmux-deep-history-v0.1.0.zip -d "$HOME/.tmux/plugins"

PLUGIN_LINE='run-shell ~/.tmux/plugins/tmux-deep-history/tmux-deep-history.tmux'
grep -qxF "$PLUGIN_LINE" "$HOME/.tmux.conf" 2>/dev/null \
  || printf '\n%s\n' "$PLUGIN_LINE" >> "$HOME/.tmux.conf"

tmux source-file "$HOME/.tmux.conf"
```

## Install with tmux Plugin Manager

Add the plugin to your tmux configuration:

```tmux
set -g @plugin 'waskosky/tmux-deep-history'
```

Then press `prefix + I` in tmux, or install plugins using the tmux Plugin Manager command.

## Default workflow

1. `prefix + H` opens the Deep History menu.
2. Ordinary tmux copy mode remains the fast interface for recent history.
3. In copy mode, `Alt-u` opens the disk transcript near the estimated point immediately before tmux's current in-memory history.
4. The menu provides browsing, search, live tail, snapshots, export, diagnostics, pruning, and the guarded archive-and-clear action.

### Menu keys

| Key | Action |
|---|---|
| `b` | Browse the complete normalized transcript |
| `o` | Browse near the older-than-RAM boundary |
| `/` | Search the current pane |
| `a` | Search every recorded pane |
| `t` | Tail the current normalized transcript |
| `l` | Toggle recording for the current pane |
| `s` | Save an immediate snapshot of tmux history |
| `c` | Confirm, snapshot, and clear tmux's in-memory history |
| `e` | Export the pane transcript |
| `i` | Show status and memory/disk measurements |
| `d` | Run diagnostics |
| `p` | Enforce retention limits now |

## Recommended configuration

Place options before the plugin line in `~/.tmux.conf`:

```tmux
# Recent native copy-mode history retained in tmux memory.
set -g @deep-history-history-limit '50000'

# Durable transcript location and lifecycle.
set -g @deep-history-path '~/.local/state/tmux/deep-history'
set -g @deep-history-segment-size '50MiB'
set -g @deep-history-compress 'on'
set -g @deep-history-retention-days '30'
set -g @deep-history-retention-runs '250'
set -g @deep-history-retention-size '2GiB'

# Open the disk transcript from copy mode with Alt-u.
set -g @deep-history-copy-mode-key 'M-u'

# Optional: turn Page Up at the absolute top into a disk-history handoff.
# This replaces the Page Up binding in both copy-mode tables.
set -g @deep-history-seamless-pageup 'off'

# Optional byte watchdog. Zero disables automatic clearing.
set -g @deep-history-max-pane-history-bytes '0'

run-shell ~/.tmux/plugins/tmux-deep-history/tmux-deep-history.tmux
```

All options are documented in [docs/configuration.md](docs/configuration.md).

## Status-line indicator

Append the plugin-provided format wherever it fits your theme:

```tmux
set -ag status-right ' #{@deep-history-status-format}'
```

`H` indicates a pane managed by the plugin. `!` indicates a detected pipe conflict or startup error.

## Command-line interface

The bundled executable can be used from inside tmux:

```bash
~/.tmux/plugins/tmux-deep-history/bin/tmux-deep-history status
~/.tmux/plugins/tmux-deep-history/bin/tmux-deep-history doctor
~/.tmux/plugins/tmux-deep-history/bin/tmux-deep-history start -t '%3' --mirror-output ~/.local/state/codexfarm/logs/pane.log
~/.tmux/plugins/tmux-deep-history/bin/tmux-deep-history search --all -q 'connection refused'
~/.tmux/plugins/tmux-deep-history/bin/tmux-deep-history export -t '%3' --mode clean
~/.tmux/plugins/tmux-deep-history/bin/tmux-deep-history archive-clear -t '%3' --notify
```

Run `tmux-deep-history --help` and `tmux-deep-history <command> --help` for the complete command reference.

## Storage layout

By default, state is stored beneath `~/.local/state/tmux/deep-history`:

```text
servers/
  <tmux-server-identity>/
    server.json
    events.jsonl
    panes/
      <pane-number>/
        runs/
          <timestamp-random-id>/
            metadata.json
            bootstrap.txt
            bootstrap.ansi
            000000.txt
            000000.ansi
            000001.txt.gz
            000001.ansi.gz
```

A **run** starts whenever recording begins for a pane. The bootstrap files capture history already in tmux. Numbered segments contain subsequent output. Closed segments may be compressed; the newest live segment remains uncompressed so tailing never races a final rename.

See [docs/architecture.md](docs/architecture.md) and [docs/record-format.md](docs/record-format.md) for implementation details.

## Memory and disk behavior

The plugin does not make tmux history itself disk-backed. tmux still retains up to `history-limit` rows per pane in memory. The plugin separately streams pane output to disk. This means:

- Reducing `history-limit` bounds the normal row count retained by tmux.
- Disk transcripts can be much larger than tmux history without consuming equivalent tmux memory.
- The optional watchdog can snapshot and clear a pane when tmux reports history above a configured byte threshold.
- A lower tmux row limit does not guarantee an exact byte limit because line width, Unicode, styling, hyperlinks, and application redraw behavior vary.
- The tmux server's resident set size may not immediately shrink after history is freed because the process allocator can retain freed arenas for reuse.

## Output semantics and limitations

- tmux permits only one `pipe-pane` output consumer per pane. The plugin detects a foreign pipe and refuses takeover by default.
- Integrations that still need a flat raw log should use `start --mirror-output PATH` instead of attaching a second `pipe-pane` consumer.
- `pipe-pane` records terminal output, not a semantic shell command log. Commands usually appear because shells echo input, but password prompts and disabled echo behave differently.
- The normalized text transcript handles color, carriage-return progress bars, backspace, horizontal cursor movement, erase-in-line, and common control sequences. Highly interactive full-screen applications may still produce imperfect text. The raw `.ansi` stream remains available for forensic playback.
- Output emitted during the very small startup interval between bootstrap capture and opening the pane pipe can theoretically be missed.
- The older-than-RAM position is estimated from transcript line count and current tmux history size; it is not a byte-perfect grid boundary.
- Existing history that tmux discarded before the plugin began recording cannot be recovered.

## Security and privacy

Terminal transcripts may contain API keys, database output, private paths, customer data, copied secrets, and commands. The plugin creates private state and disables the pager's persistent search history, but access to your operating-system account still grants access to the files. Configure retention appropriately and avoid syncing the state directory to an untrusted service.

Read [SECURITY.md](SECURITY.md) and [docs/security-and-privacy.md](docs/security-and-privacy.md) before enabling long retention periods.

## Development

```bash
set -euo pipefail

git clone https://github.com/waskosky/tmux-deep-history.git
cd tmux-deep-history
./scripts/check.sh
python3 scripts/build_release.py
```

The test suite uses only `unittest`; the integration smoke test runs automatically when tmux is installed. See [CONTRIBUTING.md](CONTRIBUTING.md) and [docs/publishing.md](docs/publishing.md).

## License

[MIT](LICENSE)
