from __future__ import annotations

import gzip
import tempfile
import unittest
from pathlib import Path

from fakes import FakeTmux
from test_storage import config

from tmux_deep_history.search import search_runs
from tmux_deep_history.storage import Storage


class SearchTests(unittest.TestCase):
    def create_record(self, directory: Path):
        tmux = FakeTmux()
        storage = Storage(tmux, config(directory))
        run = storage.create_run(tmux.pane_info("%1"))
        storage.update_metadata(run, status="closed", logger_pid=None)
        with gzip.open(run / "000000.txt.gz", "wt", encoding="utf-8") as handle:
            handle.write("Alpha connection refused\n")
            handle.write("beta timeout\n")
        return storage, list(storage.iter_runs("%1"))

    def test_plain_case_insensitive_searches_compressed_segments(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            storage, records = self.create_record(Path(directory))
            results = list(search_runs(storage, records, "CONNECTION REFUSED"))
            self.assertEqual(len(results), 1)
            self.assertEqual(results[0].line_number, 1)

    def test_regex_and_case_sensitivity(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            storage, records = self.create_record(Path(directory))
            insensitive = list(search_runs(storage, records, r"alpha.*refused", regex=True))
            sensitive = list(search_runs(storage, records, r"alpha.*refused", regex=True, ignore_case=False))
            self.assertEqual(len(insensitive), 1)
            self.assertEqual(sensitive, [])

    def test_invalid_regex_is_reported_as_value_error(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            storage, records = self.create_record(Path(directory))
            with self.assertRaisesRegex(ValueError, "invalid regular expression"):
                list(search_runs(storage, records, "[", regex=True))

    def test_result_limit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            storage, records = self.create_record(Path(directory))
            results = list(search_runs(storage, records, "a", limit=1))
            self.assertEqual(len(results), 1)


if __name__ == "__main__":
    unittest.main()
