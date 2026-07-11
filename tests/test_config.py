from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fakes import FakeTmux

from tmux_deep_history.config import Config


class ConfigTests(unittest.TestCase):
    def test_defaults(self) -> None:
        tmux = FakeTmux()
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.dict(os.environ, {"XDG_STATE_HOME": directory}, clear=False),
        ):
            config = Config.from_tmux(tmux)
        self.assertEqual(config.state_dir, Path(directory).resolve() / "tmux" / "deep-history")
        self.assertEqual(config.history_limit, 50000)
        self.assertEqual(config.segment_bytes, 50 * 1024**2)
        self.assertEqual(config.retention_bytes, 2 * 1024**3)
        self.assertTrue(config.auto_start)
        self.assertEqual(config.max_pane_bytes, 0)

    def test_tmux_options_are_parsed_and_clamped(self) -> None:
        tmux = FakeTmux()
        tmux.global_options.update(
            {
                "@deep-history-path": "~/custom-history",
                "@deep-history-history-limit": "10",
                "@deep-history-auto-start": "off",
                "@deep-history-segment-size": "1.5MiB",
                "@deep-history-retention-size": "0",
                "@deep-history-search-limit": "0",
                "@deep-history-watchdog-interval": "1",
            }
        )
        config = Config.from_tmux(tmux)
        self.assertEqual(config.state_dir, (Path.home() / "custom-history").resolve())
        self.assertEqual(config.history_limit, 1000)
        self.assertFalse(config.auto_start)
        self.assertEqual(config.segment_bytes, int(1.5 * 1024**2))
        self.assertEqual(config.retention_bytes, 0)
        self.assertEqual(config.search_limit, 1)
        self.assertEqual(config.watchdog_interval, 5)


if __name__ == "__main__":
    unittest.main()
