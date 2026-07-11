# Architecture

## Data flow

```text
application in pane
       |
       | terminal output
       v
 tmux pane/grid  -----------------------> native copy mode
       |                                  recent history in RAM
       |
       | pipe-pane -O
       v
 StreamLogger
       |\
       | \---- lossless bytes ----------> numbered .ansi segment
       |
       \------ TranscriptNormalizer ----> numbered .txt segment
                                             |
                      rotation + gzip <------+
                                             |
                      search / pager / export / live tail
```

The plugin deliberately leaves tmux's grid implementation untouched. tmux owns the terminal state and recent copy-mode history. A separate logger receives the pane's output stream and persists it to disk.

## Components

- `tmux-deep-history.tmux` is the tmux Plugin Manager-compatible entrypoint.
- `bin/tmux-deep-history` locates Python, sets the package path, and invokes the command-line interface.
- `tmux.py` is a narrow wrapper around tmux commands and formats.
- `service.py` owns tmux bindings, hooks, logging lifecycle, popups, search, status, export, pruning, and the watchdog.
- `storage.py` creates server/pane/run identities, metadata, snapshots, combined views, and retention decisions.
- `logger.py` writes raw and normalized segments and compresses rotated segments in a single background worker.
- `normalizer.py` incrementally converts a terminal byte stream into searchable text without delaying raw persistence.
- `search.py` scans normalized files, including gzip-compressed segments.

## Server identity

Each tmux server receives a directory derived from its process identifier, start time, socket path, and a short SHA-256 digest. This prevents unrelated servers from overwriting one another and allows `--all-servers` queries to search previous server lifetimes.

## Pane and run identity

A pane directory is based on the numeric portion of `#{pane_id}`. Each recording lifecycle receives a timestamp plus random suffix. Metadata records the pane, window, session, working directory, current command, tmux version, history metrics, segment list, byte counters, and status.

## Startup sequence

1. Resolve the target pane.
2. Acquire a per-pane advisory lock.
3. Detect whether an output pipe already exists and whether the plugin owns it.
4. Create run metadata.
5. Capture existing plain and escape-preserving tmux history when enabled.
6. Set pane ownership options.
7. Open `pipe-pane -O -o` with the internal logger command.
8. Wait briefly for the logger ready file and verify that tmux reports an active pipe.

A failure marks metadata as errored, removes ownership options, records an event, and leaves a diagnostic pane option.

## Rotation and durability

The logger writes raw and normalized files with unbuffered binary handles. Metadata is atomically replaced. At rotation, files are flushed and synchronized, a new segment is opened, and the closed pair is compressed by one worker thread. The final segment remains uncompressed for safe tailing and recovery.

The design does not call `fsync` for every chunk because that would impose excessive latency and storage wear. A sudden power loss can therefore lose the operating system's most recent dirty pages, as with ordinary buffered logs.

## Normalization model

The normalizer is intentionally bounded and incremental. It handles split UTF-8 sequences, styling escapes, operating-system-command strings, carriage-return updates, backspace, tabs, horizontal cursor movement, insertion/deletion, erase-in-line, and common clear-screen forms. It caps one logical line to prevent an unbounded redraw sequence from accumulating indefinitely.

It is not a complete terminal emulator. Raw `.ansi` segments are authoritative when normalized output is ambiguous.

## Retention

Retention rules run in this order:

1. Age.
2. Maximum run count.
3. Maximum aggregate bytes.

Rules apply across all server-history directories in the configured state root. Only inactive runs are eligible for deletion. Active runs remain even when they cause a configured limit to be exceeded. Users should monitor free disk separately.

## Watchdog

The optional watchdog is a detached process scoped to one tmux server. An advisory lock prevents duplicate watchdogs. It reloads configuration each cycle, checks disk free space, snapshots over-limit panes, clears their tmux history, periodically prunes, and records events.
