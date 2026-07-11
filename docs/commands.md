# Command reference

The executable is `bin/tmux-deep-history`. Targets use normal tmux target syntax; a pane identifier such as `%3` is unambiguous.

| Command | Purpose |
|---|---|
| `install` | Install options, menu, copy-mode bindings, hooks, auto-start, and optional watchdog |
| `uninstall` | Remove bindings and hooks; `--stop-logging` also closes managed pane pipes |
| `start` | Start one pane; supports `--force`, `--notify`, and bootstrap control |
| `stop` | Stop one managed pane |
| `toggle` | Toggle one pane |
| `start-all` | Start every pane, or panes under a session/window target |
| `snapshot` | Save current tmux scrollback without clearing it |
| `archive-clear` | Snapshot and clear current tmux scrollback |
| `view` | Browse clean/raw history, oldest boundary, newest end, or prior servers |
| `search` | Search one pane or all panes; supports regex and case sensitivity |
| `tail` | Follow the newest normalized transcript |
| `status` | Display RAM/disk/pipe metrics; `--json` emits structured output |
| `doctor` | Validate versions, paths, permissions, tools, conflicts, and stale runs |
| `prune` | Enforce retention rules immediately |
| `export` | Combine runs into one clean or raw file |
| `watchdog-start` | Start the optional byte watchdog |
| `watchdog-stop` | Stop the optional byte watchdog |

`hook`, `watchdog`, and `logger` are internal process entrypoints and are exposed primarily for transparent diagnostics.
