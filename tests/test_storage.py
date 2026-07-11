from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from fakes import FakeTmux

from tmux_deep_history.config import Config
from tmux_deep_history.storage import Storage


def config(root: Path, **overrides):
    values = dict(
        state_dir=root,
        history_limit=50000,
        set_history_limit=True,
        auto_start=False,
        capture_existing=True,
        segment_bytes=1024 * 1024,
        compress=False,
        retention_days=0,
        retention_runs=250,
        retention_bytes=2 * 1024**3,
        pager="cat",
        popup_width="90%",
        popup_height="90%",
        menu_key="H",
        copy_mode_key="M-u",
        seamless_pageup=False,
        allow_pipe_takeover=False,
        search_limit=100,
        use_fzf=False,
        quiet=True,
        max_pane_bytes=0,
        watchdog_interval=30,
        watchdog_prune_interval=3600,
        watchdog_min_free_bytes=1,
    )
    values.update(overrides)
    return Config(**values)


class StorageTests(unittest.TestCase):
    def test_storage_directories_are_private(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            storage = Storage(FakeTmux(), config(Path(directory)))
            runs_dir = storage.pane_runs_dir("%1")

            for path in (
                storage.root,
                storage.servers_dir,
                storage.server_dir,
                storage.panes_dir,
                storage.temp_dir,
                storage.pane_dir("%1"),
                runs_dir,
            ):
                self.assertEqual(path.stat().st_mode & 0o777, 0o700, path)

    def test_create_and_combine_run(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            tmux = FakeTmux()
            storage = Storage(tmux, config(Path(directory)))
            run = storage.create_run(tmux.pane_info("%1"))
            storage.write_bootstrap(run, b"plain\n", b"\x1b[31mraw\x1b[0m\n")
            (run / "000000.txt").write_bytes(b"live\n")
            (run / "000000.ansi").write_bytes(b"live\n")
            records = list(storage.iter_runs("%1"))
            self.assertEqual(len(records), 1)
            combined = storage.combine_runs(records, "clean")
            data = combined.read_text(encoding="utf-8")
            self.assertIn("plain", data)
            self.assertIn("live", data)

    def test_all_server_query_still_filters_pane(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            tmux = FakeTmux()
            storage = Storage(tmux, config(Path(directory)))
            run = storage.create_run(tmux.pane_info("%1"))
            records = list(storage.iter_runs("%1", all_servers=True))
            self.assertEqual([record.path for record in records], [run])
            self.assertEqual(list(storage.iter_runs("%999", all_servers=True)), [])

    def test_transcript_listing_ignores_compression_temps_and_backups(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            tmux = FakeTmux()
            storage = Storage(tmux, config(Path(directory)))
            run = storage.create_run(tmux.pane_info("%1"))
            (run / "000000.txt").write_bytes(b"complete\n")
            (run / ".000000.txt.gz.tmp").write_bytes(b"partial gzip data")
            (run / "000001.txt.backup").write_bytes(b"backup\n")

            self.assertEqual(storage.transcript_files(run), [run / "000000.txt"])

    def test_dead_closing_run_is_marked_stale(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            tmux = FakeTmux()
            storage = Storage(tmux, config(Path(directory)))
            run = storage.create_run(tmux.pane_info("%1"))
            storage.update_metadata(run, status="closing", logger_pid=999999999)

            records = list(storage.iter_runs("%1"))

            self.assertEqual(len(records), 1)
            self.assertEqual(records[0].metadata["status"], "stale")

    def test_prune_applies_across_previous_server_directories(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            tmux = FakeTmux()
            storage = Storage(tmux, config(Path(directory), retention_runs=1))
            old_run = storage.create_run(tmux.pane_info("%1"))
            storage.update_metadata(old_run, status="closed", logger_pid=None)
            previous_run = (
                storage.root / "servers" / "previous-server" / "panes" / "1" / "runs" / old_run.name
            )
            previous_run.parent.mkdir(parents=True, mode=0o700)
            old_run.rename(previous_run)
            current_run = storage.create_run(tmux.pane_info("%1"))
            storage.update_metadata(current_run, status="closed", logger_pid=None)
            os.utime(previous_run, (1, 1))
            os.utime(current_run, (2, 2))

            result = storage.prune()

            self.assertEqual(result.deleted_runs, 1)
            self.assertFalse(previous_run.exists())
            self.assertTrue(current_run.exists())

    def test_prune_enforces_run_count(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            tmux = FakeTmux()
            storage = Storage(tmux, config(Path(directory), retention_runs=1))
            first = storage.create_run(tmux.pane_info("%1"))
            storage.update_metadata(first, status="closed", logger_pid=None)
            second = storage.create_run(tmux.pane_info("%1"))
            storage.update_metadata(second, status="closed", logger_pid=None)
            os.utime(first, (1, 1))
            os.utime(second, (2, 2))
            result = storage.prune()
            self.assertEqual(result.deleted_runs, 1)
            self.assertFalse(first.exists())
            self.assertTrue(second.exists())


if __name__ == "__main__":
    unittest.main()
