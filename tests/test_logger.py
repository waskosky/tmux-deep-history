from __future__ import annotations

import gzip
import io
import json
import tempfile
import unittest
from pathlib import Path

from tmux_deep_history.logger import StreamLogger


class LoggerTests(unittest.TestCase):
    def create_run(self, directory: Path) -> Path:
        run = directory / "run"
        run.mkdir()
        (run / "metadata.json").write_text('{"status":"starting","segments":[]}\n', encoding="utf-8")
        return run

    def test_writes_raw_and_clean_streams(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            run = self.create_run(Path(directory))
            source = io.BytesIO(b"hello\nprogress 1\rprogress 2\n\x1b[31mred\x1b[0m\n")
            result = StreamLogger(
                run, "%1", segment_bytes=1024 * 1024, compress=False, input_stream=source
            ).run()
            self.assertEqual(result, 0)
            self.assertIn(b"\x1b[31m", (run / "000000.ansi").read_bytes())
            self.assertEqual((run / "000000.txt").read_bytes(), b"hello\nprogress 2\nred\n")
            metadata = json.loads((run / "metadata.json").read_text(encoding="utf-8"))
            self.assertEqual(metadata["status"], "closed")
            self.assertEqual(metadata["segments"], ["000000"])

    def test_prefers_nonblocking_buffered_pipe_reads(self) -> None:
        class BufferedPipeSimulation(io.BytesIO):
            def read(self, size: int = -1) -> bytes:
                raise AssertionError("buffered read() would wait for the requested pipe buffer size")

            def read1(self, size: int = -1) -> bytes:
                return super().read(size)

        with tempfile.TemporaryDirectory() as directory:
            run = self.create_run(Path(directory))
            source = BufferedPipeSimulation(b"available immediately\n")

            result = StreamLogger(
                run, "%1", segment_bytes=1024 * 1024, compress=False, input_stream=source
            ).run()

            self.assertEqual(result, 0)
            self.assertEqual((run / "000000.txt").read_bytes(), b"available immediately\n")

    def test_mirrors_live_raw_stream_to_private_compatibility_log(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run = self.create_run(root)
            mirror = root / "farm logs" / "pane.log"
            source_bytes = b"\x1b[31mraw output\x1b[0m\n"

            result = StreamLogger(
                run,
                "%1",
                segment_bytes=1024 * 1024,
                compress=False,
                input_stream=io.BytesIO(source_bytes),
                mirror_output=mirror,
            ).run()

            self.assertEqual(result, 0)
            self.assertEqual(mirror.read_bytes(), source_bytes)
            self.assertEqual(mirror.stat().st_mode & 0o777, 0o600)
            self.assertEqual(mirror.parent.stat().st_mode & 0o777, 0o700)
            metadata = json.loads((run / "metadata.json").read_text(encoding="utf-8"))
            self.assertEqual(metadata["mirror_output"], str(mirror.resolve()))
            self.assertEqual(metadata["mirror_bytes"], len(source_bytes))

    def test_rotates_and_compresses_closed_segments(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            run = self.create_run(Path(directory))
            source = io.BytesIO((b"x" * 700_000 + b"\n") * 3)
            result = StreamLogger(
                run, "%1", segment_bytes=1024 * 1024, compress=True, input_stream=source
            ).run()
            self.assertEqual(result, 0)
            self.assertTrue((run / "000000.ansi.gz").exists())
            self.assertTrue((run / "000000.txt.gz").exists())
            self.assertTrue((run / "000001.ansi.gz").exists())
            self.assertTrue((run / "000001.txt.gz").exists())
            self.assertTrue((run / "000002.ansi").exists())
            self.assertTrue((run / "000002.txt").exists())
            with gzip.open(run / "000000.txt.gz", "rb") as handle:
                self.assertGreater(len(handle.read()), 0)


if __name__ == "__main__":
    unittest.main()
