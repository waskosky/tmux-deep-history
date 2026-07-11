"""Configuration loaded from tmux user options."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .tmux import Tmux
from .util import parse_bool, parse_int, parse_size


@dataclass(slots=True)
class Config:
    state_dir: Path
    history_limit: int
    set_history_limit: bool
    auto_start: bool
    capture_existing: bool
    segment_bytes: int
    compress: bool
    retention_days: int
    retention_runs: int
    retention_bytes: int
    pager: str
    popup_width: str
    popup_height: str
    menu_key: str
    copy_mode_key: str
    seamless_pageup: bool
    allow_pipe_takeover: bool
    search_limit: int
    use_fzf: bool
    quiet: bool
    max_pane_bytes: int
    watchdog_interval: int
    watchdog_prune_interval: int
    watchdog_min_free_bytes: int

    @classmethod
    def from_tmux(cls, tmux: Tmux) -> "Config":
        def option(name: str, default: str = "") -> str:
            return tmux.show_global_option(f"@deep-history-{name}", default)

        state_value = option("path")
        if state_value:
            state_dir = Path(os.path.expandvars(os.path.expanduser(state_value))).resolve()
        else:
            xdg_state = os.environ.get("XDG_STATE_HOME")
            base = Path(xdg_state).expanduser() if xdg_state else Path.home() / ".local" / "state"
            state_dir = (base / "tmux" / "deep-history").resolve()

        return cls(
            state_dir=state_dir,
            history_limit=parse_int(option("history-limit", "50000"), 50000, minimum=1000),
            set_history_limit=parse_bool(option("set-history-limit", "on"), True),
            auto_start=parse_bool(option("auto-start", "on"), True),
            capture_existing=parse_bool(option("capture-existing", "on"), True),
            segment_bytes=parse_size(option("segment-size", "50MiB"), 50 * 1024**2),
            compress=parse_bool(option("compress", "on"), True),
            retention_days=parse_int(option("retention-days", "30"), 30, minimum=0),
            retention_runs=parse_int(option("retention-runs", "250"), 250, minimum=0),
            retention_bytes=parse_size(option("retention-size", "2GiB"), 2 * 1024**3),
            pager=option("pager", "less -R -N"),
            popup_width=option("popup-width", "92%"),
            popup_height=option("popup-height", "88%"),
            menu_key=option("menu-key", "H"),
            copy_mode_key=option("copy-mode-key", "M-u"),
            seamless_pageup=parse_bool(option("seamless-pageup", "off"), False),
            allow_pipe_takeover=parse_bool(option("allow-pipe-takeover", "off"), False),
            search_limit=parse_int(option("search-limit", "5000"), 5000, minimum=1),
            use_fzf=parse_bool(option("use-fzf", "on"), True),
            quiet=parse_bool(option("quiet", "on"), True),
            max_pane_bytes=parse_size(option("max-pane-history-bytes", "0"), 0),
            watchdog_interval=parse_int(option("watchdog-interval", "30"), 30, minimum=5),
            watchdog_prune_interval=parse_int(option("watchdog-prune-interval", "3600"), 3600, minimum=60),
            watchdog_min_free_bytes=parse_size(option("watchdog-min-free", "512MiB"), 512 * 1024**2),
        )
