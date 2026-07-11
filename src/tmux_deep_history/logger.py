"""Streaming pane logger with plain-text normalization and segment rotation."""

from __future__ import annotations

import contextlib
import gzip
import os
import signal
import sys
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any, BinaryIO

from .normalizer import TranscriptNormalizer
from .util import atomic_write_json, ensure_private_dir, ensure_private_file, iso_utc, read_json


class StreamLogger:
    def __init__(
        self,
        run_dir: Path,
        pane_id: str,
        *,
        segment_bytes: int,
        compress: bool,
        input_stream: BinaryIO | None = None,
        mirror_output: Path | None = None,
    ) -> None:
        self.run_dir = ensure_private_dir(run_dir)
        self.pane_id = pane_id
        self.segment_bytes = max(1024 * 1024, segment_bytes)
        self.compress = compress
        self.input_stream = input_stream or sys.stdin.buffer
        self.mirror_output = mirror_output.expanduser().resolve() if mirror_output else None
        self.normalizer = TranscriptNormalizer()
        self.stop_event = threading.Event()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="deep-history-compress")
        self.compression_jobs: list[Future[None]] = []
        self.raw_handle: BinaryIO | None = None
        self.clean_handle: BinaryIO | None = None
        self.mirror_handle: BinaryIO | None = None
        self.segment_index = self._next_segment_index()
        self.segment_raw_bytes = 0
        self.total_raw_bytes = 0
        self.total_clean_bytes = 0
        self.mirror_bytes = 0
        self.metadata_path = self.run_dir / "metadata.json"
        self.metadata = read_json(self.metadata_path)

    def _next_segment_index(self) -> int:
        highest = -1
        for path in self.run_dir.glob("[0-9][0-9][0-9][0-9][0-9][0-9].*"):
            with contextlib.suppress(ValueError):
                highest = max(highest, int(path.name.split(".", 1)[0]))
        return highest + 1

    def _segment_paths(self) -> tuple[Path, Path]:
        prefix = f"{self.segment_index:06d}"
        return self.run_dir / f"{prefix}.ansi", self.run_dir / f"{prefix}.txt"

    def _open_segment(self) -> None:
        raw_path, clean_path = self._segment_paths()
        self.raw_handle = raw_path.open("ab", buffering=0)
        self.clean_handle = clean_path.open("ab", buffering=0)
        ensure_private_file(raw_path)
        ensure_private_file(clean_path)
        self.segment_raw_bytes = raw_path.stat().st_size
        segments = list(self.metadata.get("segments") or [])
        key = f"{self.segment_index:06d}"
        if key not in segments:
            segments.append(key)
        self.metadata.update(
            {
                "status": "active",
                "logger_pid": os.getpid(),
                "current_segment": self.segment_index,
                "segments": segments,
                "updated_at": iso_utc(),
            }
        )
        atomic_write_json(self.metadata_path, self.metadata)
        ready = self.run_dir / "logger.ready"
        ready.write_text(f"{os.getpid()}\n", encoding="utf-8")
        ensure_private_file(ready)

    def _open_mirror(self) -> None:
        if self.mirror_output is None:
            return
        ensure_private_dir(self.mirror_output.parent)
        self.mirror_handle = self.mirror_output.open("ab", buffering=0)
        ensure_private_file(self.mirror_output)
        self.metadata.update({"mirror_output": str(self.mirror_output), "mirror_bytes": 0})

    def _close_mirror(self) -> None:
        if self.mirror_handle is None:
            return
        with contextlib.suppress(OSError):
            self.mirror_handle.flush()
            os.fsync(self.mirror_handle.fileno())
            self.mirror_handle.close()
        self.mirror_handle = None

    @staticmethod
    def _compress_file(path: Path) -> None:
        if not path.exists() or path.suffix == ".gz":
            return
        temporary = path.with_name(f".{path.name}.gz.tmp")
        destination = path.with_suffix(path.suffix + ".gz")
        try:
            with path.open("rb") as source, gzip.open(temporary, "wb", compresslevel=6) as target:
                while chunk := source.read(1024 * 1024):
                    target.write(chunk)
            os.chmod(temporary, 0o600)
            os.replace(temporary, destination)
            path.unlink()
        finally:
            with contextlib.suppress(FileNotFoundError):
                temporary.unlink()

    def _schedule_compression(self, paths: tuple[Path, Path]) -> None:
        if not self.compress:
            return

        def compress_pair() -> None:
            for path in paths:
                self._compress_file(path)

        self.compression_jobs.append(self.executor.submit(compress_pair))

    def _close_segment(self, *, compress_after: bool, finish_line: bool = False) -> tuple[Path, Path]:
        raw_path, clean_path = self._segment_paths()
        if finish_line and self.clean_handle is not None:
            clean_tail = self.normalizer.finish()
            if clean_tail:
                self.clean_handle.write(clean_tail)
                self.total_clean_bytes += len(clean_tail)
        for handle in (self.raw_handle, self.clean_handle):
            if handle is not None:
                with contextlib.suppress(OSError):
                    handle.flush()
                    os.fsync(handle.fileno())
                    handle.close()
        self.raw_handle = None
        self.clean_handle = None
        if compress_after:
            self._schedule_compression((raw_path, clean_path))
        return raw_path, clean_path

    def _rotate(self) -> None:
        self._close_segment(compress_after=True)
        self.segment_index += 1
        self._open_segment()

    def _update_progress(self) -> None:
        self.metadata.update(
            {
                "status": "active",
                "logger_pid": os.getpid(),
                "current_segment": self.segment_index,
                "raw_bytes": self.total_raw_bytes,
                "clean_bytes": self.total_clean_bytes,
                "mirror_bytes": self.mirror_bytes,
                "updated_at": iso_utc(),
            }
        )
        atomic_write_json(self.metadata_path, self.metadata)

    def _handle_signal(self, signum: int, _frame: Any) -> None:
        self.metadata["stop_signal"] = signum
        self.stop_event.set()

    def _read_chunk(self) -> bytes:
        # BufferedReader.read(size) may wait for the entire requested size on a
        # pipe. read1() returns bytes already available from one underlying read,
        # which keeps live pane output flowing to disk instead of delaying it
        # until the pipe closes. BytesIO and other test/file streams fall back to
        # the ordinary BinaryIO API.
        read1 = getattr(self.input_stream, "read1", None)
        if callable(read1):
            return read1(64 * 1024)
        return self.input_stream.read(64 * 1024)

    def run(self) -> int:
        for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            with contextlib.suppress(ValueError):
                signal.signal(signum, self._handle_signal)
        last_metadata_update = 0.0
        try:
            self._open_mirror()
            self._open_segment()
            while not self.stop_event.is_set():
                chunk = self._read_chunk()
                if not chunk:
                    break
                assert self.raw_handle is not None and self.clean_handle is not None
                self.raw_handle.write(chunk)
                if self.mirror_handle is not None:
                    self.mirror_handle.write(chunk)
                    self.mirror_bytes += len(chunk)
                self.segment_raw_bytes += len(chunk)
                self.total_raw_bytes += len(chunk)
                clean = self.normalizer.feed(chunk)
                if clean:
                    self.clean_handle.write(clean)
                    self.total_clean_bytes += len(clean)
                now = time.monotonic()
                if now - last_metadata_update >= 2.0:
                    self._update_progress()
                    last_metadata_update = now
                if self.segment_raw_bytes >= self.segment_bytes:
                    self._rotate()
            self._close_segment(compress_after=False, finish_line=True)
            self._close_mirror()
            # Keep the newest segment uncompressed so live tailing and recovery do
            # not race a final rename. Older rotated segments are compressed.
            for job in self.compression_jobs:
                job.result()
            self.metadata.update(
                {
                    "status": "closed",
                    "ended_at": iso_utc(),
                    "logger_pid": os.getpid(),
                    "raw_bytes": self.total_raw_bytes,
                    "clean_bytes": self.total_clean_bytes,
                    "mirror_bytes": self.mirror_bytes,
                    "updated_at": iso_utc(),
                }
            )
            atomic_write_json(self.metadata_path, self.metadata)
            return 0
        except BrokenPipeError:
            return 0
        except Exception as exc:
            self.metadata.update(
                {
                    "status": "error",
                    "ended_at": iso_utc(),
                    "logger_pid": os.getpid(),
                    "error": f"{type(exc).__name__}: {exc}",
                    "updated_at": iso_utc(),
                }
            )
            with contextlib.suppress(Exception):
                atomic_write_json(self.metadata_path, self.metadata)
            print(f"tmux-deep-history logger error for {self.pane_id}: {exc}", file=sys.stderr)
            return 1
        finally:
            for handle in (self.raw_handle, self.clean_handle, self.mirror_handle):
                if handle is not None:
                    with contextlib.suppress(OSError):
                        handle.close()
            self.raw_handle = None
            self.clean_handle = None
            self.mirror_handle = None
            self.executor.shutdown(wait=True, cancel_futures=False)
            with contextlib.suppress(FileNotFoundError):
                (self.run_dir / "logger.ready").unlink()
