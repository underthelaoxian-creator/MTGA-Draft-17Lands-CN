import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from src import cn_install as c


class TestInstall(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.old = self.folder / "工具 旧版.exe"
        self.new = self.folder / "MTGA-Draft-CN-3.exe"
        self.old.write_bytes(b"old")
        self.new.write_bytes(b"new")
        self.args = self.new, self.old, c.digest(self.new), c.digest(self.old)
        self.start = Mock()

    def tearDown(self):
        self.assertFalse(list(self.folder.glob("*.tmp")))

    def run_update(self):
        return c.install(*self.args, start=self.start)

    def test_replace(self):
        first = self.run_update()
        self.start.assert_called_once_with(self.old)
        self.assertEqual(self.old.read_bytes(), b"new")
        self.old.write_bytes(b"old")
        self.assertNotEqual(first, self.run_update())
        self.assertEqual(first.read_bytes(), b"old")

    def test_tamper(self):
        self.new.write_bytes(b"BAD")
        with self.assertRaises(ValueError):
            self.run_update()
        self.assertEqual(self.old.read_bytes(), b"old")

    def test_changed_target(self):
        self.old.write_bytes(b"other")
        with self.assertRaises(ValueError):
            self.run_update()
        self.assertEqual(self.old.read_bytes(), b"other")

    def test_rollback(self):
        self.start.side_effect = OSError()
        with self.assertRaises(OSError):
            self.run_update()
        self.assertEqual(self.old.read_bytes(), b"old")
        self.assertEqual(next(self.folder.glob("*.bak")).read_bytes(), b"old")

    def test_rollback_retries_transient_windows_lock(self):
        real = os.replace
        self.start.side_effect = OSError("launch failed")
        attempts = []
        def replace(src, target):
            attempts.append(src)
            if len(attempts) == 2:
                raise PermissionError("file in use")
            real(src, target)
        with patch.object(os, "replace", side_effect=replace), patch.object(c.time, "sleep") as wait:
            with self.assertRaisesRegex(OSError, "launch failed"):
                self.run_update()
        wait.assert_called_once_with(.5)
        self.assertEqual(len(attempts), 3)
        self.assertEqual(self.old.read_bytes(), b"old")
        self.assertEqual(next(self.folder.glob("*.bak")).read_bytes(), b"old")

    def test_rollback_does_not_overwrite_external_change(self):
        def changed(old):
            old.write_bytes(b"changed")
            raise OSError()
        self.start.side_effect = changed
        with self.assertRaises(ValueError):
            self.run_update()
        self.assertEqual(self.old.read_bytes(), b"changed")
        self.assertEqual(next(self.folder.glob("*.bak")).read_bytes(), b"old")

    def test_backup_failure(self):
        real = c.checked_copy
        def copy(src, sha, suffix):
            if suffix == ".bak":
                raise OSError()
            return real(src, sha, suffix)
        with patch.object(c, "checked_copy", copy), self.assertRaises(OSError):
            self.run_update()
        self.assertEqual(self.old.read_bytes(), b"old")

    def test_lock(self):
        with patch.object(os, "replace", side_effect=PermissionError), patch.object(
            c.time, "monotonic", side_effect=[0, 50]), self.assertRaises(PermissionError):
            self.run_update()
        self.assertEqual(self.old.read_bytes(), b"old")
        self.start.assert_not_called()

    def test_ignore_unknown(self):
        self.assertEqual(list(c.legacy_targets(self.new)), [])

    def test_handoff(self):
        with patch.object(c.sys, "argv", ["app","--cn-install",self.old.name,self.args[3],self.args[2]]), patch.object(
            c.sys, "executable", str(self.new)), patch.object(c,"install") as install, self.assertRaises(SystemExit):
            c.bootstrap(3)
        install.assert_called_once_with(*self.args)


if __name__ == "__main__":
    unittest.main()
