from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from tmux_deep_history.tmux import PaneInfo


class FakeTmux:
    def __init__(self) -> None:
        self.global_options: dict[str, str] = {}
        self.pane_options: dict[str, dict[str, str]] = {"%1": {}}
        self.pipe_state: dict[str, bool] = {"%1": False}
        self.bindings: list[tuple[str, ...]] = []
        self.hooks: dict[str, str] = {}
        self.messages: list[str] = []
        self.pipe_commands: dict[str, str] = {}
        self.info = PaneInfo(
            pane_id="%1",
            session_id="$1",
            session_name="work",
            window_id="@1",
            window_index="1",
            window_name="shell",
            pane_index="0",
            pane_pid="1234",
            current_command="bash",
            current_path="/tmp",
            title="shell",
            history_size=120,
            history_limit=50000,
            history_bytes=4096,
            pane_pipe=False,
            pane_height=40,
        )

    def server_identity(self):
        return "999", "1700000000", "/tmp/tmux-test/default"

    def version(self):
        return "tmux 3.6a"

    def version_tuple(self):
        return (3, 6)

    def pane_id(self, target):
        return target or "%1"

    def pane_info(self, target):
        pane = target or "%1"
        assert pane == "%1"
        return (
            PaneInfo(**{**self.info.__dict__, "pane_pipe": self.pipe_state[pane]})
            if hasattr(self.info, "__dict__")
            else PaneInfo(
                pane_id=self.info.pane_id,
                session_id=self.info.session_id,
                session_name=self.info.session_name,
                window_id=self.info.window_id,
                window_index=self.info.window_index,
                window_name=self.info.window_name,
                pane_index=self.info.pane_index,
                pane_pid=self.info.pane_pid,
                current_command=self.info.current_command,
                current_path=self.info.current_path,
                title=self.info.title,
                history_size=self.info.history_size,
                history_limit=self.info.history_limit,
                history_bytes=self.info.history_bytes,
                pane_pipe=self.pipe_state[pane],
                pane_height=self.info.pane_height,
            )
        )

    def list_panes(self, target=None, *, all_panes=False):
        return ["%1"]

    def show_global_option(self, name, default=""):
        return self.global_options.get(name, default)

    def set_global_option(self, name, value):
        self.global_options[name] = value

    def unset_global_option(self, name):
        self.global_options.pop(name, None)

    def show_pane_option(self, pane, name, default=""):
        return self.pane_options.setdefault(pane, {}).get(name, default)

    def set_pane_option(self, pane, name, value):
        self.pane_options.setdefault(pane, {})[name] = value

    def unset_pane_option(self, pane, name):
        self.pane_options.setdefault(pane, {}).pop(name, None)

    def display(self, fmt, target=None, *, check=True):
        pane = target or "%1"
        mapping = {
            "#{pane_pipe}": "1" if self.pipe_state.get(pane, False) else "0",
            "#{pid}": "999",
            "#{start_time}": "1700000000",
            "#{socket_path}": "/tmp/tmux-test/default",
        }
        return mapping.get(fmt, "")

    def capture(self, target, *, ansi=False, join_wrapped=False):
        return b"\x1b[31mold\x1b[0m\n" if ansi else b"old\n"

    def start_pipe(self, target, command, *, only_if_none=True):
        if only_if_none and self.pipe_state.get(target):
            return
        self.pipe_state[target] = True
        self.pipe_commands[target] = command
        run_dir = self.pane_options[target].get("@deep-history-run-dir")
        if run_dir:
            Path(run_dir, "logger.ready").write_text("123\n", encoding="utf-8")

    def stop_pipe(self, target):
        self.pipe_state[target] = False

    def clear_history(self, target):
        self.info.history_size = 0
        self.info.history_bytes = 0

    def message(self, message, *, target=None):
        self.messages.append(message)

    def bind(self, *arguments):
        self.bindings.append(tuple(arguments))

    def unbind(self, *arguments):
        pass

    def set_hook(self, hook, command):
        self.hooks[hook] = command

    def unset_hook(self, hook):
        self.hooks.pop(hook, None)

    def run(self, *arguments, check=True, capture=True, text=True, input_data=None):
        if arguments[:3] == ("set-option", "-gq", "history-limit"):
            self.global_options["history-limit"] = arguments[3]
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    def server_rss_bytes(self):
        return 1024 * 1024

    def has_server(self):
        return False
