# Configuration reference

All settings are tmux user options. Define them before loading `tmux-deep-history.tmux`, then reload the tmux configuration.

```bash
tmux source-file "$HOME/.tmux.conf"
```

Options changed later are read by newly invoked commands. Reloading the plugin reinstalls bindings and hooks with the current values.

## Core behavior

| Option | Default | Meaning |
|---|---:|---|
| `@deep-history-path` | XDG state directory | Root for private transcript and metadata storage. The default is `$XDG_STATE_HOME/tmux/deep-history`, or `~/.local/state/tmux/deep-history` when `XDG_STATE_HOME` is unset. |
| `@deep-history-history-limit` | `50000` | Row limit applied to newly created tmux panes when `set-history-limit` is enabled. Existing panes retain the limit with which they were created. |
| `@deep-history-set-history-limit` | `on` | Whether plugin installation sets the global tmux `history-limit`. |
| `@deep-history-auto-start` | `on` | Start recording current panes at load time and future panes through named hooks. |
| `@deep-history-capture-existing` | `on` | Capture all scrollback currently retained by tmux before starting the live output pipe. |
| `@deep-history-allow-pipe-takeover` | `off` | Permit replacement of an existing, non-plugin `pipe-pane` consumer. Leave off unless takeover is intentional. |
| `@deep-history-quiet` | `on` | Suppress routine tmux messages. Errors and explicitly requested notifications still appear. |

## Segment and retention settings

| Option | Default | Meaning |
|---|---:|---|
| `@deep-history-segment-size` | `50MiB` | Rotate the current raw stream after approximately this many raw bytes. Minimum effective value is 1 MiB. |
| `@deep-history-compress` | `on` | Gzip closed raw and normalized segments. The newest segment remains uncompressed. |
| `@deep-history-retention-days` | `30` | Delete inactive runs older than this many days. `0` disables the age rule. |
| `@deep-history-retention-runs` | `250` | Keep at most this many runs across all tmux server histories in the configured state root. Active runs are never deleted. `0` disables the count rule. |
| `@deep-history-retention-size` | `2GiB` | Keep all stored tmux server histories below this approximate aggregate total. Old inactive runs are removed first. `0` disables the byte rule. |

Byte values accept suffixes such as `KiB`, `MiB`, `GiB`, `K`, `M`, and `G`; fractional values such as `1.5GiB` are accepted.

## Interface settings

| Option | Default | Meaning |
|---|---:|---|
| `@deep-history-pager` | `less -R -N` | Pager command for browse and search reports. |
| `@deep-history-popup-width` | `92%` | tmux popup width. |
| `@deep-history-popup-height` | `88%` | tmux popup height. |
| `@deep-history-menu-key` | `H` | Prefix-table key that opens the plugin menu. |
| `@deep-history-copy-mode-key` | `M-u` | Key in `copy-mode` and `copy-mode-vi` that opens older disk history. |
| `@deep-history-seamless-pageup` | `off` | Replace Page Up in both copy-mode tables. At the absolute top of tmux history, Page Up opens disk history; elsewhere it pages up normally. |
| `@deep-history-search-limit` | `5000` | Maximum matches materialized by one search. |
| `@deep-history-use-fzf` | `on` | Use `fzf` for interactive result selection when installed and attached to a terminal. |

### Custom key example

```tmux
set -g @deep-history-menu-key 'M-H'
set -g @deep-history-copy-mode-key 'M-b'
```

### Status-line example

```tmux
set -ag status-right ' #{@deep-history-status-format}'
```

## Optional byte watchdog

The watchdog is disabled by default. It periodically reads tmux's `history_bytes` format for every pane. When a pane exceeds the limit, it ensures logging is active, saves a tmux snapshot, and clears that pane's in-memory history.

| Option | Default | Meaning |
|---|---:|---|
| `@deep-history-max-pane-history-bytes` | `0` | Per-pane threshold. `0` disables the watchdog. A starting value such as `256MiB` is intentionally conservative. |
| `@deep-history-watchdog-interval` | `30` | Seconds between pane checks; minimum 5. |
| `@deep-history-watchdog-prune-interval` | `3600` | Seconds between retention passes; minimum 60. |
| `@deep-history-watchdog-min-free` | `512MiB` | Do not snapshot-and-clear when the transcript filesystem has less free space than this floor. |

Example:

```tmux
set -g @deep-history-max-pane-history-bytes '256MiB'
set -g @deep-history-watchdog-interval '30'
set -g @deep-history-watchdog-min-free '2GiB'
```

Automatic clearing changes copy-mode behavior and should be enabled only after confirming that disk logging, retention, backups, and free-space monitoring match your needs.

## Full example

See [`examples/tmux.conf`](../examples/tmux.conf).
