"""Disk storage layout, transcript assembly, and retention."""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import shutil
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Iterator

from .config import Config
from .tmux import PaneInfo, Tmux
from .util import (
    atomic_write_json,
    compact_utc,
    ensure_private_dir,
    ensure_private_file,
    iso_utc,
    open_binary_maybe_gzip,
    pid_alive,
    read_json,
    safe_rmtree,
    tree_size,
    utc_now,
)
from .version import __version__


@dataclass(slots=True)
class RunRecord:
    path: Path
    metadata: dict[str, Any]
    size: int
    mtime: float
    active: bool


@dataclass(slots=True)
class PruneResult:
    deleted_runs: int = 0
    deleted_bytes: int = 0
    remaining_runs: int = 0
    remaining_bytes: int = 0


class Storage:
    def __init__(self, tmux: Tmux, config: Config) -> None:
        self.tmux = tmux
        self.config = config
        self.root = ensure_private_dir(config.state_dir)
        pid, started, socket = tmux.server_identity()
        identity = f"{pid}\0{started}\0{socket}".encode("utf-8", errors="replace")
        digest = hashlib.sha256(identity).hexdigest()[:16]
        self.server_key = f"{started or 'unknown'}-{pid or 'unknown'}-{digest}"
        # Create each level explicitly. pathlib applies the requested mode only
        # to the leaf when parents=True, which otherwise leaves "servers" at a
        # potentially world-readable 0755 under a typical umask.
        self.servers_dir = ensure_private_dir(self.root / "servers")
        self.server_dir = ensure_private_dir(self.servers_dir / self.server_key)
        self.panes_dir = ensure_private_dir(self.server_dir / "panes")
        self.temp_dir = ensure_private_dir(self.server_dir / "tmp")
        self.events_file = self.server_dir / "events.jsonl"
        server_metadata = self.server_dir / "server.json"
        if not server_metadata.exists():
            atomic_write_json(
                server_metadata,
                {
                    "schema_version": 1,
                    "plugin_version": __version__,
                    "server_key": self.server_key,
                    "tmux_pid": pid,
                    "tmux_start_time": started,
                    "tmux_socket_path": socket,
                    "tmux_version": tmux.version(),
                    "created_at": iso_utc(),
                },
            )

    @staticmethod
    def pane_component(pane_id: str) -> str:
        stripped = pane_id.lstrip("%")
        return stripped if stripped.isdigit() else hashlib.sha256(pane_id.encode()).hexdigest()[:16]

    def pane_dir(self, pane_id: str) -> Path:
        return ensure_private_dir(self.panes_dir / self.pane_component(pane_id))

    def pane_runs_dir(self, pane_id: str) -> Path:
        return ensure_private_dir(self.pane_dir(pane_id) / "runs")

    def pane_lock(self, pane_id: str) -> Path:
        return self.pane_dir(pane_id) / ".operation.lock"

    def create_run(self, pane: PaneInfo, *, kind: str = "stream") -> Path:
        run_id = f"{compact_utc()}-{uuid.uuid4().hex[:10]}"
        run_dir = ensure_private_dir(self.pane_runs_dir(pane.pane_id) / run_id)
        metadata = {
            "schema_version": 1,
            "plugin_version": __version__,
            "kind": kind,
            "run_id": run_id,
            "status": "starting" if kind == "stream" else "closed",
            "created_at": iso_utc(),
            "started_at": iso_utc(),
            "ended_at": None if kind == "stream" else iso_utc(),
            "server_key": self.server_key,
            "tmux_version": self.tmux.version(),
            "pane": {
                "id": pane.pane_id,
                "pid": pane.pane_pid,
                "index": pane.pane_index,
                "title": pane.title,
                "current_command": pane.current_command,
                "current_path": pane.current_path,
            },
            "window": {"id": pane.window_id, "index": pane.window_index, "name": pane.window_name},
            "session": {"id": pane.session_id, "name": pane.session_name},
            "history_at_start": {
                "lines": pane.history_size,
                "limit": pane.history_limit,
                "bytes": pane.history_bytes,
            },
            "logger_pid": None,
            "segments": [],
            "raw_bytes": 0,
            "clean_bytes": 0,
        }
        atomic_write_json(run_dir / "metadata.json", metadata)
        return run_dir

    def write_bootstrap(self, run_dir: Path, plain: bytes, ansi: bytes) -> None:
        for name, data in (("bootstrap.txt", plain), ("bootstrap.ansi", ansi)):
            path = run_dir / name
            with path.open("wb") as handle:
                handle.write(data)
                if data and not data.endswith(b"\n"):
                    handle.write(b"\n")
            ensure_private_file(path)

    def update_metadata(self, run_dir: Path, **updates: Any) -> dict[str, Any]:
        path = run_dir / "metadata.json"
        metadata = read_json(path)
        metadata.update(updates)
        metadata["updated_at"] = iso_utc()
        atomic_write_json(path, metadata)
        return metadata

    def run_metadata(self, run_dir: Path) -> dict[str, Any]:
        return read_json(run_dir / "metadata.json")

    def current_run(self, pane_id: str) -> Path | None:
        candidate = self.tmux.show_pane_option(pane_id, "@deep-history-run-dir")
        if not candidate:
            return None
        path = Path(candidate)
        try:
            resolved = path.resolve()
            if self.root.resolve() not in resolved.parents:
                return None
        except OSError:
            return None
        return resolved if resolved.exists() else None

    def iter_runs(self, pane_id: str | None = None, *, all_servers: bool = False) -> Iterator[RunRecord]:
        if all_servers:
            roots = list(self.servers_dir.glob("*/panes/*/runs/*"))
        elif pane_id:
            roots = list(self.pane_runs_dir(pane_id).glob("*"))
        else:
            roots = list(self.panes_dir.glob("*/runs/*"))
        for run_dir in sorted((path for path in roots if path.is_dir()), key=lambda item: item.name):
            metadata = self.run_metadata(run_dir)
            if not metadata:
                continue
            if pane_id and metadata.get("pane", {}).get("id") != pane_id:
                continue
            logger_pid = metadata.get("logger_pid")
            active = metadata.get("status") in {"starting", "active", "closing"} and pid_alive(logger_pid)
            if metadata.get("status") in {"starting", "active", "closing"} and not active:
                metadata["status"] = "stale"
                metadata["ended_at"] = metadata.get("ended_at") or iso_utc()
                atomic_write_json(run_dir / "metadata.json", metadata)
            with contextlib.suppress(OSError):
                stat = run_dir.stat()
                yield RunRecord(run_dir, metadata, tree_size(run_dir), stat.st_mtime, active)

    @staticmethod
    def _transcript_candidates(run_dir: Path, mode: str) -> list[Path]:
        extension = "txt" if mode == "clean" else "ansi"
        candidates: list[Path] = []
        for base in (run_dir / f"bootstrap.{extension}", run_dir / f"bootstrap.{extension}.gz"):
            if base.exists():
                candidates.append(base)
                break
        segments: dict[str, Path] = {}
        segment_name = re.compile(rf"^(\d{{6}})\.{re.escape(extension)}(?:\.gz)?$")
        for path in run_dir.iterdir():
            match = segment_name.fullmatch(path.name)
            if match is None or not path.is_file():
                continue
            key = match.group(1)
            current = segments.get(key)
            if current is None or (current.suffix != ".gz" and path.suffix == ".gz"):
                segments[key] = path
        candidates.extend(segments[key] for key in sorted(segments))
        candidates.extend(sorted(run_dir.glob(f"snapshot-*.{extension}")))
        return candidates

    def transcript_files(self, run_dir: Path, mode: str = "clean") -> list[Path]:
        if mode not in {"clean", "raw"}:
            raise ValueError(f"unknown transcript mode: {mode}")
        return self._transcript_candidates(run_dir, mode)

    def combine_runs(
        self, runs: Iterable[RunRecord | Path], mode: str = "clean", *, separators: bool = True
    ) -> Path:
        fd, name = tempfile.mkstemp(prefix="view-", suffix=f".{mode}.log", dir=self.temp_dir)
        output_path = Path(name)
        try:
            with os.fdopen(fd, "wb") as output:
                os.chmod(output_path, 0o600)
                for item in runs:
                    run_dir = item.path if isinstance(item, RunRecord) else item
                    metadata = self.run_metadata(run_dir)
                    if separators:
                        pane = metadata.get("pane", {})
                        session = metadata.get("session", {})
                        window = metadata.get("window", {})
                        heading = (
                            f"\n===== {session.get('name', '?')}:{window.get('index', '?')}."
                            f"{pane.get('index', '?')} {pane.get('id', '?')} — "
                            f"{metadata.get('started_at', metadata.get('created_at', '?'))} =====\n"
                        )
                        output.write(heading.encode("utf-8", errors="replace"))
                    for source_path in self.transcript_files(run_dir, mode):
                        with open_binary_maybe_gzip(source_path) as source:
                            shutil.copyfileobj(source, output, length=1024 * 1024)
                        output.write(b"\n")
            return output_path
        except Exception:
            with contextlib.suppress(FileNotFoundError):
                output_path.unlink()
            raise

    def snapshot(self, pane: PaneInfo, plain: bytes, ansi: bytes) -> Path:
        run_dir = self.create_run(pane, kind="snapshot")
        stamp = compact_utc()
        for extension, data in (("txt", plain), ("ansi", ansi)):
            path = run_dir / f"snapshot-{stamp}.{extension}"
            with path.open("wb") as handle:
                handle.write(data)
                if data and not data.endswith(b"\n"):
                    handle.write(b"\n")
            ensure_private_file(path)
        self.update_metadata(run_dir, status="closed", ended_at=iso_utc())
        return run_dir

    def prune(self) -> PruneResult:
        now = utc_now().timestamp()
        records = list(self.iter_runs(all_servers=True))
        result = PruneResult()
        deleted: set[Path] = set()

        def remove(record: RunRecord) -> None:
            if record.active or record.path in deleted:
                return
            safe_rmtree(record.path, self.root)
            deleted.add(record.path)
            result.deleted_runs += 1
            result.deleted_bytes += record.size

        if self.config.retention_days > 0:
            cutoff = now - self.config.retention_days * 86400
            for record in records:
                if record.mtime < cutoff:
                    remove(record)

        remaining = [record for record in records if record.path not in deleted]
        if self.config.retention_runs > 0:
            inactive = sorted(
                (record for record in remaining if not record.active), key=lambda record: record.mtime
            )
            excess = max(0, len(remaining) - self.config.retention_runs)
            for record in inactive[:excess]:
                remove(record)

        remaining = [record for record in records if record.path not in deleted]
        if self.config.retention_bytes > 0:
            total = sum(record.size for record in remaining)
            for record in sorted(
                (record for record in remaining if not record.active), key=lambda record: record.mtime
            ):
                if total <= self.config.retention_bytes:
                    break
                remove(record)
                total -= record.size

        final_records = [record for record in records if record.path not in deleted]
        result.remaining_runs = len(final_records)
        result.remaining_bytes = sum(record.size for record in final_records)
        return result

    def cleanup_temp(self, older_than_seconds: int = 86400) -> int:
        cutoff = utc_now().timestamp() - older_than_seconds
        deleted = 0
        temp_roots = list(self.servers_dir.glob("*/tmp"))
        if self.temp_dir not in temp_roots:
            temp_roots.append(self.temp_dir)
        for temp_root in temp_roots:
            for path in temp_root.glob("*"):
                try:
                    if path.stat().st_mtime < cutoff:
                        shutil.rmtree(path) if path.is_dir() else path.unlink()
                        deleted += 1
                except OSError:
                    continue
        return deleted
