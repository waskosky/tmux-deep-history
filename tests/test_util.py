from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tmux_deep_history.util import (
    atomic_write_json,
    ensure_private_dir,
    human_bytes,
    parse_bool,
    parse_size,
    read_json,
)


class UtilTests(unittest.TestCase):
    def test_parse_size(self) -> None:
        self.assertEqual(parse_size("64MiB", 0), 64 * 1024**2)
        self.assertEqual(parse_size("1.5G", 0), int(1.5 * 1024**3))
        self.assertEqual(parse_size("bad", 123), 123)

    def test_parse_bool(self) -> None:
        self.assertTrue(parse_bool("on"))
        self.assertFalse(parse_bool("off", True))
        self.assertTrue(parse_bool("unexpected", True))

    def test_private_storage_and_atomic_json(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = ensure_private_dir(Path(directory) / "state")
            self.assertEqual(path.stat().st_mode & 0o777, 0o700)
            payload = {"hello": "world"}
            target = path / "value.json"
            atomic_write_json(target, payload)
            self.assertEqual(read_json(target), payload)
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)

    def test_human_bytes(self) -> None:
        self.assertEqual(human_bytes(1024), "1.0 KiB")


if __name__ == "__main__":
    unittest.main()
