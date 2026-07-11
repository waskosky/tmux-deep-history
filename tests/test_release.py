from __future__ import annotations

import importlib.util
import io
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tmux_deep_history.version import __version__


class ReleaseTests(unittest.TestCase):
    @property
    def root(self) -> Path:
        return Path(__file__).resolve().parents[1]

    def load_release_module(self):
        path = self.root / "scripts" / "build_release.py"
        spec = importlib.util.spec_from_file_location("build_release", path)
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_version_files_are_consistent(self) -> None:
        version_file = (self.root / "VERSION").read_text(encoding="utf-8").strip()
        pyproject = (self.root / "pyproject.toml").read_text(encoding="utf-8")
        citation = (self.root / "CITATION.cff").read_text(encoding="utf-8")
        self.assertEqual(version_file, __version__)
        self.assertIn(f'version = "{__version__}"', pyproject)
        self.assertIn(f"version: {__version__}", citation)

    def test_owner_configuration_updates_documentation_and_tmux_examples(self) -> None:
        module_path = self.root / "scripts" / "set_repository_owner.py"
        spec = importlib.util.spec_from_file_location("set_repository_owner", module_path)
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "README.md").write_text("OWNER/tmux-deep-history\n", encoding="utf-8")
            (root / "example.conf").write_text("set -g @plugin 'OWNER/tmux-deep-history'\n", encoding="utf-8")
            publishing = root / "publishing.md"
            publishing.write_text(
                'REPOSITORY="$GITHUB_OWNER/tmux-deep-history"\nSHORT="$OWNER/tmux-deep-history"\n',
                encoding="utf-8",
            )
            changed = module.configure_repository_owner(root, "example-org")
            self.assertEqual(set(changed), {Path("README.md"), Path("example.conf")})
            self.assertNotIn(
                "OWNER/tmux-deep-history",
                (root / "example.conf").read_text(encoding="utf-8"),
            )
            self.assertIn(
                "example-org/tmux-deep-history",
                (root / "README.md").read_text(encoding="utf-8"),
            )
            self.assertEqual(
                publishing.read_text(encoding="utf-8"),
                'REPOSITORY="$GITHUB_OWNER/tmux-deep-history"\nSHORT="$OWNER/tmux-deep-history"\n',
            )

    def test_release_archive_is_clean_and_executable(self) -> None:
        module = self.load_release_module()
        with tempfile.TemporaryDirectory() as directory:
            archive_path = Path(directory) / "release.zip"
            files = sorted(path for path in self.root.rglob("*") if module.included(path, self.root))
            with zipfile.ZipFile(archive_path, "w", allowZip64=True) as archive:
                for path in files:
                    relative = path.relative_to(self.root).as_posix()
                    module.add_file(archive, path, f"tmux-deep-history/{relative}")
            module.verify_archive(archive_path, self.root)
            with zipfile.ZipFile(archive_path) as archive:
                names = archive.namelist()
                self.assertFalse(
                    any(
                        "__pycache__" in name or name.endswith(".pyc") or ".egg-info/" in name
                        for name in names
                    )
                )
                info = archive.getinfo("tmux-deep-history/bin/tmux-deep-history")
                self.assertNotEqual(((info.external_attr >> 16) & 0o111), 0)

    def test_verify_only_preserves_existing_output_directory(self) -> None:
        module = self.load_release_module()
        with tempfile.TemporaryDirectory() as directory:
            output_dir = Path(directory) / "release-check"
            output_dir.mkdir()
            sentinel = output_dir / "keep-me.txt"
            sentinel.write_text("important\n", encoding="utf-8")

            arguments = [
                "build_release.py",
                "--verify-only",
                "--output-dir",
                str(output_dir),
            ]
            with patch("sys.argv", arguments), redirect_stdout(io.StringIO()):
                self.assertEqual(module.main(), 0)

            self.assertEqual(sentinel.read_text(encoding="utf-8"), "important\n")
            self.assertEqual(list(output_dir.iterdir()), [sentinel])


if __name__ == "__main__":
    unittest.main()
