"""What everything cost, by day, company and employee; and a company that is deleted: nothing of it stays, nothing of another one goes, and what it cost is still known."""
import os
import sqlite3
import time

import pytest

pytest.importorskip("mcp")
pytest.importorskip("cryptography")
from starlette.testclient import TestClient

from portal import costs as c
from portal.app import create
from tests.test_portal import hired, until
from tests.test_portal_house import LONG, at, theirs  # noqa: F401
from tests.test_portal_whatsapp import add

DAY = 86400
NOON = c.datetime(2026, 12, 20, 12, tzinfo=c.ZONE).timestamp()


def spoke(o, eid, *rows):
    """Hermes's own totals: (conversation, when it began, dollars so far)"""
    db = sqlite3.connect(o.settings.data / "employees" / eid / "state.db")
    db.execute("create table if not exists sessions(id text primary key, started_at real, estimated_cost_usd real)")
    db.executemany("insert or replace into sessions values(?,?,?)", rows)
    db.commit()
    db.close()


@pytest.fixture
def two(at):
    """(office, our web, company, its employee, another company, its employee), all there for three days, on the 20th at noon"""
    o, us, _, a, _ = at
    b = hired(o)
    o.store._do("delete from usage")
    o.store._do("delete from bills")
    o.store._do("delete from spent")
    o.store._do("update employees set created=?", NOON - 2 * DAY)
    o.store._do("update accounts set created=?", NOON - 2 * DAY)
    return o, us, theirs(o), a, o.store.employee(b)["account"], b


def test_every_dollar_is_counted_once_on_its_own_day(two):
    o, _, one, a, _, _ = two
    spoke(o, a, ("mon", NOON - DAY, 2.0), ("tue", NOON, 1.0))
    o.store._do("insert into usage(employee,kind,tokens_in,tokens_out,created) values(?,'night',1000000,0,?),(?,'chat',9000000,0,?),(?,'voice',60,0,?),(?,'site',0,1000000,?)", a, NOON - DAY, a, NOON, a, NOON, one, NOON)
    for _ in range(3):
        o.costs.count(NOON)
    spoke(o, a, ("mon", NOON - DAY, 2.5))                             # yesterday's conversation goes on today
    o.costs.count(NOON + 60)
    got = {(r["day"], r["employee"], r["part"]): round(r["usd"], 4) for r in o.store.ask_all("select * from spent where account=? and part!='server'", one)}
    assert got == {("2026-12-19", a, "work"): 2.0, ("2026-12-20", a, "work"): round(1.5 + 60 * c.HEARD, 4), ("2026-12-19", a, "learning"): 3.0, ("2026-12-20", "", "learning"): 15.0}


def test_the_server_is_shared_by_whoever_works_on_that_day(two):
    o, _, one, a, other, b = two
    o.store._do("update employees set created=? where id=?", NOON - DAY, b)
    o.costs.count(NOON)
    a_day = sum(round(m, 2) for _, m in c.SERVER) * 12 / 365
    got = lambda: {(r["day"], r["employee"]): r["usd"] for r in o.store.ask_all("select * from spent where part='server'")}
    assert got() == pytest.approx({("2026-12-18", a): a_day, ("2026-12-19", a): a_day / 2, ("2026-12-19", b): a_day / 2, ("2026-12-20", a): a_day / 4, ("2026-12-20", b): a_day / 4})
    o.store.remove(b)
    o.costs.count(NOON + DAY / 4)                                       # let go at noon: paid for the morning
    o.costs.count(NOON + DAY)
    assert got()["2026-12-20", b] == pytest.approx(a_day / 4) and got()["2026-12-20", a] == pytest.approx(a_day * 3 / 4) and got()["2026-12-21", a] == pytest.approx(a_day / 2)
    o.store._do("update accounts set email='x@try.example' where id=?", one)                   # a company that is only a test pays nothing for it
    o.costs.count(NOON + 2 * DAY)
    assert got()["2026-12-22", ""] == pytest.approx(a_day / 2)


def test_a_report_from_a_day_until_today(two, monkeypatch):
    o, us, one, a, other, b = two
    monkeypatch.setattr(c.time, "time", lambda: NOON)
    spoke(o, a, ("x", NOON - 2 * DAY, 4.0), ("y", NOON, 1.0))
    spoke(o, b, ("z", NOON - DAY, 7.0))
    get = lambda q="": us.get("/api/house/costs" + q).json()
    o.store._do("update owner_logins set expires=?", NOON + DAY)
    all_ = get()
    assert (all_["first"], all_["from"], all_["to"], len(all_["times"])) == ("2026-12-18", "2026-12-18", "2026-12-20", 3)
    assert all_["total"]["work"] == 12 and all_["total"]["total"] == pytest.approx(sum(x["total"] for x in all_["companies"]), abs=.001) == pytest.approx(sum(x["total"] for x in all_["times"]), abs=.001)
    assert [x["id"] for x in all_["companies"]] == [other, one] and all_["companies"][1]["employees"][0]["id"] == a and all_["companies"][0]["employees"][0]["server"] > 0
    late = get("?from=2026-12-20")
    assert late["total"]["work"] == 1 and [x["at"] for x in late["times"]] == ["2026-12-20"]
    assert [(x["at"], x["work"]) for x in get("?by=month")["times"]] == [("2026-12", 12)] and [x["at"] for x in get("?by=year")["times"]] == ["2026"]
    mine = get(f"?customer={one}")
    assert mine["total"]["work"] == 5 and [x["id"] for x in mine["companies"]] == [one] and other not in str(mine) and not mine["bills"]
    assert us.get("/api/house/costs?from=nope").status_code == us.get("/api/house/costs?by=hour").status_code == 400
    assert get("?from=2020-01-01")["from"] == "2026-12-18" and get("?from=2030-01-01")["from"] == "2026-12-20"
    assert TestClient(us.app).get("/api/house/costs").status_code == 401


def test_something_else_we_pay_for_every_month(two, monkeypatch):
    o, us, *_ = two
    monkeypatch.setattr(c.time, "time", lambda: NOON)
    o.store._do("update owner_logins set expires=?", NOON + DAY)
    o.costs.count(NOON)
    do = lambda **x: us.post("/api/house", json=x).status_code
    before = o.costs.report()["total"]["server"]
    for bad in ({"name": ""}, {"monthly": "-1"}, {"monthly": "a lot"}, {"since": "2026-12-01"}, {"since": "soon"}):
        assert do(**{"action": "bill", "name": "WhatsApp", "monthly": "36.5", "since": "2026-12-19", **bad}) == 400
    assert do(action="bill", name="WhatsApp", monthly="$36.5", since="2026-12-19") == 200
    assert o.costs.report()["total"]["server"] == pytest.approx(before + 1.2 * 1.5, abs=.001)              # yesterday, and today until noon
    new = o.costs.bills()[3]
    assert do(action="unbill", id=new["id"]) == 200 and o.costs.bills()[3]["until"] == "2026-12-19"
    assert o.costs.report()["total"]["server"] == pytest.approx(before + 1.2, abs=.001)


def test_where_the_month_is_going(two):
    o, _, one, a, _, _ = two
    for n in range(1, 6):
        o.store._do("insert into spent values(?,?,?,'work',2)", c.day_of(NOON - n * DAY), one, a)
    got = o.costs.ahead(one, NOON)
    assert got["month"] == 10 and got["ahead"] == 10 + 2 * 12          # today, and eleven days more
    assert not o.costs.jumped(one, NOON)
    o.store._do("insert into spent values('2026-12-20',?,?,'work',9)", one, a)
    assert o.costs.jumped(one, NOON) and o.costs.ahead(one, NOON)["today"] == 9


def rows(o, but=()):
    return {t["name"]: sorted(map(str, o.store._all(f"select * from {t['name']}"))) for t in o.store._all("select name from sqlite_master where type='table'") if t["name"] not in but}


def files(o, id_):
    return [p for p, ds, fs in os.walk(o.settings.data) for x in [p, *fs] if id_ in x]


def test_a_company_is_deleted_whole_and_no_other_is_touched(at):
    o, us, them, a, _ = at
    aid, b = theirs(o), hired(o)
    other = o.store.employee(b)["account"]
    o.store.tell(other, {"business": "OTHER-BUSINESS"})
    line = add(o)
    o.store.take_line(line, a)
    o.store.came(line, 1, "111@s.whatsapp.net", {"text": "LEFT-BEHIND"})
    gil = o.store.join(o.store.invite(aid, "Gil", "gil@site.test", phone="972521111111"), LONG)
    o.store.log_in(gil)
    o.store.invite(aid, "Ron", "ron@site.test")
    o.store.connect(aid + "+books", "x@site.test", ["books"], "sealed")
    o.store.sign(aid, a, gil, "deal.pdf", time.time(), "1", "2")
    o.store.used(aid, "site", 1000, 1000)
    o.receive(a, "LEFT-BEHIND", person=aid)
    until(lambda: o.store.messages(a, room=aid)[-1]["status"] == "done")
    (o.settings.data / "companies" / aid / "files").mkdir(parents=True, exist_ok=True)
    (o.settings.data / "companies" / aid / "files" / "a.txt").write_text("x")
    second = o.hire(aid, o.store.employee(a)["answers"], "Asia/Jerusalem")
    until(lambda: o.store.employee(second)["status"] == "review")
    o.costs.count()
    paid = o.costs.report(account=aid)["total"]["total"]
    there = {t: [r for r in all_ if other in r or b in r] for t, all_ in rows(o, ("spent",)).items()}
    ask = lambda name, id_=aid: us.post("/api/house", json={"action": "delete", "id": id_, "name": name})
    assert ask("carmel").status_code == ask("").status_code == ask("Carmel", other).status_code == 400 and o.store.employee(a)
    assert them.post("/api/house", json={"action": "delete", "id": aid, "name": "Carmel"}).status_code == 401
    assert ask("Carmel").status_code == 200
    left = rows(o, ("spent", "payers", "house_log"))
    assert [t for t, all_ in left.items() for r in all_ if any(x in r for x in (aid, a, second, gil, "LEFT-BEHIND", "site.test"))] == ["lines"]          # the number was theirs: no other company gets it
    assert not files(o, aid) and not files(o, a) and not files(o, second) and files(o, b)
    assert {t: [r for r in all_ if other in r or b in r] for t, all_ in rows(o, ("spent",)).items()} == there and o.store.free_line(other) is None
    assert them.get("/api/me").json()["account"] is None and us.get(f"/api/house/customer/{aid}").status_code == 404
    seen = us.get("/api/house").json()
    assert aid not in str(seen["customers"]) and other in str(seen["customers"]) and seen["lines"][0]["kept"] == "Carmel"
    gone = next(x for x in us.get("/api/house/costs").json()["companies"] if x["id"] == aid)
    assert gone["gone"] and gone["name"] == "Carmel" and gone["total"] >= paid > 0 and all(e["name"] and e["gone"] for e in gone["employees"] if e["id"])
    o.receive(b, "Still here?", person=other)
    until(lambda: o.store.messages(b, room=other)[-1]["status"] == "done")


def test_not_while_someone_is_getting_ready(at):
    o, us, _, a, _ = at
    o.store._do("update employees set status='writing' where id=?", a)
    assert us.post("/api/house", json={"action": "delete", "id": theirs(o), "name": "Carmel"}).status_code == 400 and o.store.employee(a) and not o.store.paused(theirs(o))


def test_our_own_key_deletes_only_what_was_opened_to_try_something(at):
    import dataclasses
    o, _, _, a, _ = at
    o.settings = dataclasses.replace(o.settings, staff_key="staff")
    web, aid = TestClient(create(o, watch=False)), theirs(o)
    ask = lambda key="staff": web.request("DELETE", f"/staff/companies/{aid}", headers={"Authorization": "Bearer " + key}, json={}).status_code
    assert ask() == 404 and o.store.employee(a)
    o.store._do("update accounts set email='x@try.example' where id=?", aid)
    assert ask("wrong") == 404 and o.store.employee(a)
    assert ask() == 200 and not o.store.employee(a) and not files(o, aid)
