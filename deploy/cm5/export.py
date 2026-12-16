#!/usr/bin/env python3
"""Read-only, consistent WVC CM5 recovery snapshot streamed over SSH.

The SSH public key running this program MUST be restricted with authorized_keys
forced-command + restrict. Never prints private state to stderr.
"""
from __future__ import annotations

import fcntl
import signal
import select
import time
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timezone

DATA_ROOT = Path("/srv/wvc-data")
ROOT = Path("/home/wentylacja/workshop-ventilation-controller")
MANDATORY = {
    "zigbee2mqtt/configuration.yaml": DATA_ROOT / "zigbee2mqtt/configuration.yaml",
    "zigbee2mqtt/database.db": DATA_ROOT / "zigbee2mqtt/database.db",
    "zigbee2mqtt/coordinator_backup.json": DATA_ROOT / "zigbee2mqtt/coordinator_backup.json",
    "wvc/zigbee-roles.json": Path("/var/lib/workshop-ventilation/zigbee-roles.json"),
    "wvc/alerts-v2.toml": Path("/etc/workshop-ventilation/alerts-v2.toml"),
    "wvc/hmi-power.env": Path("/etc/workshop-ventilation/hmi-power.env"),
}
DBS = {
    "db/telemetry.sqlite3": DATA_ROOT / "workshop-ventilation/telemetry.sqlite3",
    "db/alerts.sqlite3": DATA_ROOT / "workshop-ventilation/alerts.sqlite3",
    "db/automation.sqlite3": Path("/var/lib/workshop-ventilation/automation.sqlite3"),
}
OTHER = {
    "wvc/weather.json": DATA_ROOT / "workshop-ventilation/weather.json",
    "wvc/ai-advisory.json": DATA_ROOT / "workshop-ventilation/ai-advisory.json",
}
MAX_STATIC = 2 * 1024 * 1024


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def copy_static(source: Path, target: Path, *, must_exist: bool = True) -> bool:
    if not source.is_file():
        if must_exist:
            raise RuntimeError("missing required source: " + str(source))
        return False
    if source.stat().st_size > MAX_STATIC or source.is_symlink():
        raise RuntimeError("unexpected static source: " + str(source))
    for _ in range(3):
        before = (source.stat().st_mtime_ns, source.stat().st_size)
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        after = (source.stat().st_mtime_ns, source.stat().st_size)
        if before == after and source.stat().st_size == target.stat().st_size:
            target.chmod(0o600)
            return True
    raise RuntimeError("file changed during snapshot: " + str(source))


def backup_db(source: Path, target: Path) -> None:
    if not source.is_file():
        raise RuntimeError("missing SQLite source: " + str(source))
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    source_uri = "file:" + str(source) + "?mode=ro"
    with sqlite3.connect(source_uri, uri=True, timeout=30) as src:
        with sqlite3.connect(target, timeout=30) as dst:
            # Pin one WAL snapshot across steps while telemetry writers continue.
            deadline = time.monotonic() + 300
            poll = select.poll()
            poll.register(1, select.POLLERR | select.POLLHUP)
            def progress(status, remaining, total):
                if time.monotonic() >= deadline:
                    raise TimeoutError("SQLite snapshot exceeded 300s")
                if poll.poll(0):
                    raise BrokenPipeError("SSH downstream disconnected")
            src.execute("BEGIN")
            try:
                src.execute("SELECT count(*) FROM sqlite_schema").fetchone()
                src.backup(dst, pages=1024, progress=progress, sleep=0.05)
            finally:
                src.rollback()
            result = dst.execute("PRAGMA quick_check").fetchone()
            if not result or result[0] != "ok":
                raise RuntimeError("SQLite quick_check failed for " + str(source))
    target.chmod(0o600)


def main() -> None:
    os.umask(0o077)
    def expired(signum, frame):
        raise TimeoutError("CM5 export stopped or expired")
    with Path(__file__).with_name("export.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for sig in (signal.SIGALRM, signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, expired)
        signal.alarm(1200)
        try:
            export_snapshot()
        finally:
            signal.alarm(0)


def export_snapshot() -> None:
    try:
        os.nice(10)
    except OSError:
        pass
    if not os.path.ismount(DATA_ROOT):
        raise RuntimeError("WVC NVMe is not mounted")
    # Do not start a large snapshot during an NVMe thermal alarm.
    for hw in Path("/sys/class/nvme/nvme0").glob("hwmon*"):
        alarm = hw / "temp1_alarm"
        if alarm.is_file() and int(alarm.read_text()):
            raise RuntimeError("NVMe thermal alarm, snapshot deferred")
    required = dict(MANDATORY)
    with tempfile.TemporaryDirectory(prefix=".wvc-cm5-export-", dir=DATA_ROOT / "development") as temp:
        stage = Path(temp)
        for name, src in required.items():
            copy_static(src, stage / name)
        for name, src in DBS.items():
            backup_db(src, stage / name)
        for name, src in OTHER.items():
            copy_static(src, stage / name, must_exist=False)
        for src in sorted(Path("/etc/default").glob("wvc-*")):
            copy_static(src, stage / "etc/default" / src.name, must_exist=False)
        for src in sorted(Path("/etc/systemd/system").glob("*.service")):
            if src.name.startswith(("wvc-", "ventilation-core", "zigbee2mqtt")):
                copy_static(src, stage / "etc/systemd/system" / src.name, must_exist=False)
        for src in sorted(Path("/etc/systemd/system").glob("*.path")):
            if src.name.startswith("wvc-"):
                copy_static(src, stage / "etc/systemd/system" / src.name, must_exist=False)
        manifest = {
            "schema": 1,
            "domain": "WVC_CM5",
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "hostname": os.uname().nodename,
            "source_commit": subprocess.run(
                ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                capture_output=True, text=True, check=True,
            ).stdout.strip(),
            "sqlite_consistent": True,
            "files": {},
        }
        for file in sorted(stage.rglob("*")):
            if file.is_file():
                manifest["files"][file.relative_to(stage).as_posix()] = {
                    "bytes": file.stat().st_size,
                    "sha256": digest(file),
                }
        if len(manifest["files"]) < 13:
            raise RuntimeError("incomplete CM5 snapshot")
        meta = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
        if len(meta) > 128 * 1024:
            raise RuntimeError("manifest too large")
        stream = sys.stdout.buffer
        stream.write(("WVC-CM5-BACKUP-V1 " + str(len(meta)) + "\n").encode())
        stream.write(meta)
        stream.flush()
        with tarfile.open(fileobj=stream, mode="w|gz", compresslevel=1, format=tarfile.PAX_FORMAT) as archive:
            content = tarfile.TarInfo("manifest.json")
            content.size = len(meta)
            content.mode = 0o600
            archive.addfile(content, io.BytesIO(meta))
            for file in sorted(stage.rglob("*")):
                if file.is_file():
                    archive.add(file, arcname=file.relative_to(stage).as_posix(), recursive=False)
        stream.flush()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("WVC CM5 export FAILED: " + type(exc).__name__ + ": " + str(exc), file=sys.stderr)
        sys.exit(1)
