#!/usr/bin/env python3
"""Local CM5 backup. Only the encrypted payload and verification metadata go to WVC."""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import runpy
import subprocess
import sys
import tempfile
from datetime import date, datetime, time as wall_time, timedelta, timezone
from zoneinfo import ZoneInfo
import zlib


BASE = Path(__file__).resolve().parent
NAS = Path("/mnt/WVC")
ROOT = NAS / "cm5-state"
RECIPIENTS = BASE / "b2/recipients.txt"
LOCK = BASE / "direct.lock"
STAMP = re.compile(r"^[0-9]{8}T[0-9]{6}Z$")
KEEP = {"daily": 30, "weekly": 12}


WVC_TZ = ZoneInfo("Europe/Warsaw")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for part in iter(lambda: f.read(1024 * 1024), b""):
            h.update(part)
    return h.hexdigest()


def write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")



def verify_nas():
    require(sha256_file(RECIPIENTS) == "@RECIPIENT_SHA256@", "Unexpected recipient")
    os.environ["PATH"] = str(BASE/"b2/bin") + ":/usr/bin:/bin"
    fd = os.open(NAS, os.O_RDONLY | os.O_DIRECTORY)
    try:
        sources = subprocess.check_output(["findmnt","-rn","-t","cifs","-M",str(NAS),"-o","SOURCE"],text=True,timeout=10)
        require(sources.splitlines()==["//@NAS_HOST@/WVC"], "Unexpected target")
        require(shutil.disk_usage(NAS).free > 2*1024**3, "NAS space low")
    finally:
        os.close(fd)

def verify_set(folder: Path) -> dict:
    require((folder / "COMPLETE").is_file(), "backup is not marked COMPLETE")
    raw = (folder / "manifest.json").read_bytes()
    digest_in_file = (folder / "manifest.sha256").read_text().split()[0]
    require(hashlib.sha256(raw).hexdigest() == digest_in_file, "manifest checksum mismatch")
    manifest = json.loads(raw)
    require(manifest["domain"] == "WVC_CM5" and manifest["schema"] == 1, "wrong backup domain")
    archive = folder / "archive.tar.gz.age"
    require(archive.is_file() and archive.stat().st_size > 100, "encrypted archive missing")
    require(sha256_file(archive) == manifest["ciphertext_sha256"], "encrypted archive checksum mismatch")
    with archive.open("rb") as f:
        require(f.read(23).startswith(b"age-encryption.org/v1"), "invalid age archive header")
    return manifest


def make_stage(tier: str, backup_id: str) -> tuple[Path, Path]:
    root = ROOT / tier
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    final = root / backup_id
    require(not final.exists(), "backup ID already exists")
    temporary = ROOT / ".incomplete"
    temporary.mkdir(parents=True, exist_ok=True, mode=0o700)
    stage = Path(tempfile.mkdtemp(prefix=backup_id+"-", dir=temporary))
    return stage, final



def pull_to_encrypted(stage: Path) -> dict:
    exporter = subprocess.Popen([sys.executable, "-IB", str(BASE/"export.py")],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
    age = None
    try:
        assert exporter.stdout is not None
        head = exporter.stdout.readline(256)
        require(head.startswith(b"WVC-CM5-BACKUP-V1 "), "CM5 export handshake failed")
        count = int(head.split()[1])
        require(0 < count < 131072, "invalid manifest size")
        parts = []
        remaining = count
        while remaining:
            part = exporter.stdout.read(remaining)
            require(bool(part), "truncated CM5 manifest")
            parts.append(part)
            remaining -= len(part)
        meta = b"".join(parts)
        remote = json.loads(meta)
        require(remote.get("domain") == "WVC_CM5" and remote.get("sqlite_consistent") is True, "invalid CM5 snapshot")
        require(len(remote.get("files", {})) >= 13, "CM5 snapshot incomplete")
        for name in ("db/telemetry.sqlite3", "db/alerts.sqlite3", "db/automation.sqlite3",
                     "zigbee2mqtt/database.db", "zigbee2mqtt/coordinator_backup.json"):
            require(name in remote["files"], "missing CM5 file: " + name)
        outfile = stage / "archive.tar.gz.age"
        age = subprocess.Popen(["age", "-R", str(RECIPIENTS), "-o", str(outfile)],
                               stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=None)
        assert age.stdin is not None
        h = hashlib.sha256()
        size = 0
        inflater = zlib.decompressobj(16 + zlib.MAX_WBITS)
        while chunk := exporter.stdout.read(65536):
            h.update(chunk)
            size += len(chunk)
            inflater.decompress(chunk)
            age.stdin.write(chunk)
        age.stdin.close()
        require(inflater.eof and not inflater.unused_data, "CM5 gzip archive failed CRC/end validation")
        require(size > 1024, "CM5 archive unexpectedly small")
        require(exporter.wait(timeout=60)==0, "Exporter failed")
        require(age.wait(timeout=120)==0, "age failed")
        with outfile.open("rb") as f:
            os.fsync(f.fileno())
        return {
            "captured": remote, "plaintext_gzip_bytes": size,
            "plaintext_sha256": h.hexdigest(),
            "ciphertext_sha256": sha256_file(outfile),
            "ciphertext_bytes": outfile.stat().st_size,
            "encrypted_with": "WVC age YubiKey recipient",
            "validated": ["source SQLite quick_check", "source SHA256", "transport gzip CRC",
                          "encrypted SHA256"],
        }

    finally:
        for proc in (exporter,age):
            if proc and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()

def latest(tier: str) -> Path:
    base = ROOT/tier
    require(base.is_dir(), "no CM5 backup directory: " + tier)
    candidates = sorted(p for p in base.iterdir() if p.is_dir()
                        and STAMP.fullmatch(p.name) and (p/"COMPLETE").exists())
    require(bool(candidates), "no completed CM5 backup: " + tier)
    return candidates[-1]


def backup_daily(backup_id: str) -> dict:
    stage, final = make_stage("daily", backup_id)
    try:
        exported = pull_to_encrypted(stage)
        manifest = {
            "schema": 1, "domain": "WVC_CM5", "tier": "daily", "backup_id": backup_id,
            "completed_utc": datetime.now(timezone.utc).isoformat(), **exported,
        }
        write_json(stage/"manifest.json", manifest)
        (stage/"manifest.sha256").write_text(sha256_file(stage/"manifest.json")+"  manifest.json\n")
        (stage/"COMPLETE").write_text(backup_id+"\n")
        verify_set(stage)
        os.replace(stage, final)
        verify_set(final)
        return {"status":"PASS","tier":"daily","id":backup_id,
                "files":len(exported["captured"]["files"]),
                "archive_bytes":exported["ciphertext_bytes"]}
    finally:
        if stage.exists(): shutil.rmtree(stage)



def backup_weekly(backup_id: str) -> dict:
    source = latest("daily")
    source_manifest = verify_set(source)
    require(datetime.fromisoformat(source_manifest["completed_utc"]).astimezone(WVC_TZ).date()==datetime.now(WVC_TZ).date(), "daily not current")
    stage, final = make_stage("weekly", backup_id)
    try:
        shutil.copyfile(source/"archive.tar.gz.age", stage/"archive.tar.gz.age")

        manifest = {**source_manifest, "tier":"weekly", "backup_id":backup_id,
                    "derived_from_daily":source.name,
                    "completed_utc":datetime.now(timezone.utc).isoformat()}
        write_json(stage/"manifest.json", manifest)
        (stage/"manifest.sha256").write_text(sha256_file(stage/"manifest.json")+"  manifest.json\n")

        (stage/"COMPLETE").write_text(backup_id+"\n")

        verify_set(stage)
        os.replace(stage, final)
        verify_set(final)
        return {"status":"PASS","tier":"weekly","id":backup_id, "based_on":source.name}
    finally:
        if stage.exists(): shutil.rmtree(stage)


def plan(now, load):
    day = now.date()
    cal = load(day.year)
    require(cal["config"]["enabled"] and cal["config"]["schedule_enabled"], "Autostart calendar disabled")
    days = {date.fromisoformat(r["date"]): r for r in cal["days"]}
    row = days[day]
    if not row["enabled"]:
        return {"due":False,"reason":"closed"}
    start, end = [datetime.combine(day, wall_time.fromisoformat(row[k]), WVC_TZ)
                  for k in ("start_local","end_local")]
    require(start < end,"invalid working hours")
    noon = now.replace(hour=12,minute=0,second=0,microsecond=0)
    target = max(start,noon) if end > noon+timedelta(minutes=30) else start
    sunday = day+timedelta(days=6-day.weekday())
    if sunday.year != day.year:
        other = load(sunday.year)
        require(cal["revision"]==other["revision"],"calendar changed")
        days.update({date.fromisoformat(r["date"]): r for r in other["days"]})
    last = not any(days[day+timedelta(days=n)]["enabled"] for n in range(1,7-day.weekday()))
    return {"due":target<=now<end-timedelta(minutes=5),"target":target.isoformat(),"weekly":last}


def current(tier, now):
    root=ROOT/tier
    if not root.is_dir():
        return False
    for p in root.iterdir():
        if STAMP.fullmatch(p.name) and datetime.strptime(p.name,"%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).astimezone(WVC_TZ).date()==now.date() and (p/"COMPLETE").is_file():
            d=verify_set(p)
            require(d["backup_id"]==p.name and d["tier"]==tier,"inconsistent backup")
            return True
    return False


def prune(tier):
    root=ROOT/tier
    paths=sorted(p for p in root.iterdir() if STAMP.fullmatch(p.name) and p.is_dir()
                 and not p.is_symlink() and (p/"COMPLETE").is_file())
    for p in paths[:-KEEP[tier]]:
        doc=verify_set(p)
        require(doc["backup_id"]==p.name and doc["tier"]==tier, "refuse unexpected backup")
        require({f.name for f in p.iterdir()}=={"COMPLETE","archive.tar.gz.age","manifest.json","manifest.sha256"},
                "unexpected files, manual retention required")
        shutil.rmtree(p)


def run(mode):
    os.umask(0o077)
    with LOCK.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        now=datetime.now(WVC_TZ)
        if mode in ("plan","scheduled"):
            load=runpy.run_path("/usr/local/libexec/wvc-autostart-gate.py")["fetch_calendar"]
            action=plan(now,load)
            if mode=="plan" or not action["due"]:
                return action
        verify_nas()
        stamp=now.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        if mode=="scheduled":
            result={}
            if not current("daily",now):
                result["daily"]=backup_daily(stamp)
            prune("daily")
            if action["weekly"]:
                if not current("weekly",now):
                    result["weekly"]=backup_weekly(stamp)
                prune("weekly")
            return {"status":"PASS", "created":result}
        if mode=="check":
            doc=verify_set(latest("daily"))
            return {"status":"PASS","id":doc["backup_id"],"completed":doc["completed_utc"]}
        require(mode=="pilot","invalid mode")
        return backup_daily(stamp)


if __name__=="__main__":
    try:
        print(json.dumps(run(sys.argv[1])))
    except Exception as exc:
        print("<3>WVC NAS backup FAIL", type(exc).__name__, str(exc), file=sys.stderr)
        sys.exit(1)
