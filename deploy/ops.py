"""What the server does for itself beside the portal, as programs of their own: they also run when the portal doesn't.

    ops.py backup    every night: a copy of everything, outside this server (as the portal's user)
    ops.py watch     every five minutes: does it work? If not, we get an email (as the portal's user)
    ops.py tidy      after the backup: folders of employees and companies that no longer exist (as root)
"""
import json
import os
import re
import shutil
import sqlite3
import sys
import tarfile
import tempfile
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(os.environ.get("PORTAL_DATA", "/var/lib/portal/data"))
STATE = Path(os.environ.get("PORTAL_OPS", "/var/lib/portal/ops"))
REGION = os.environ.get("AWS_REGION", "us-east-1")
KEYS = "PORTAL_KEY", "PORTAL_INVITE", "PORTAL_STAFF_KEY", "PORTAL_GOOGLE_SETUP", "PORTAL_SITE"      # /etc/portal.env: without PORTAL_KEY nobody's connections open again
SKIP = {"scan", "browsers"}                              # made anew when they are needed
HOUR = 3600


def client(name: str):
    import boto3
    from botocore.config import Config
    return boto3.client(name, region_name=REGION, config=Config(connect_timeout=10, read_timeout=60, retries={"max_attempts": 4}))


def note(name: str, value: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    new = STATE / f"{name}.new"
    new.write_text(json.dumps(value))
    new.replace(STATE / f"{name}.json")


def noted(name: str) -> dict:
    try:
        return json.loads((STATE / f"{name}.json").read_text())
    except (OSError, ValueError):
        return {}


# ---- backup ----

def is_database(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(16) == b"SQLite format 3\0"
    except OSError:
        return False


def copy_of(database: Path, to: Path) -> None:
    """A database is copied through SQLite itself: a copy of the bare file, while someone writes, may not open again."""
    old = sqlite3.connect(f"file:{database}?mode=ro", uri=True, timeout=30)
    new = sqlite3.connect(to)
    try:
        old.backup(new)
    finally:
        new.close()
        old.close()


def pack(data: Path, to: Path) -> dict:
    """Everything in one file. -> how many files, and how many databases among them"""
    files = databases = 0
    with tempfile.TemporaryDirectory(dir=to.parent) as tmp, tarfile.open(to, "w:gz", compresslevel=6) as tar:
        for at, folders, names in os.walk(data):
            here = Path(at)
            if here == data:
                folders[:] = [f for f in folders if f not in SKIP]
            tar.add(here, arcname=str(here.relative_to(data.parent)), recursive=False)
            for name in names:
                path, inside = here / name, str((here / name).relative_to(data.parent))
                if path.is_symlink():
                    tar.add(path, arcname=inside, recursive=False)
                    continue
                if not path.is_file() or re.search(r"\.db-(wal|shm|journal)$", name):         # sockets; and what belongs to a database is in its copy
                    continue
                try:
                    if name.endswith(".db") and is_database(path):
                        copy_of(path, Path(tmp) / "copy.db")
                        info = tar.gettarinfo(Path(tmp) / "copy.db", arcname=inside)
                        info.mode, info.mtime = path.stat().st_mode & 0o777, int(path.stat().st_mtime)
                        with open(Path(tmp) / "copy.db", "rb") as f:
                            tar.addfile(info, f)
                        os.unlink(Path(tmp) / "copy.db")
                        databases += 1
                    else:
                        tar.add(path, arcname=inside, recursive=False)
                    files += 1
                except FileNotFoundError:                 # deleted in the meantime
                    continue
    return {"files": files, "databases": databases}


def backup() -> None:
    bucket, began = os.environ["PORTAL_BACKUPS"], time.time()
    with tempfile.TemporaryDirectory() as tmp:
        at = Path(tmp) / "all.tar.gz"
        what = pack(DATA, at)
        if not what["databases"]:
            raise SystemExit("backup: the portal's database is not in it")
        name = f"daily/{datetime.now(timezone.utc):%Y-%m-%d-%H%M}.tar.gz"
        client("s3").upload_file(str(at), bucket, name)
        size = at.stat().st_size
    keys = "\n".join(f"{k}={os.environ[k]}" for k in KEYS if os.environ.get(k))
    client("ssm").put_parameter(Name="/office-portal/keys", Value=keys, Type="SecureString", Overwrite=True)      # apart from the backup: one without the other opens nothing
    note("backup", {"at": time.time(), "name": name, "bytes": size, "seconds": round(time.time() - began), **what})
    print(f"backup: {name}, {size:,} bytes, {what['files']} files")


# ---- tidy ----

def tidy(data: Path = DATA) -> list:
    """What is left of someone who was deleted. Only names that we gave ourselves, only when the database is there and has somebody in it, and not in the first day."""
    db = sqlite3.connect(f"file:{data / 'portal.db'}?mode=ro", uri=True)
    try:
        staff, companies = ({r[0] for r in db.execute(f"select id from {t}")} for t in ("employees", "accounts"))
    finally:
        db.close()
    gone = []
    for where, known in (("employees", staff), ("desks", staff), ("companies", companies)):
        for at in (data / where).iterdir() if known and (data / where).is_dir() else ():
            if re.fullmatch(r"[0-9a-f]{16}", at.name) and at.name not in known and not at.is_symlink() and time.time() - at.stat().st_mtime > 24 * HOUR:
                shutil.rmtree(at, ignore_errors=True)
                gone.append(f"{where}/{at.name}" + (" (not all of it)" if at.exists() else ""))
    print(f"tidy: {', '.join(gone) or 'nothing'}")
    return gone


# ---- watch ----

SAYS = {                                                 # what is wrong -> what the email says
    "silent": "The site doesn't answer. / האתר לא עונה.",
    "disk": "The server's disk is almost full. / הדיסק של השרת כמעט מלא.",
    "memory": "The server is almost out of memory. / הזיכרון של השרת כמעט נגמר.",
    "backup": "There was no backup in the last 30 hours. / לא היה גיבוי ב-30 השעות האחרונות.",
    "answers": "An answer to a customer failed in the last hour. / תשובה ללקוח נכשלה בשעה האחרונה.",
    "nights": "Learning failed last night. / הלמידה של הלילה נכשלה.",
    "restarts": "The portal started again by itself. / האתר נפל ועלה מחדש לבד.",
}
AGAIN = 24 * HOUR                                        # when something stays wrong, it is said again only then


def answers(url: str) -> bool:
    for wait in (0, 5, 10):                              # an update takes a few seconds
        time.sleep(wait)
        try:
            with urllib.request.urlopen(url, timeout=10) as r:
                if r.status == 200 and json.loads(r.read())["ok"]:
                    return True
        except (OSError, ValueError, KeyError):
            pass
    return False


def memory() -> float:
    """How much of it is free, swap included: 0 to 1."""
    got = {k: int(v.split()[0]) for k, v in (line.split(":") for line in Path("/proc/meminfo").read_text().splitlines())}
    return (got["MemAvailable"] + got["SwapFree"]) / (got["MemTotal"] + got["SwapTotal"])


def wrong(data: Path, alive: bool, now: float, disk: float, free: float, restarts: int, before: dict) -> list:
    out = [] if alive else ["silent"]
    out += ["disk"] * (disk > 0.8) + ["memory"] * (free < 0.08)
    if now - noted("backup").get("at", 0) > 30 * HOUR:
        out.append("backup")
    if restarts > before.get("restarts", restarts):
        out.append("restarts")
    try:
        db = sqlite3.connect(f"file:{data / 'portal.db'}?mode=ro", uri=True, timeout=10)
        try:
            for name, table, when, since in (("answers", "messages", "created", HOUR), ("nights", "nights", "started", 12 * HOUR)):
                if db.execute(f"select 1 from {table} where status='failed' and {when}>?", (now - since,)).fetchone():
                    out.append(name)
        finally:
            db.close()
    except sqlite3.Error:
        out.append("silent")
    return list(dict.fromkeys(out))


def news(now_wrong: list, told: dict, now: float) -> tuple:
    """-> (what to say now, what is over, what was told and when)"""
    say = [w for w in now_wrong if now - told.get(w, 0) > AGAIN]
    over = [w for w in told if w not in now_wrong]
    return say, over, {**{w: t for w, t in told.items() if w in now_wrong}, **dict.fromkeys(say, now)}


def restarted() -> int:
    """How often systemd had to start it again after it fell. An update of ours is not counted."""
    import subprocess
    got = subprocess.run(["systemctl", "show", "portal", "-p", "NRestarts", "--value"], capture_output=True, text=True, timeout=10).stdout.strip()
    return int(got) if got.isdigit() else 0


def watch() -> None:
    now, before = time.time(), noted("watch")
    alive = answers(f"http://127.0.0.1:{os.environ.get('PORTAL_PORT', '8000')}/health")
    disk, restarts = shutil.disk_usage(DATA), restarted()
    bad = wrong(DATA, alive, now, disk.used / disk.total, memory(), restarts, before)
    client("cloudwatch").put_metric_data(Namespace="Portal", MetricData=[{"MetricName": "Alive", "Value": 0 if "silent" in bad else 1}])
    say, over, told = news(bad, before.get("told", {}), now)
    if say or [w for w in over if w not in ("answers", "nights", "restarts")]:             # those three pass by themselves
        lines = [SAYS[w] for w in say] + [f"Over / נגמר: {SAYS[w]}" for w in over if w not in ("answers", "nights", "restarts")]
        page = os.environ.get("PORTAL_SITE", "").rstrip("/")
        client("sns").publish(TopicArn=os.environ["PORTAL_TROUBLE"], Subject="Portal: something needs you" if say else "Portal: all is well again",
                              Message="\n".join(lines) + (f"\n\n{page}/#/manage" if page else ""))
    note("watch", {"at": now, "wrong": bad, "told": told, "restarts": restarts})
    print(f"watch: {', '.join(bad) or 'fine'}")


if __name__ == "__main__":
    {"backup": backup, "watch": watch, "tidy": tidy}[sys.argv[1]]()
