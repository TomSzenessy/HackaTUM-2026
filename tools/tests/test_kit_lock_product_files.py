"""#18: make init must not lock pre-existing product files as kit files."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kit.kitlock import read_lock, shipped_kit_paths, write_lock  # noqa: E402


class ShippedKitPathsTest(unittest.TestCase):
    def test_product_folders_are_not_locked(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tools").mkdir()
            (root / "engine").mkdir()
            (root / "tools" / "repoctl.py").write_text("print('kit')\n", encoding="utf-8")
            (root / "engine" / "run.py").write_text("print('product')\n", encoding="utf-8")
            (root / "tools" / "kit-files.json").write_text(json.dumps(["tools/repoctl.py"]), encoding="utf-8")
            (root / "project.toml").write_text('schema = 1\nname = "t"\nkind = "web"\n', encoding="utf-8")
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "add", "-A"], cwd=root, check=True)
            paths = shipped_kit_paths(root)
            self.assertNotIn("engine/run.py", paths)
            write_lock(root, root, paths=paths, version="test")
            files = read_lock(root)["files"]
            self.assertFalse([key for key in files if key.startswith(("engine/", "web/"))])

    def test_repository_lock_has_no_product_files(self) -> None:
        root = Path(__file__).resolve().parents[2]
        files = read_lock(root)["files"]
        self.assertEqual([key for key in files if key.startswith(("engine/", "web/"))], [])


if __name__ == "__main__":
    unittest.main()
