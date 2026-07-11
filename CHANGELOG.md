# Changelog

All notable changes to this project will be documented in this file. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and releases use [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] - 2026-07-11

### Added

- Automatic recording for existing and newly created tmux panes.
- Bootstrap capture of scrollback already retained by tmux.
- Raw terminal-stream and normalized searchable transcript formats.
- Segment rotation, compression, retention by age/count/bytes, and private storage.
- Popup browsing, older-than-RAM positioning, search, live tail, export, and snapshots.
- Guarded archive-and-clear operation for reducing live tmux history.
- Optional byte watchdog with low-disk protection.
- Pipe conflict detection and explicit takeover control.
- Status, JSON status, diagnostics, event logging, and status-line integration.
- Unit tests, tmux integration smoke test, continuous integration, CodeQL, release automation, and public-repository documentation.
- Optional private raw-stream mirroring for single-owner integration with external log viewers.

### Fixed

- Stream pane output as soon as bytes are available instead of buffering until 64 KiB or pipe closure.
- Require logger readiness during startup and close a failed pane pipe cleanly.
- Keep every storage-directory layer private and ignore incomplete compression artifacts when reading transcripts.
- Preserve existing output directories during release verification instead of recursively deleting them.
- Wait for logger shutdown in the tmux smoke test so cleanup cannot race final metadata writes.
- Avoid replacing `OWNER` text embedded in shell variable names when configuring repository links.
- Update GitHub Actions to their supported Node 24-based major versions.

[Unreleased]: https://github.com/waskosky/tmux-deep-history/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/waskosky/tmux-deep-history/releases/tag/v0.1.0
