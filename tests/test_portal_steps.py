"""The form of the database; that a deletion forgets no table; and what the server does for itself beside the portal (deploy/ops.py)."""
import importlib.util
import json
import os
import sqlite3
import tarfile
import time
from pathlib import Path

import pytest

pytest.importorskip("mcp")
pytest.importorskip("cryptography")
from starlette.testclient import TestClient

from portal import steps
from portal.app import create
from portal.store import JSON_COLUMNS, Store
from tests.test_portal import hired, office

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("ops", ROOT / "deploy" / "ops.py")
ops = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ops)

OURS = {"spent", "counted", "payers", "bills", "house_log"}           # what it cost us and what we did there stays (Store.remove_company)


def test_every_step_runs_once_and_a_newer_database_is_left_alone(tmp_path, monkeypatch):
    ran = []
    Store(tmp_path / "a.db").close()
    monkeypatch.setattr(steps, "STEPS", [*steps.STEPS, lambda db: (ran.append(1), steps.add(db, "accounts", "hat", "green"))])
    for _ in range(2):
        st = Store(tmp_path / "a.db")
        st.sign_up("A", f"{time.time()}@a.example", "long enough")
        assert st._one("select hat from accounts")["hat"] == "green"
        st.close()
    assert ran == [1]
    monkeypatch.undo()
    with pytest.raises(RuntimeError, match="newer version"):
        Store(tmp_path / "a.db")


def test_a_step_that_fails_leaves_everything_as_it_was(tmp_path, monkeypatch):
    Store(tmp_path / "a.db").close()

    def half(db):
        db.execute("insert into bills(name,monthly,since) values('x',1,'2026-01-01')")
        raise ValueError("no")
    monkeypatch.setattr(steps, "STEPS", [*steps.STEPS, half])
    with pytest.raises(ValueError):
        Store(tmp_path / "a.db")
    monkeypatch.undo()
    assert Store(tmp_path / "a.db")._all("select * from bills") == []


def test_no_table_is_forgotten_when_a_company_is_deleted(tmp_path):
    """One row in every table there is, with this company's ids wherever they fit. Afterwards none of them stands anywhere."""
    o = office(tmp_path)
    eid = hired(o)
    aid = o.store.employee(eid)["account"]
    who, mail, line, folder = aid, o.store.person(aid)["email"], "line-of-theirs", "folder-of-theirs"
    db = o.store._db
    tables = [r[0] for r in db.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'")]
    ids = {"employee": eid, "account": aid, "person": who, "line": line, "folder": folder, "email": mail, "whom": who}
    for t in tables:
        if t in ("accounts", "people", "employees", "owners", "owner_logins", "ours", *OURS):
            continue
        row = {}
        for c in db.execute(f"pragma table_info({t})").fetchall():
            if c["name"] == "id" and t in ("lines", "folders"):
                row["id"] = {"lines": line, "folders": folder}[t]
            elif c["name"] == "owner":
                row["owner"] = eid if t == "folders" else who
            elif c["name"] in ids:
                row[c["name"]] = ids[c["name"]]
            elif c["type"].lower() in ("integer", "real") and not c["pk"] or c["notnull"] and c["dflt_value"] is None or t == "lines" and c["name"] == "own":
                row[c["name"]] = "[]" if c["name"] in JSON_COLUMNS else 7 if c["type"].lower() in ("integer", "real") else "x"
        if t == "connections":
            row["secret"] = ""                                          # nothing to open here, only a row to delete
        assert db.execute(f"insert into {t}({','.join(row)}) values({','.join('?' * len(row))})", list(row.values())).rowcount == 1, t
    db.commit()
    o.close_company(aid)
    left = []
    for t in tables:
        if t not in OURS:
            for r in db.execute(f"select * from {t}").fetchall():
                left += [(t, k) for k in r.keys() if any(x in str(r[k]) for x in (eid, aid, mail))]
    assert left == []


def test_health(tmp_path):
    with TestClient(create(office(tmp_path), watch=False)) as c:
        assert c.get("/health").json() == {"ok": True}


# ---- beside the portal ----

def test_a_backup_opens_again_also_while_someone_writes(tmp_path):
    o = office(tmp_path / "data")
    eid = hired(o)
    home = tmp_path / "data" / "employees" / eid
    (home / "work").mkdir(parents=True, exist_ok=True)
    (home / "work" / "prices.txt").write_text("120")
    (home / "link").symlink_to("/etc/hostname")
    (tmp_path / "data" / "scan").mkdir(exist_ok=True)
    (tmp_path / "data" / "scan" / "x").write_text("x")
    o.store._do("insert into bills(name,monthly,since) values('written a moment ago',1,'2026-01-01')")                   # still beside the database (wal)
    got = ops.pack(tmp_path / "data", tmp_path / "all.tar.gz")
    assert got["databases"] >= 1 and got["files"] > 2
    with tarfile.open(tmp_path / "all.tar.gz") as t:
        t.extractall(tmp_path / "again", filter="tar")
    back = tmp_path / "again" / "data"
    assert (back / "employees" / eid / "work" / "prices.txt").read_text() == "120" and not (back / "scan").exists()
    assert os.readlink(back / "employees" / eid / "link") == "/etc/hostname" and not list(back.glob("*-wal"))
    st = Store(back / "portal.db")
    assert st.employee(eid)["id"] == eid and st._one("select name from bills")["name"] == "written a moment ago"
    assert oct((back / "portal.db").stat().st_mode)[-3:] == "600"


def test_only_what_belongs_to_nobody_is_tidied(tmp_path):
    o = office(tmp_path)
    eid = hired(o)
    aid = o.store.employee(eid)["account"]
    old = time.time() - 3 * 86400
    for name in (f"employees/{eid}", f"companies/{aid}", "employees/" + "a" * 16, "desks/" + "b" * 16, "companies/" + "c" * 16, "employees/notes"):
        (tmp_path / name / "x").mkdir(parents=True, exist_ok=True)
        os.utime(tmp_path / name, (old, old))
    (tmp_path / "employees" / ("d" * 16)).mkdir()                       # of today
    assert sorted(ops.tidy(tmp_path)) == ["companies/" + "c" * 16, "desks/" + "b" * 16, "employees/" + "a" * 16]
    assert (tmp_path / "employees" / eid).exists() and (tmp_path / "companies" / aid).exists() and (tmp_path / "employees" / "notes").exists()
    o.store._do("delete from employees")
    assert ops.tidy(tmp_path) == []                                     # an empty list is no reason to delete everyone


def test_what_is_wrong_is_said_once_and_when_it_is_over(tmp_path, monkeypatch):
    monkeypatch.setattr(ops, "STATE", tmp_path / "ops")
    o = office(tmp_path)
    eid = hired(o)
    now = time.time()
    ops.note("backup", {"at": now})
    fine = dict(alive=True, now=now, disk=.5, free=.5, restarts=1, before={"restarts": 1})
    assert ops.wrong(tmp_path, **fine) == []
    assert ops.wrong(tmp_path, **{**fine, "disk": .9, "free": .01, "restarts": 2, "alive": False}) == ["silent", "disk", "memory", "restarts"]
    assert ops.wrong(tmp_path, **{**fine, "now": now + 31 * 3600}) == ["backup"]
    o.store._do("insert into messages(employee,who,text,status,created) values(?,'employee','','failed',?)", eid, now)
    assert ops.wrong(tmp_path, **fine) == ["answers"]
    say, over, told = ops.news(["disk"], {}, now)
    assert (say, over) == (["disk"], [])
    assert ops.news(["disk"], told, now + 3600)[0] == [] and ops.news(["disk"], told, now + 25 * 3600)[0] == ["disk"]
    assert ops.news([], told, now + 60) == ([], ["disk"], {})
    assert set(ops.SAYS) >= {"silent", "disk", "memory", "restarts", "backup", "answers", "nights"}


def test_the_email_says_nothing_about_a_customer(tmp_path, monkeypatch):
    sent = []
    fake = type("Aws", (), {"publish": lambda self, **k: sent.append(k), "put_metric_data": lambda self, **k: sent.append(k)})()
    monkeypatch.setattr(ops, "STATE", tmp_path / "ops")
    monkeypatch.setattr(ops, "DATA", tmp_path)
    monkeypatch.setattr(ops, "client", lambda name: fake)
    monkeypatch.setattr(ops, "answers", lambda url: False)
    monkeypatch.setattr(ops, "restarted", lambda: 0)
    monkeypatch.setenv("PORTAL_TROUBLE", "topic")
    eid = hired(office(tmp_path))
    ops.watch()
    ops.watch()
    mails = [s for s in sent if "Message" in s]
    assert len(mails) == 1 and mails[0]["Subject"].isascii() and eid not in json.dumps(mails)
    assert [s["MetricData"][0]["Value"] for s in sent if "MetricData" in s] == [0, 0]


def test_the_backup_of_a_database_is_no_copy_of_the_bare_file(tmp_path):
    db = sqlite3.connect(tmp_path / "x.db")
    db.execute("pragma journal_mode=wal")
    db.execute("create table a(b)")
    db.commit()
    assert ops.is_database(tmp_path / "x.db") and not ops.is_database(tmp_path / "nothing.db")
