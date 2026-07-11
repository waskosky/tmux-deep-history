"""Safe tmux command wrapper."""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence


class TmuxError(RuntimeError):
    def __init__(self, command: Sequence[str], message: str, returncode: int = 1) -> None:
        self.command = tuple(command)
        self.returncode = returncode
        super().__init__(message.strip() or f"tmux command failed: {' '.join(command)}")


@dataclass(slots=True)
class PaneInfo:
    pane_id: str
    session_id: str
    session_name: str
    window_id: str
    window_index: str
    window_name: str
    pane_index: str
    pane_pid: str
    current_command: str
    current_path: str
    title: str
    history_size: int
    history_limit: int
    history_bytes: int
    pane_pipe: bool
    pane_height: int


class Tmux:
    def __init__(self, binary: str | None = None, env: Mapping[str, str] | None = None) -> None:
        self.binary = binary or os.environ.get("TMUX_BIN", "tmux")
        self.env = dict(os.environ if env is None else env)

    def run(
        self,
        *arguments: str,
        check: bool = True,
        capture: bool = True,
        text: bool = True,
        input_data: str | bytes | None = None,
    ):
        command = [self.binary, *arguments]
        try:
            completed = subprocess.run(
                command, check=False, capture_output=capture, text=text, input=input_data, env=self.env
            )
        except FileNotFoundError as exc:
            raise TmuxError(command, f"tmux executable not found: {self.binary}", 127) from exc
        if check and completed.returncode != 0:
            stderr = completed.stderr or completed.stdout or ""
            if isinstance(stderr, bytes):
                stderr = stderr.decode("utf-8", errors="replace")
            raise TmuxError(command, stderr, completed.returncode)
        return completed

    def display(self, fmt: str, target: str | None = None, *, check: bool = True) -> str:
        arguments = ["display-message", "-p"]
        if target:
            arguments.extend(["-t", target])
        arguments.append(fmt)
        completed = self.run(*arguments, check=check)
        return "" if completed.returncode != 0 else str(completed.stdout).rstrip("\n")

    def current_pane(self) -> str:
        return self.pane_id(self.env.get("TMUX_PANE"))

    def pane_id(self, target: str | None) -> str:
        pane = self.display("#{pane_id}", target)
        if not pane.startswith("%"):
            raise TmuxError(
                [self.binary, "display-message"], f"unable to resolve pane target: {target or '<current>'}"
            )
        return pane

    def list_panes(self, target: str | None = None, *, all_panes: bool = False) -> list[str]:
        arguments = ["list-panes"]
        if all_panes:
            arguments.append("-a")
        elif target:
            arguments.extend(["-t", target])
        arguments.extend(["-F", "#{pane_id}"])
        completed = self.run(*arguments, check=False)
        if completed.returncode != 0:
            return []
        return [line.strip() for line in str(completed.stdout).splitlines() if line.strip().startswith("%")]

    def show_global_option(self, name: str, default: str = "") -> str:
        completed = self.run("show-options", "-gqv", name, check=False)
        if completed.returncode != 0:
            return default
        value = str(completed.stdout).rstrip("\n")
        return value if value != "" else default

    def set_global_option(self, name: str, value: str) -> None:
        self.run("set-option", "-gq", name, value)

    def unset_global_option(self, name: str) -> None:
        self.run("set-option", "-guq", name, check=False)

    def show_pane_option(self, pane: str, name: str, default: str = "") -> str:
        completed = self.run("show-options", "-pqv", "-t", pane, name, check=False)
        if completed.returncode != 0:
            return default
        value = str(completed.stdout).rstrip("\n")
        return value if value != "" else default

    def set_pane_option(self, pane: str, name: str, value: str) -> None:
        self.run("set-option", "-pq", "-t", pane, name, value)

    def unset_pane_option(self, pane: str, name: str) -> None:
        self.run("set-option", "-puq", "-t", pane, name, check=False)

    def pane_info(self, target: str | None) -> PaneInfo:
        pane = self.pane_id(target)

        def field(name: str) -> str:
            return self.display(f"#{{{name}}}", pane, check=False)

        def number(name: str) -> int:
            try:
                return int(field(name) or 0)
            except ValueError:
                return 0

        return PaneInfo(
            pane_id=pane,
            session_id=field("session_id"),
            session_name=field("session_name"),
            window_id=field("window_id"),
            window_index=field("window_index"),
            window_name=field("window_name"),
            pane_index=field("pane_index"),
            pane_pid=field("pane_pid"),
            current_command=field("pane_current_command"),
            current_path=field("pane_current_path"),
            title=field("pane_title"),
            history_size=number("history_size"),
            history_limit=number("history_limit"),
            history_bytes=number("history_bytes"),
            pane_pipe=field("pane_pipe") == "1",
            pane_height=number("pane_height"),
        )

    def server_identity(self) -> tuple[str, str, str]:
        return self.display("#{pid}"), self.display("#{start_time}"), self.display("#{socket_path}")

    def version(self) -> str:
        completed = self.run("-V", check=False)
        return str(completed.stdout).strip() if completed.returncode == 0 else "unknown"

    def version_tuple(self) -> tuple[int, ...]:
        match = re.search(r"(\d+(?:\.\d+)+)", self.version())
        return tuple(int(part) for part in match.group(1).split(".")) if match else ()

    def message(self, message: str, *, target: str | None = None) -> None:
        arguments = ["display-message"]
        if target:
            arguments.extend(["-t", target])
        arguments.append(message)
        self.run(*arguments, check=False)

    def capture(self, target: str, *, ansi: bool = False, join_wrapped: bool = False) -> bytes:
        arguments = ["capture-pane", "-p", "-S", "-", "-t", target]
        if ansi:
            arguments.insert(1, "-e")
        if join_wrapped:
            arguments.insert(1, "-J")
        completed = self.run(*arguments, text=False)
        return bytes(completed.stdout)

    def start_pipe(self, target: str, command: str, *, only_if_none: bool = True) -> None:
        arguments = ["pipe-pane", "-O"]
        if only_if_none:
            arguments.append("-o")
        arguments.extend(["-t", target, command])
        self.run(*arguments)

    def stop_pipe(self, target: str) -> None:
        self.run("pipe-pane", "-t", target, check=False)

    def clear_history(self, target: str) -> None:
        self.run("clear-history", "-t", target)

    def bind(self, *arguments: str) -> None:
        self.run("bind-key", *arguments)

    def unbind(self, *arguments: str) -> None:
        self.run("unbind-key", *arguments, check=False)

    def set_hook(self, hook: str, command: str) -> None:
        self.run("set-hook", "-g", hook, command)

    def unset_hook(self, hook: str) -> None:
        self.run("set-hook", "-gu", hook, check=False)

    def has_server(self) -> bool:
        return self.run("list-sessions", check=False).returncode == 0

    def server_rss_bytes(self) -> int:
        pid = self.display("#{pid}", check=False)
        if not pid.isdigit():
            return 0
        completed = subprocess.run(
            ["ps", "-o", "rss=", "-p", pid], check=False, capture_output=True, text=True
        )
        try:
            return int(completed.stdout.strip()) * 1024
        except ValueError:
            path = Path(f"/proc/{pid}/status")
            try:
                for line in path.read_text(encoding="utf-8").splitlines():
                    if line.startswith("VmRSS:"):
                        return int(line.split()[1]) * 1024
            except (OSError, ValueError, IndexError):
                pass
        return 0
