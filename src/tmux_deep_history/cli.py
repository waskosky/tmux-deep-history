"""Command-line interface for tmux-deep-history."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .config import Config
from .logger import StreamLogger
from .service import DeepHistory
from .tmux import Tmux, TmuxError
from .util import human_bytes
from .version import __version__


def plugin_root() -> Path:
    configured = os.environ.get("TMUX_DEEP_HISTORY_ROOT")
    if configured:
        return Path(configured).expanduser().resolve()
    return Path(__file__).resolve().parents[2]


def add_target(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("-t", "--target", help="tmux pane target; defaults to the current pane")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tmux-deep-history",
        description="Bounded tmux RAM history with durable, searchable disk transcripts.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("install", help="load bindings, hooks, and automatic logging")
    uninstall = subparsers.add_parser("uninstall", help="remove bindings and hooks")
    uninstall.add_argument("--stop-logging", action="store_true")

    start = subparsers.add_parser("start", help="start recording a pane")
    add_target(start)
    start.add_argument("--force", action="store_true", help="replace an existing pane pipe")
    start.add_argument("--notify", action="store_true")
    start.add_argument("--capture-existing", action=argparse.BooleanOptionalAction, default=None)
    start.add_argument(
        "--mirror-output",
        type=Path,
        help="also append the live raw stream to this private compatibility log",
    )

    stop = subparsers.add_parser("stop", help="stop recording a pane")
    add_target(stop)
    stop.add_argument("--notify", action="store_true")

    toggle = subparsers.add_parser("toggle", help="toggle recording for a pane")
    add_target(toggle)
    toggle.add_argument("--notify", action="store_true")

    start_all = subparsers.add_parser("start-all", help="start recording every current pane")
    start_all.add_argument("-t", "--target", help="optional session or window target")

    subparsers.add_parser("hook", help="internal hook handler")

    snapshot = subparsers.add_parser("snapshot", help="save the current in-memory scrollback")
    add_target(snapshot)
    snapshot.add_argument("--notify", action="store_true")

    archive_clear = subparsers.add_parser(
        "archive-clear", help="snapshot the pane and then clear its in-memory tmux history"
    )
    add_target(archive_clear)
    archive_clear.add_argument("--notify", action="store_true")

    view = subparsers.add_parser("view", help="browse a pane's complete disk transcript")
    add_target(view)
    view.add_argument("--mode", choices=("clean", "raw"), default="clean")
    view.add_argument("--older", action="store_true", help="open near the disk/RAM boundary")
    view.add_argument("--newest", action="store_true", help="open at the end")
    view.add_argument("--all-servers", action="store_true")

    search = subparsers.add_parser("search", help="search normalized transcripts")
    add_target(search)
    search.add_argument("-q", "--query")
    search.add_argument("--all", action="store_true", dest="all_panes")
    search.add_argument("--all-servers", action="store_true")
    search.add_argument("--regex", action="store_true")
    search.add_argument("--case-sensitive", action="store_true")

    tail = subparsers.add_parser("tail", help="follow a pane's normalized live transcript")
    add_target(tail)
    tail.add_argument("-n", "--lines", type=int, default=100)

    status = subparsers.add_parser("status", help="show pane history, pipe, RAM, and disk status")
    status.add_argument("--json", action="store_true", dest="json_output")

    subparsers.add_parser("doctor", help="check dependencies, permissions, conflicts, and state")

    prune = subparsers.add_parser("prune", help="enforce retention limits")
    prune.add_argument("--notify", action="store_true")

    export = subparsers.add_parser("export", help="export a pane transcript to one file")
    add_target(export)
    export.add_argument("--mode", choices=("clean", "raw"), default="clean")
    export.add_argument("-o", "--output", type=Path)
    export.add_argument("--all-servers", action="store_true")

    subparsers.add_parser("watchdog", help="internal watchdog process")
    subparsers.add_parser("watchdog-start", help="start the optional byte-limit watchdog")
    subparsers.add_parser("watchdog-stop", help="stop the optional byte-limit watchdog")

    logger = subparsers.add_parser("logger", help="internal pane stream logger")
    logger.add_argument("--run-dir", type=Path, required=True)
    logger.add_argument("--pane-id", required=True)
    logger.add_argument("--segment-bytes", type=int, required=True)
    logger.add_argument("--compress", action=argparse.BooleanOptionalAction, default=True)
    logger.add_argument("--mirror-output", type=Path)

    return parser


def main(arguments: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(arguments)

    if args.command == "logger":
        return StreamLogger(
            args.run_dir,
            args.pane_id,
            segment_bytes=args.segment_bytes,
            compress=args.compress,
            mirror_output=args.mirror_output,
        ).run()

    tmux = Tmux()
    try:
        config = Config.from_tmux(tmux)
        application = DeepHistory(tmux, config, plugin_root())

        match args.command:
            case "install":
                application.install()
                return 0
            case "uninstall":
                application.uninstall(stop_logging=args.stop_logging)
                return 0
            case "start":
                run_dir = application.start(
                    args.target,
                    force=args.force,
                    notify=args.notify,
                    capture_existing=args.capture_existing,
                    mirror_output=args.mirror_output,
                )
                if run_dir and sys.stdout.isatty():
                    print(run_dir)
                return 0 if run_dir else 2
            case "stop":
                return 0 if application.stop(args.target, notify=args.notify) else 1
            case "toggle":
                application.toggle(args.target, notify=args.notify)
                return 0
            case "start-all":
                started, conflicts = application.start_all(args.target)
                print(f"managed panes: {started}; conflicts/errors: {conflicts}")
                return 0 if conflicts == 0 else 2
            case "hook":
                application.hook()
                return 0
            case "snapshot":
                run_dir = application.snapshot(args.target, notify=args.notify)
                print(run_dir)
                return 0
            case "archive-clear":
                run_dir = application.archive_and_clear(args.target, notify=args.notify)
                print(run_dir)
                return 0
            case "view":
                return application.view(
                    args.target,
                    mode=args.mode,
                    older=args.older,
                    newest=args.newest,
                    all_servers=args.all_servers,
                )
            case "search":
                return application.search(
                    args.target,
                    query=args.query,
                    all_panes=args.all_panes,
                    all_servers=args.all_servers,
                    regex=args.regex,
                    case_sensitive=args.case_sensitive,
                )
            case "tail":
                return application.tail(args.target, lines=max(0, args.lines))
            case "status":
                return application.status(json_output=args.json_output)
            case "doctor":
                return application.doctor()
            case "prune":
                result = application.prune(notify=args.notify)
                print(
                    f"deleted {result.deleted_runs} runs ({human_bytes(result.deleted_bytes)}); "
                    f"remaining {result.remaining_runs} runs ({human_bytes(result.remaining_bytes)})"
                )
                return 0
            case "export":
                destination = application.export(
                    args.target,
                    mode=args.mode,
                    output=args.output,
                    all_servers=args.all_servers,
                )
                print(destination)
                return 0
            case "watchdog":
                return application.watchdog()
            case "watchdog-start":
                print("started" if application.start_watchdog() else "already running")
                return 0
            case "watchdog-stop":
                print("stopped" if application.stop_watchdog() else "not running")
                return 0
    except KeyboardInterrupt:
        return 130
    except (TmuxError, OSError, RuntimeError, ValueError) as exc:
        print(f"tmux-deep-history: {exc}", file=sys.stderr)
        return 1

    parser.error(f"unhandled command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
