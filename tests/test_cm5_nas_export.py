import fcntl
from pathlib import Path
import runpy
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "deploy/cm5/export.py"


class ExportTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.api = runpy.run_path(str(SCRIPT))

    def test_change_between_steps_does_not_restart_snapshot(self):
        source = self.root / "source"
        target = self.root / "target"
        writer = sqlite3.connect(source)
        self.addCleanup(writer.close)
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("CREATE TABLE t(v)")
        writer.execute("INSERT INTO t VALUES(zeroblob(9000000))")
        writer.commit()
        calls = []

        def write_once(_):
            if not calls:
                writer.execute("INSERT INTO t VALUES(2)")
                writer.commit()
            calls.append(1)
            return []

        with patch("select.poll") as poll:
            poll.return_value.poll.side_effect = write_once
            self.api["backup_db"](source, target)
        self.assertGreater(len(calls), 1)
        reader = sqlite3.connect(target)
        self.addCleanup(reader.close)
        self.assertEqual(reader.execute("SELECT count(*) FROM t").fetchone(), (1,))
        self.assertEqual(writer.execute("SELECT count(*) FROM t").fetchone(), (2,))
        self.assertEqual(reader.execute("PRAGMA integrity_check").fetchone(), ("ok",))

    def test_exclusive_lock(self):
        main = self.api["main"]
        with (self.root / "export.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with patch.dict(main.__globals__, {"__file__": str(self.root / "export.py")}), patch("os.umask"):
                with self.assertRaises(BlockingIOError):
                    main()

    def test_disconnect_aborts(self):
        source = self.root / "source"
        source.touch()
        with patch("select.poll") as poll:
            poll.return_value.poll.return_value = [(1, 8)]
            with self.assertRaises(BrokenPipeError):
                self.api["backup_db"](source, self.root / "target")

    def test_alarm_blocks_export(self):
        (self.root / "temp1_alarm").write_text("1")
        with patch("os.nice"), patch("os.path.ismount", return_value=True), patch.object(Path, "glob", return_value=[self.root]):
            with self.assertRaisesRegex(RuntimeError, "thermal alarm"):
                self.api["export_snapshot"]()
