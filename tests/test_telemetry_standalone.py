from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import tempfile
import unittest

from ventilation_core.telemetry.agent import TelemetryAgent
from ventilation_core.telemetry.history import TelemetryHistoryReader
from ventilation_core.telemetry.long_range import LongRangeTelemetryStore
from ventilation_core.telemetry.main import build_parser


class StandaloneTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "telemetry.sqlite3"
        self.store = LongRangeTelemetryStore(self.path)
        self.store.initialize()

    def add(self, name, when, local=False):
        self.store.append_snapshot({"mode": "STOP"}, sample_id=name, captured_at=when,
                                   local_only=local)

    def test_explicit_mode_and_restart(self):
        self.assertTrue(build_parser().parse_args(["--local-only"]).local_only)
        self.assertFalse(build_parser().parse_args([]).local_only)
        class Reader:
            def read_state(self):
                return {"mode": "STOP"}
        local_store = LongRangeTelemetryStore(self.path, local_only=True)
        agent = TelemetryAgent(store=local_store, state_reader=Reader(), batch_sender=None,
                               source_id="test")
        agent.capture_once()
        self.store.initialize()
        self.assertEqual(self.store.pending_count(), 0)
        self.assertIsNone(self.store.reserve_batch(10))
        self.assertEqual(self.store.total_count(), 1)
        self.assertEqual(TelemetryHistoryReader(self.path).status().pending_samples, 0)
        self.add("queue", "2026-12-01T10:00:00+00:00")
        batch = self.store.reserve_batch(10)
        self.assertEqual([s.sample_id for s in batch.samples], ["queue"])

    def test_retention_and_rollup_boundary(self):
        self.add("synced", "2026-12-01T10:00:00+00:00")
        self.store.mark_batch_synced(self.store.reserve_batch(1).batch_id)
        self.add("queued", "2026-12-01T10:00:05+00:00")
        self.store.reserve_batch(1)
        self.add("local-old", "2026-12-01T10:00:10+00:00", True)
        self.add("local-boundary", "2026-12-02T00:00:00+00:00", True)
        now = datetime(2026, 12, 9, tzinfo=timezone.utc)
        opts = dict(raw_retention_days=7, minute_retention_days=90,
                    quarter_retention_days=730, now=now)
        self.assertEqual(self.store.prune_history(**opts)["raw"], 0)
        for _ in range(60):
            self.store.build_rollups(now=now, max_buckets_per_resolution=240)
        self.assertEqual(self.store.prune_history(**opts)["raw"], 2)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("select sample_id from telemetry_samples order by sequence").fetchall(),
                             [("queued",), ("local-boundary",)])
            for resolution in ("1m", "15m", "1h", "1d"):
                self.assertGreater(self.store.rollup_count(resolution), 0)

    def test_existing_database_migration(self):
        self.add("synchronized", "2026-12-01T10:00:00+00:00")
        self.store.mark_batch_synced(self.store.reserve_batch(1).batch_id)
        self.add("pending", "2026-12-01T10:00:05+00:00")
        with sqlite3.connect(self.path) as db:
            db.execute("ALTER TABLE telemetry_samples DROP COLUMN local_only")
        self.assertEqual(TelemetryHistoryReader(self.path).status().pending_samples, 1)
        self.store.initialize()
        self.store.initialize()
        self.assertEqual(self.store.pending_count(), 1)
        self.assertEqual(self.store.total_count(), 2)


if __name__ == "__main__":
    unittest.main()
