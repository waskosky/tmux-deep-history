"""High-level tmux-deep-history operations."""

from __future__ import annotations

import contextlib
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections import deque
from pathlib import Path
from typing import Any

from .config import Config
from .search import SearchResult, search_runs
from .storage import PruneResult, RunRecord, Storage
from .tmux import PaneInfo, Tmux, TmuxError
from .util import (
    advisory_lock,
    append_json_line,
    command_exists,
    disk_free,
    ensure_private_file,
    human_bytes,
    iso_utc,
    open_binary_maybe_gzip,
    open_text_maybe_gzip,
    parse_bool,
    pid_alive,
    read_json,
    tree_size,
)
from .version import __version__


class DeepHistory:
    PANE_OPTIONS = (
        "@deep-history-owned",
        "@deep-history-run-dir",
        "@deep-history-started-at",
        "@deep-history-status",
        "@deep-history-last-error",
    )

    HOOKS = (
        "after-new-window[900]",
        "after-split-window[900]",
        "after-select-pane[900]",
        "after-select-window[900]",
        "session-created[900]",
        "client-attached[900]",
    )

    def __init__(self, tmux: Tmux, config: Config, plugin_root: Path) -> None:
        self.tmux = tmux
        self.config = config
        self.plugin_root = plugin_root.resolve()
        self.cli_path = self.plugin_root / "bin" / "tmux-deep-history"
        self.storage = Storage(tmux, config)

    def _notify(self, message: str, target: str | None = None, *, force: bool = False) -> None:
        if force or not self.config.quiet:
            self.tmux.message(f"deep-history: {message}", target=target)

    def _event(self, event: str, **payload: Any) -> None:
        append_json_line(
            self.storage.events_file,
            {"timestamp": iso_utc(), "event": event, **payload},
        )

    def _resolve_pane(self, target: str | None) -> PaneInfo:
        return self.tmux.pane_info(target)

    def _logger_shell_command(self, pane_id: str, run_dir: Path, mirror_output: Path | None = None) -> str:
        arguments = [
            str(self.cli_path),
            "logger",
            "--run-dir",
            str(run_dir),
            "--pane-id",
            pane_id,
            "--segment-bytes",
            str(self.config.segment_bytes),
        ]
        arguments.append("--compress" if self.config.compress else "--no-compress")
        if mirror_output is not None:
            arguments.extend(["--mirror-output", str(mirror_output)])
        return shlex.join(arguments)

    def start(
        self,
        target: str | None = None,
        *,
        force: bool = False,
        notify: bool = False,
        capture_existing: bool | None = None,
        mirror_output: Path | None = None,
    ) -> Path | None:
        pane = self._resolve_pane(target)
        capture = self.config.capture_existing if capture_existing is None else capture_existing
        mirror = mirror_output.expanduser().resolve() if mirror_output is not None else None
        with advisory_lock(self.storage.pane_lock(pane.pane_id)):
            pane = self._resolve_pane(pane.pane_id)
            owned = parse_bool(self.tmux.show_pane_option(pane.pane_id, "@deep-history-owned"), False)
            current_run = self.storage.current_run(pane.pane_id)
            if pane.pane_pipe and owned and current_run:
                if mirror is not None:
                    current_mirror = self.storage.run_metadata(current_run).get("mirror_output")
                    if current_mirror != str(mirror):
                        raise RuntimeError(
                            f"{pane.pane_id} is already logging without the requested mirror output"
                        )
                self._notify(f"already logging {pane.pane_id}", pane.pane_id, force=notify)
                return current_run
            if pane.pane_pipe and not owned and not (force or self.config.allow_pipe_takeover):
                message = "pane already has a pipe; refusing to replace it"
                self.tmux.set_pane_option(pane.pane_id, "@deep-history-status", "!")
                self.tmux.set_pane_option(pane.pane_id, "@deep-history-last-error", message)
                self._notify(f"{pane.pane_id}: {message}", pane.pane_id, force=True)
                self._event("pipe-conflict", pane_id=pane.pane_id)
                return None
            if pane.pane_pipe:
                self.tmux.stop_pipe(pane.pane_id)

            run_dir = self.storage.create_run(pane)
            try:
                if capture:
                    plain = self.tmux.capture(pane.pane_id, ansi=False)
                    ansi = self.tmux.capture(pane.pane_id, ansi=True)
                    self.storage.write_bootstrap(run_dir, plain, ansi)
                self.tmux.set_pane_option(pane.pane_id, "@deep-history-owned", "1")
                self.tmux.set_pane_option(pane.pane_id, "@deep-history-run-dir", str(run_dir))
                self.tmux.set_pane_option(pane.pane_id, "@deep-history-started-at", iso_utc())
                self.tmux.set_pane_option(pane.pane_id, "@deep-history-status", "H")
                self.tmux.unset_pane_option(pane.pane_id, "@deep-history-last-error")
                self.tmux.start_pipe(
                    pane.pane_id,
                    self._logger_shell_command(pane.pane_id, run_dir, mirror),
                    only_if_none=True,
                )
                ready = run_dir / "logger.ready"
                deadline = time.monotonic() + 1.5
                while time.monotonic() < deadline and not ready.exists():
                    if self.tmux.display("#{pane_pipe}", pane.pane_id, check=False) != "1":
                        break
                    time.sleep(0.05)
                if self.tmux.display("#{pane_pipe}", pane.pane_id, check=False) != "1":
                    raise RuntimeError("tmux did not open the pane output pipe")
                if not ready.exists():
                    raise RuntimeError("pane logger did not signal readiness")
            except Exception as exc:
                self.tmux.stop_pipe(pane.pane_id)
                self.storage.update_metadata(run_dir, status="error", ended_at=iso_utc(), error=str(exc))
                for option in self.PANE_OPTIONS:
                    self.tmux.unset_pane_option(pane.pane_id, option)
                self.tmux.set_pane_option(pane.pane_id, "@deep-history-status", "!")
                self.tmux.set_pane_option(pane.pane_id, "@deep-history-last-error", str(exc))
                self._event("start-error", pane_id=pane.pane_id, error=str(exc))
                raise

            self._event("start", pane_id=pane.pane_id, run_dir=str(run_dir))
            self._notify(f"logging started for {pane.pane_id}", pane.pane_id, force=notify)
            return run_dir

    def stop(self, target: str | None = None, *, notify: bool = False) -> bool:
        pane = self._resolve_pane(target)
        with advisory_lock(self.storage.pane_lock(pane.pane_id)):
            owned = parse_bool(self.tmux.show_pane_option(pane.pane_id, "@deep-history-owned"), False)
            if not owned:
                self._notify(f"{pane.pane_id} is not managed by deep-history", pane.pane_id, force=notify)
                return False
            self.tmux.stop_pipe(pane.pane_id)
            run_dir = self.storage.current_run(pane.pane_id)
            if run_dir:
                metadata = self.storage.run_metadata(run_dir)
                if metadata.get("status") in {"starting", "active"}:
                    self.storage.update_metadata(run_dir, status="closing")
            for option in self.PANE_OPTIONS:
                self.tmux.unset_pane_option(pane.pane_id, option)
            self._event("stop", pane_id=pane.pane_id, run_dir=str(run_dir) if run_dir else None)
            self._notify(f"logging stopped for {pane.pane_id}", pane.pane_id, force=notify)
            return True

    def toggle(self, target: str | None = None, *, notify: bool = True) -> Path | None:
        pane = self._resolve_pane(target)
        owned = parse_bool(self.tmux.show_pane_option(pane.pane_id, "@deep-history-owned"), False)
        if pane.pane_pipe and owned:
            self.stop(pane.pane_id, notify=notify)
            return None
        return self.start(pane.pane_id, notify=notify)

    def start_all(self, target: str | None = None) -> tuple[int, int]:
        panes = self.tmux.list_panes(target, all_panes=target is None)
        started = 0
        conflicts = 0
        for pane in panes:
            try:
                if self.start(pane) is not None:
                    started += 1
                else:
                    conflicts += 1
            except (TmuxError, OSError, RuntimeError):
                conflicts += 1
        return started, conflicts

    def snapshot(self, target: str | None = None, *, notify: bool = False) -> Path:
        pane = self._resolve_pane(target)
        plain = self.tmux.capture(pane.pane_id, ansi=False)
        ansi = self.tmux.capture(pane.pane_id, ansi=True)
        run_dir = self.storage.snapshot(pane, plain, ansi)
        self._event("snapshot", pane_id=pane.pane_id, run_dir=str(run_dir))
        self._notify(f"snapshot saved for {pane.pane_id}", pane.pane_id, force=notify)
        return run_dir

    def archive_and_clear(self, target: str | None = None, *, notify: bool = True) -> Path:
        pane = self._resolve_pane(target)
        if not parse_bool(self.tmux.show_pane_option(pane.pane_id, "@deep-history-owned"), False):
            self.start(pane.pane_id, notify=False)
        snapshot = self.snapshot(pane.pane_id)
        self.tmux.clear_history(pane.pane_id)
        self._event(
            "clear-history",
            pane_id=pane.pane_id,
            archived_lines=pane.history_size,
            archived_bytes=pane.history_bytes,
            snapshot=str(snapshot),
        )
        self._notify(
            f"archived and cleared {pane.history_size} lines ({human_bytes(pane.history_bytes)}) from {pane.pane_id}",
            pane.pane_id,
            force=notify,
        )
        return snapshot

    def _popup_shell(self, *arguments: str) -> str:
        return shlex.join([str(self.cli_path), *arguments])

    def _popup_tmux_command(self, _title: str, *arguments: str) -> str:
        # display-popup gained title support after tmux 3.2. Keep generated
        # commands compatible with the documented minimum tmux version.
        shell_command = self._popup_shell(*arguments)
        return " ".join(
            [
                "display-popup",
                "-E",
                "-w",
                shlex.quote(self.config.popup_width),
                "-h",
                shlex.quote(self.config.popup_height),
                "-d",
                shlex.quote("#{pane_current_path}"),
                shlex.quote(shell_command),
            ]
        )

    def _run_shell_tmux_command(self, *arguments: str) -> str:
        return f"run-shell -b {shlex.quote(self._popup_shell(*arguments))}"

    def install(self) -> None:
        self.tmux.set_global_option("@deep-history-root", str(self.plugin_root))
        self.tmux.set_global_option(
            "@deep-history-status-format",
            "#{?#{==:#{@deep-history-owned},1},#[fg=green]H#[default],#{?#{==:#{@deep-history-status},!},#[fg=red]!#[default],}}",
        )
        if self.config.set_history_limit:
            self.tmux.run("set-option", "-gq", "history-limit", str(self.config.history_limit))

        pane_format = "#{pane_id}"
        browse = self._popup_tmux_command("Deep history — #{pane_id}", "view", "--target", pane_format)
        older = self._popup_tmux_command(
            "Older than tmux RAM — #{pane_id}", "view", "--target", pane_format, "--older"
        )
        search_pane = self._popup_tmux_command(
            "Search pane history — #{pane_id}", "search", "--target", pane_format
        )
        search_all = self._popup_tmux_command("Search all deep history", "search", "--all")
        tail = self._popup_tmux_command("Live transcript — #{pane_id}", "tail", "--target", pane_format)
        status = self._popup_tmux_command("Deep history status", "status")
        doctor = self._popup_tmux_command("Deep history doctor", "doctor")
        export = self._popup_tmux_command(
            "Export deep history — #{pane_id}", "export", "--target", pane_format
        )
        toggle = self._run_shell_tmux_command("toggle", "--target", pane_format, "--notify")
        snapshot = self._run_shell_tmux_command("snapshot", "--target", pane_format, "--notify")
        clear = (
            "confirm-before -p "
            + shlex.quote("Archive and clear tmux RAM history for #{pane_id}? (y/n)")
            + " "
            + shlex.quote(self._run_shell_tmux_command("archive-clear", "--target", pane_format, "--notify"))
        )
        prune = self._run_shell_tmux_command("prune", "--notify")

        self.tmux.bind(
            "-N",
            "Open tmux deep-history menu",
            self.config.menu_key,
            "display-menu",
            "-T",
            "Deep History — #{pane_id}",
            "Browse complete history",
            "b",
            browse,
            "Browse older than tmux RAM",
            "o",
            older,
            "Search this pane",
            "/",
            search_pane,
            "Search every recorded pane",
            "a",
            search_all,
            "Tail live transcript",
            "t",
            tail,
            "Toggle logging",
            "l",
            toggle,
            "Save snapshot",
            "s",
            snapshot,
            "Archive + clear RAM history",
            "c",
            clear,
            "Export transcript",
            "e",
            export,
            "Status",
            "i",
            status,
            "Doctor",
            "d",
            doctor,
            "Prune old logs",
            "p",
            prune,
        )

        popup_arguments = [
            "display-popup",
            "-E",
            "-w",
            self.config.popup_width,
            "-h",
            self.config.popup_height,
            "-d",
            "#{pane_current_path}",
            self._popup_shell("view", "--target", pane_format, "--older"),
        ]
        for table in ("copy-mode", "copy-mode-vi"):
            self.tmux.bind(
                "-N",
                "Open disk-backed history older than tmux RAM",
                "-T",
                table,
                self.config.copy_mode_key,
                *popup_arguments,
            )
            if self.config.seamless_pageup:
                self.tmux.bind(
                    "-T",
                    table,
                    "PPage",
                    "if-shell",
                    "-F",
                    "#{==:#{scroll_position},#{history_size}}",
                    self._popup_tmux_command(
                        "Older than tmux RAM — #{pane_id}", "view", "--target", pane_format, "--older"
                    ),
                    "send-keys -X page-up",
                )

        hook_shell = self._popup_shell("hook")
        for hook in self.HOOKS:
            self.tmux.set_hook(hook, f"run-shell -b {shlex.quote(hook_shell)}")

        self.storage.cleanup_temp()
        if self.config.auto_start:
            self.start_all()
        if self.config.max_pane_bytes > 0:
            self.start_watchdog()
        self._event("install", version=__version__)
        self._notify(f"loaded v{__version__}")

    def uninstall(self, *, stop_logging: bool = False) -> None:
        self.tmux.unbind(self.config.menu_key)
        for table in ("copy-mode", "copy-mode-vi"):
            self.tmux.unbind("-T", table, self.config.copy_mode_key)
            if self.config.seamless_pageup:
                self.tmux.bind("-T", table, "PPage", "send-keys", "-X", "page-up")
        for hook in self.HOOKS:
            self.tmux.unset_hook(hook)
        self.stop_watchdog()
        if stop_logging:
            for pane in self.tmux.list_panes(all_panes=True):
                with contextlib.suppress(Exception):
                    self.stop(pane)
        self.tmux.unset_global_option("@deep-history-root")
        self.tmux.unset_global_option("@deep-history-status-format")
        self._event("uninstall")

    def hook(self) -> tuple[int, int]:
        if not self.config.auto_start:
            return 0, 0
        return self.start_all()

    def _pane_runs(self, pane_id: str, *, all_servers: bool = False) -> list[RunRecord]:
        records = list(self.storage.iter_runs(pane_id, all_servers=all_servers))
        return sorted(records, key=lambda record: (record.mtime, record.path.name))

    def _pager_command(self, *, line: int | None = None, end: bool = False, raw: bool = False) -> list[str]:
        try:
            command = shlex.split(self.config.pager)
        except ValueError:
            command = []
        if not command or not command_exists(command[0]):
            if command_exists("less"):
                command = ["less", "-R", "-N"]
            elif command_exists("more"):
                command = ["more"]
            else:
                command = ["cat"]
        program = Path(command[0]).name
        if program == "less":
            if raw and "-R" not in command and "-r" not in command:
                command.append("-R")
            if end:
                command.append("+G")
            elif line is not None:
                command.append(f"+{max(1, line)}g")
        return command

    def _page(self, path: Path, *, line: int | None = None, end: bool = False, raw: bool = False) -> int:
        command = [*self._pager_command(line=line, end=end, raw=raw), str(path)]
        environment = dict(os.environ)
        environment["LESSHISTFILE"] = "-"
        environment["LESSSECURE"] = "1"
        try:
            return subprocess.run(command, check=False, env=environment).returncode
        finally:
            if path.parent == self.storage.temp_dir and path.name.startswith(("view-", "search-", "source-")):
                with contextlib.suppress(FileNotFoundError):
                    path.unlink()

    def view(
        self,
        target: str | None = None,
        *,
        mode: str = "clean",
        older: bool = False,
        newest: bool = False,
        all_servers: bool = False,
    ) -> int:
        pane = self._resolve_pane(target)
        runs = self._pane_runs(pane.pane_id, all_servers=all_servers)
        if not runs:
            print(f"No deep-history transcript exists for {pane.pane_id}.", file=sys.stderr)
            return 1
        combined = self.storage.combine_runs(runs, mode, separators=True)
        line = None
        if older:
            total_lines = 0
            with combined.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    total_lines += chunk.count(b"\n")
            line = max(1, total_lines - pane.history_size - max(1, pane.pane_height // 2))
        return self._page(combined, line=line, end=newest, raw=mode == "raw")

    def export(
        self,
        target: str | None = None,
        *,
        mode: str = "clean",
        output: Path | None = None,
        all_servers: bool = False,
    ) -> Path:
        pane = self._resolve_pane(target)
        runs = self._pane_runs(pane.pane_id, all_servers=all_servers)
        if not runs:
            raise RuntimeError(f"no transcript exists for {pane.pane_id}")
        combined = self.storage.combine_runs(runs, mode, separators=True)
        destination = output or Path.cwd() / f"tmux-deep-history-{pane.pane_id.lstrip('%')}.{mode}.log"
        destination = destination.expanduser().resolve()
        if destination.is_dir():
            raise ValueError(f"export destination is a directory: {destination}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(combined), destination)
        ensure_private_file(destination)
        return destination

    def _copy_source_to_temp(self, source: Path) -> Path:
        fd, name = tempfile.mkstemp(prefix="source-", suffix=".log", dir=self.storage.temp_dir)
        destination = Path(name)
        with os.fdopen(fd, "wb") as output, open_binary_maybe_gzip(source) as input_handle:
            os.chmod(destination, 0o600)
            shutil.copyfileobj(input_handle, output, length=1024 * 1024)
        return destination

    def _select_search_result(self, results: list[SearchResult]) -> SearchResult | None:
        if not results:
            return None
        if self.config.use_fzf and command_exists("fzf") and sys.stdin.isatty():
            rows = []
            for index, result in enumerate(results):
                text = result.text.replace("\t", "    ").replace("\r", "")
                rows.append(f"{index}\t{result.label}\t{result.source.name}:{result.line_number}\t{text}")
            completed = subprocess.run(
                [
                    "fzf",
                    "--ansi",
                    "--delimiter=\t",
                    "--with-nth=2..",
                    "--layout=reverse",
                    "--border",
                    "--prompt=deep-history> ",
                    "--header=Enter opens the source line; Esc closes",
                ],
                input="\n".join(rows),
                text=True,
                stdout=subprocess.PIPE,
                stderr=None,
                check=False,
            )
            if completed.returncode != 0 or not completed.stdout:
                return None
            try:
                index = int(completed.stdout.split("\t", 1)[0])
                return results[index]
            except (ValueError, IndexError):
                return None
        return None

    def search(
        self,
        target: str | None = None,
        *,
        query: str | None = None,
        all_panes: bool = False,
        all_servers: bool = False,
        regex: bool = False,
        case_sensitive: bool = False,
    ) -> int:
        if query is None:
            try:
                query = input("Search deep history: ").strip()
            except EOFError:
                return 1
        if not query:
            return 0
        if all_panes:
            runs = list(self.storage.iter_runs(None, all_servers=all_servers))
        else:
            pane = self._resolve_pane(target)
            runs = self._pane_runs(pane.pane_id, all_servers=all_servers)
        results = list(
            search_runs(
                self.storage,
                runs,
                query,
                regex=regex,
                ignore_case=not case_sensitive,
                limit=self.config.search_limit,
            )
        )
        if not results:
            print(f"No matches for {query!r}.")
            input("Press Enter to close...") if sys.stdin.isatty() else None
            return 1
        selected = self._select_search_result(results)
        if selected:
            source = self._copy_source_to_temp(selected.source)
            return self._page(source, line=selected.line_number)

        fd, name = tempfile.mkstemp(prefix="search-", suffix=".txt", dir=self.storage.temp_dir)
        path = Path(name)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            os.chmod(path, 0o600)
            handle.write(f"Deep history search: {query!r}\n")
            handle.write(f"Matches: {len(results)} (limit {self.config.search_limit})\n\n")
            for result in results:
                handle.write(f"{result.label}  {result.source.name}:{result.line_number}\n")
                handle.write(f"  {result.text}\n\n")
        return self._page(path)

    def tail(self, target: str | None = None, *, lines: int = 100) -> int:
        pane = self._resolve_pane(target)
        run_dir = self.storage.current_run(pane.pane_id)
        if run_dir is None:
            runs = self._pane_runs(pane.pane_id)
            run_dir = runs[-1].path if runs else None
        if run_dir is None:
            print(f"No transcript exists for {pane.pane_id}.", file=sys.stderr)
            return 1

        existing_lines: deque[str] = deque(maxlen=max(0, lines))
        for source in self.storage.transcript_files(run_dir, "clean"):
            with contextlib.suppress(OSError):
                with open_text_maybe_gzip(source) as handle:
                    existing_lines.extend(handle)
        for line in existing_lines:
            print(line, end="")
        sys.stdout.flush()

        offsets: dict[Path, int] = {}
        for source in run_dir.glob("[0-9][0-9][0-9][0-9][0-9][0-9].txt"):
            with contextlib.suppress(OSError):
                offsets[source] = source.stat().st_size
        while True:
            metadata = read_json(run_dir / "metadata.json")
            files = sorted(run_dir.glob("[0-9][0-9][0-9][0-9][0-9][0-9].txt"))
            had_data = False
            for source in files:
                offset = offsets.get(source, 0)
                try:
                    size = source.stat().st_size
                    if size < offset:
                        offset = 0
                    if size > offset:
                        with source.open("rb") as handle:
                            handle.seek(offset)
                            data = handle.read()
                            offset = handle.tell()
                        offsets[source] = offset
                        sys.stdout.buffer.write(data)
                        sys.stdout.flush()
                        had_data = True
                except OSError:
                    continue
            if metadata.get("status") not in {"starting", "active", "closing"}:
                # One final pass catches data flushed while the status changed.
                if not had_data:
                    return 0
            time.sleep(0.25)

    def status_rows(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for pane_id in self.tmux.list_panes(all_panes=True):
            with contextlib.suppress(TmuxError):
                pane = self.tmux.pane_info(pane_id)
                owned = parse_bool(self.tmux.show_pane_option(pane_id, "@deep-history-owned"), False)
                run_dir = self.storage.current_run(pane_id)
                pane_disk_bytes = tree_size(self.storage.pane_runs_dir(pane_id))
                rows.append(
                    {
                        "pane_id": pane_id,
                        "target": f"{pane.session_name}:{pane.window_index}.{pane.pane_index}",
                        "command": pane.current_command,
                        "logging": bool(owned and pane.pane_pipe),
                        "pipe_conflict": bool(pane.pane_pipe and not owned),
                        "history_lines": pane.history_size,
                        "history_limit": pane.history_limit,
                        "history_bytes": pane.history_bytes,
                        "run_bytes": pane_disk_bytes,
                        "run_dir": str(run_dir) if run_dir else "",
                    }
                )
        return rows

    def status(self, *, json_output: bool = False) -> int:
        rows = self.status_rows()
        if json_output:
            print(json.dumps({"server_rss_bytes": self.tmux.server_rss_bytes(), "panes": rows}, indent=2))
            return 0
        print(f"tmux-deep-history {__version__}")
        print(f"State: {self.config.state_dir}")
        print(f"tmux server RSS: {human_bytes(self.tmux.server_rss_bytes())}")
        print()
        header = (
            f"{'PANE':<7} {'TARGET':<24} {'LOG':<9} {'HISTORY':>19} {'RAM BYTES':>11} {'DISK':>10} COMMAND"
        )
        print(header)
        print("-" * len(header))
        for row in rows:
            state = "conflict" if row["pipe_conflict"] else ("on" if row["logging"] else "off")
            history = f"{row['history_lines']}/{row['history_limit']}"
            print(
                f"{row['pane_id']:<7} {row['target'][:24]:<24} {state:<9} {history:>19} "
                f"{human_bytes(row['history_bytes']):>11} {human_bytes(row['run_bytes']):>10} {row['command']}"
            )
        return 0

    def doctor(self) -> int:
        checks: list[tuple[str, bool, str]] = []
        checks.append(("tmux executable", self.tmux.version() != "unknown", self.tmux.version()))
        version_ok = self.tmux.version_tuple() >= (3, 2)
        checks.append(("tmux version >= 3.2", version_ok, self.tmux.version()))
        checks.append(("Python >= 3.10", sys.version_info >= (3, 10), sys.version.split()[0]))
        checks.append(
            (
                "plugin entrypoint",
                self.cli_path.is_file() and os.access(self.cli_path, os.X_OK),
                str(self.cli_path),
            )
        )
        checks.append(
            (
                "state directory",
                os.access(self.config.state_dir, os.R_OK | os.W_OK | os.X_OK),
                str(self.config.state_dir),
            )
        )
        mode = self.config.state_dir.stat().st_mode & 0o777
        checks.append(("state permissions are private", mode & 0o077 == 0, oct(mode)))
        checks.append(("pager", bool(self._pager_command()), " ".join(self._pager_command())))
        checks.append(("gzip support", True, "Python gzip module"))
        checks.append(("fzf (optional)", command_exists("fzf"), shutil.which("fzf") or "not installed"))
        free = disk_free(self.config.state_dir)
        checks.append(
            ("free disk above watchdog floor", free >= self.config.watchdog_min_free_bytes, human_bytes(free))
        )

        conflicts = [row for row in self.status_rows() if row["pipe_conflict"]]
        checks.append(
            (
                "no pane pipe conflicts",
                not conflicts,
                ", ".join(row["pane_id"] for row in conflicts) or "none",
            )
        )
        stale = [record for record in self.storage.iter_runs() if record.metadata.get("status") == "stale"]
        checks.append(("no stale active metadata", not stale, f"{len(stale)} stale runs"))

        failures = 0
        print(f"tmux-deep-history doctor {__version__}\n")
        for name, passed, detail in checks:
            marker = "OK" if passed else "WARN"
            print(f"[{marker:<4}] {name}: {detail}")
            if not passed and name != "fzf (optional)":
                failures += 1
        print("\nConfiguration")
        print(f"  history-limit: {self.config.history_limit}")
        print(f"  segment-size: {human_bytes(self.config.segment_bytes)}")
        print(
            f"  retention: {self.config.retention_days} days, {self.config.retention_runs} runs, {human_bytes(self.config.retention_bytes)}"
        )
        print(
            f"  watchdog pane limit: {human_bytes(self.config.max_pane_bytes) if self.config.max_pane_bytes else 'disabled'}"
        )
        print(
            "\nNote: tmux permits only one pipe-pane consumer per pane. Existing logging plugins can conflict."
        )
        return 1 if failures else 0

    def prune(self, *, notify: bool = False) -> PruneResult:
        result = self.storage.prune()
        self.storage.cleanup_temp()
        self._event(
            "prune",
            deleted_runs=result.deleted_runs,
            deleted_bytes=result.deleted_bytes,
            remaining_runs=result.remaining_runs,
            remaining_bytes=result.remaining_bytes,
        )
        self._notify(
            f"pruned {result.deleted_runs} runs ({human_bytes(result.deleted_bytes)}); "
            f"{result.remaining_runs} runs remain",
            force=notify,
        )
        return result

    @property
    def watchdog_pid_file(self) -> Path:
        return self.storage.server_dir / "watchdog.pid"

    @property
    def watchdog_lock_file(self) -> Path:
        return self.storage.server_dir / "watchdog.lock"

    def start_watchdog(self) -> bool:
        current = read_json(self.watchdog_pid_file)
        if pid_alive(current.get("pid")):
            return False
        log_path = self.storage.server_dir / "watchdog.log"
        log_handle = log_path.open("ab")
        os.chmod(log_path, 0o600)
        process = subprocess.Popen(
            [str(self.cli_path), "watchdog"],
            stdin=subprocess.DEVNULL,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            close_fds=True,
        )
        log_handle.close()
        from .util import atomic_write_json

        atomic_write_json(self.watchdog_pid_file, {"pid": process.pid, "started_at": iso_utc()})
        self._event("watchdog-start", pid=process.pid)
        return True

    def stop_watchdog(self) -> bool:
        current = read_json(self.watchdog_pid_file)
        pid = current.get("pid")
        if not pid_alive(pid):
            with contextlib.suppress(FileNotFoundError):
                self.watchdog_pid_file.unlink()
            return False
        try:
            os.kill(int(pid), signal.SIGTERM)
        except (OSError, ValueError):
            return False
        with contextlib.suppress(FileNotFoundError):
            self.watchdog_pid_file.unlink()
        self._event("watchdog-stop", pid=pid)
        return True

    def watchdog(self) -> int:
        try:
            lock_context = advisory_lock(self.watchdog_lock_file, blocking=False)
            lock_context.__enter__()
        except BlockingIOError:
            return 0
        last_prune = 0.0
        try:
            while self.tmux.has_server():
                self.config = Config.from_tmux(self.tmux)
                if self.config.max_pane_bytes <= 0:
                    return 0
                free = disk_free(self.config.state_dir)
                for pane_id in self.tmux.list_panes(all_panes=True):
                    try:
                        pane = self.tmux.pane_info(pane_id)
                    except TmuxError:
                        continue
                    if pane.history_bytes <= self.config.max_pane_bytes:
                        continue
                    if free < self.config.watchdog_min_free_bytes:
                        self._event(
                            "watchdog-skip-low-disk",
                            pane_id=pane_id,
                            history_bytes=pane.history_bytes,
                            free_bytes=free,
                        )
                        continue
                    try:
                        if not parse_bool(self.tmux.show_pane_option(pane_id, "@deep-history-owned"), False):
                            self.start(pane_id)
                        snapshot = self.snapshot(pane_id)
                        self.tmux.clear_history(pane_id)
                        self._event(
                            "watchdog-clear",
                            pane_id=pane_id,
                            history_bytes=pane.history_bytes,
                            history_lines=pane.history_size,
                            snapshot=str(snapshot),
                        )
                    except Exception as exc:
                        self._event("watchdog-error", pane_id=pane_id, error=str(exc))
                now = time.monotonic()
                if now - last_prune >= self.config.watchdog_prune_interval:
                    with contextlib.suppress(Exception):
                        self.prune()
                    last_prune = now
                time.sleep(self.config.watchdog_interval)
            return 0
        finally:
            lock_context.__exit__(None, None, None)
            with contextlib.suppress(FileNotFoundError):
                self.watchdog_pid_file.unlink()
