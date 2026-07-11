# Record format

The on-disk format is intentionally simple so transcripts remain usable without the plugin.

## Server metadata

`server.json` contains:

```json
{
  "schema_version": 1,
  "plugin_version": "0.1.0",
  "server_key": "...",
  "tmux_pid": "1234",
  "tmux_start_time": "...",
  "tmux_socket_path": "/tmp/tmux-1000/default",
  "tmux_version": "tmux 3.6a",
  "created_at": "2026-07-11T00:00:00+00:00"
}
```

## Run metadata

Every run has `metadata.json`. Important fields include:

- `schema_version` and `plugin_version`.
- `kind`: `stream` or `snapshot`.
- `run_id`, `created_at`, `started_at`, and `ended_at`.
- `status`: `starting`, `active`, `closing`, `closed`, `stale`, or `error`.
- Nested `pane`, `window`, and `session` objects.
- `history_at_start` with rows, limit, and bytes reported by tmux.
- `logger_pid`, `segments`, `current_segment`, `raw_bytes`, and `clean_bytes`.
- Optional `error` and `stop_signal` fields.

Metadata writes use an atomic temporary-file replacement and private file permissions.

## Transcript files

| Pattern | Content |
|---|---|
| `bootstrap.txt` | Plain tmux history captured before live logging |
| `bootstrap.ansi` | Escape-preserving tmux history captured before live logging |
| `NNNNNN.txt` | Normalized live text segment |
| `NNNNNN.ansi` | Raw live terminal output segment |
| `*.gz` | Closed segment compressed with gzip |
| `snapshot-*.txt` | Plain on-demand tmux history snapshot |
| `snapshot-*.ansi` | Escape-preserving on-demand snapshot |

The raw stream is not guaranteed to replay as an identical screen without the original terminal dimensions and state. It is preserved as the closest available byte-level pane-output record.

## Event log

`events.jsonl` is newline-delimited JSON. Events include start, stop, conflicts, errors, snapshots, clear operations, prune results, watchdog activity, install, and uninstall. The file is operational metadata and may contain pane identifiers and filesystem paths.

## Compatibility policy

Readers should ignore unknown JSON fields. A future incompatible layout will increment `schema_version`; migration tooling should preserve original files until conversion succeeds.
