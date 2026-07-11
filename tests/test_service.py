from __future__ import annotations

import shlex
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fakes import FakeTmux
from test_storage import config

from tmux_deep_history.service import DeepHistory


class ServiceTests(unittest.TestCase):
    def test_start_creates_private_run_and_pipe(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            tmux = FakeTmux()
            app = DeepHistory(tmux, config(Path(directory)), Path(__file__).resolve().parents[1])
            run = app.start("%1")
            self.assertIsNotNone(run)
            assert run is not None
            self.assertTrue((run / "bootstrap.txt").exists())
            self.assertTrue((run / "bootstrap.ansi").exists())
            self.assertTrue(tmux.pipe_state["%1"])
            self.assertEqual(tmux.pane_options["%1"]["@deep-history-owned"], "1")
            self.assertIn(" logger ", f" {tmux.pipe_commands['%1']} ")

    def test_start_passes_resolved_mirror_output_to_logger(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tmux = FakeTmux()
            app = DeepHistory(tmux, config(root), Path(__file__).resolve().parents[1])
            mirror = root / "farm logs" / "pane output.log"

            app.start("%1", mirror_output=mirror)

            command = shlex.split(tmux.pipe_commands["%1"])
            mirror_index = command.index("--mirror-output")
            self.assertEqual(command[mirror_index + 1], str(mirror.resolve()))

    def test_start_failure_preserves_error_indicator(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            tmux = FakeTmux()
            app = DeepHistory(tmux, config(Path(directory)), Path(__file__).resolve().parents[1])
            with patch.object(tmux, "start_pipe", side_effect=RuntimeError("logger failed")):
                with self.assertRaisesRegex(RuntimeError, "logger failed"):
                    app.start("%1")
            self.assertEqual(tmux.pane_options["%1"]["@deep-history-status"], "!")
            self.assertEqual(tmux.pane_options["%1"]["@deep-history-last-error"], "logger failed")

    def test_start_requires_logger_readiness_and_closes_failed_pipe(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            tmux = FakeTmux()
            app = DeepHistory(tmux, config(Path(directory)), Path(__file__).resolve().parents[1])

            def start_without_logger(target, _command, *, only_if_none=True):
                tmux.pipe_state[target] = True

            with (
                patch.object(tmux, "start_pipe", side_effect=start_without_logger),
                patch("tmux_deep_history.service.time.monotonic", side_effect=[0.0, 2.0]),
            ):
                with self.assertRaisesRegex(RuntimeError, "did not signal readiness"):
                    app.start("%1")

            self.assertFalse(tmux.pipe_state["%1"])
            self.assertEqual(tmux.pane_options["%1"]["@deep-history-status"], "!")

    def test_start_refuses_foreign_pipe(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            tmux = FakeTmux()
            tmux.pipe_state["%1"] = True
            app = DeepHistory(tmux, config(Path(directory)), Path(__file__).resolve().parents[1])
            self.assertIsNone(app.start("%1"))
            self.assertEqual(tmux.pane_options["%1"]["@deep-history-status"], "!")

    def test_archive_and_clear_saves_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            tmux = FakeTmux()
            app = DeepHistory(tmux, config(Path(directory)), Path(__file__).resolve().parents[1])
            run = app.archive_and_clear("%1", notify=False)
            self.assertTrue(run.exists())
            self.assertEqual(tmux.info.history_size, 0)

    def test_export_writes_private_file_and_rejects_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tmux = FakeTmux()
            app = DeepHistory(tmux, config(root), Path(__file__).resolve().parents[1])
            run = app.storage.create_run(tmux.pane_info("%1"))
            app.storage.write_bootstrap(run, b"exported\n", b"exported\n")
            app.storage.update_metadata(run, status="closed", logger_pid=None)

            destination = root / "exports" / "history.txt"
            result = app.export("%1", output=destination)
            self.assertEqual(result, destination.resolve())
            self.assertIn("exported", destination.read_text(encoding="utf-8"))
            self.assertEqual(destination.stat().st_mode & 0o777, 0o600)

            with self.assertRaisesRegex(ValueError, "is a directory"):
                app.export("%1", output=root)

    def test_install_registers_menu_copy_binding_and_hooks(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            tmux = FakeTmux()
            app = DeepHistory(
                tmux, config(Path(directory), auto_start=False), Path(__file__).resolve().parents[1]
            )
            app.install()
            self.assertTrue(any("display-menu" in binding for binding in tmux.bindings))
            self.assertTrue(any("copy-mode" in binding for binding in tmux.bindings))
            self.assertEqual(set(tmux.hooks), set(app.HOOKS))
            self.assertEqual(
                set(app.HOOKS),
                {
                    "after-new-window[900]",
                    "after-split-window[900]",
                    "after-select-pane[900]",
                    "after-select-window[900]",
                    "session-created[900]",
                    "client-attached[900]",
                },
            )
            self.assertEqual(tmux.global_options["history-limit"], "50000")

    def test_popup_commands_remain_tmux_3_2_compatible(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            tmux = FakeTmux()
            app = DeepHistory(
                tmux, config(Path(directory), auto_start=False), Path(__file__).resolve().parents[1]
            )
            app.install()
            popup_bindings = [binding for binding in tmux.bindings if "display-popup" in binding]
            self.assertTrue(popup_bindings)
            for binding in popup_bindings:
                popup_index = binding.index("display-popup")
                self.assertNotIn("-T", binding[popup_index + 1 :])

            generated = app._popup_tmux_command("Ignored compatibility title", "status")
            self.assertIn("display-popup", generated)
            self.assertNotIn(" -T ", f" {generated} ")


if __name__ == "__main__":
    unittest.main()
