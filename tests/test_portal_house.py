"""The page for us, who run the business: who gets in, what it shows and never shows, and what can be done there."""
import json
import sqlite3
import time

import pytest
from starlette.testclient import TestClient

from portal import house as hs
from portal import whatsapp as w
from portal.app import create
from tests import portal_script as story
from tests.test_portal import office, until
from tests.test_portal_whatsapp import KEY, SECRET, Gateway, add, hired

LONG = "long enough"


@pytest.fixture
def at(tmp_path, monkeypatch):
    """(office, our web, the customer's web, the customer's employee, gateway)"""
    monkeypatch.setattr(w, "TOGETHER", 0)
    o = office(tmp_path, key="k" * 32, invite="word")
    o.whatsapp.ask = g = Gateway()
    app = create(o, watch=False)
    with TestClient(app) as us:
        them = TestClient(app)
        for c, name in ((us, "Us"), (them, "Carmel")):
            assert c.post("/api/signup", json={"company": name, "email": f"{name}@site.test", "password": LONG, "invite": "word"}).status_code == 200
        o.store.set_house(o.store._one("select id from accounts where company='Us'")["id"])
        eid = hired(o)
        o.store._do("update employees set account=(select id from accounts where company='Carmel') where id=?", eid)
        yield o, us, them, eid, g


def theirs(o):
    return o.store._one("select id from accounts where company='Carmel'")["id"]


def test_only_our_own_admins_get_in(at):
    o, us, them, _, _ = at
    assert us.get("/api/me").json()["account"]["ours"] is True and them.get("/api/me").json()["account"]["ours"] is False
    ours = o.store.house()
    word = us.post("/api/people", json={"action": "invite", "name": "Tal", "email": "tal@site.test", "role": "user"}).json()["word"]
    user = TestClient(us.app)
    assert user.post("/api/join", json={"word": word, "password": LONG}).status_code == 200
    for c, code in ((them, 404), (user, 403), (TestClient(us.app), 401)):
        for r in (c.get("/api/house"), c.get(f"/api/house/{ours}"), c.get(f"/api/house/{theirs(o)}"), c.post("/api/house", json={"action": "pause", "id": theirs(o), "on": True})):
            assert r.status_code == code
    assert not o.store.paused(theirs(o)) and us.get("/api/house").status_code == 200
    o.store.set_house("")                                  # nobody was named: it is closed to all
    assert us.get("/api/house").status_code == 404 and them.get("/api/house").status_code == 404
    assert us.get("/api/house/nobody").status_code == 404


def test_it_shows_numbers_and_never_what_was_said(at):
    o, us, _, eid, _ = at
    aid = theirs(o)
    o.receive(eid, "SECRET-WORDS about a salary", person=aid)
    until(lambda: o.store.messages(eid, room=aid)[-1]["status"] == "done")
    o.receive(eid, "break", person=aid)
    until(lambda: o.store.messages(eid, room=aid)[-1]["status"] == "failed")
    n = o.store.begin_night(eid)
    o.store.end_night(n, "failed", {"summary": "SECRET-NIGHT"})
    home = o.settings.data / "employees" / eid
    db = sqlite3.connect(home / "state.db")
    db.execute("create table sessions(started_at real, estimated_cost_usd real)")
    db.executemany("insert into sessions values(?,?)", [(time.time(), 2.5), (time.time() - 40 * 86400, 100)])
    db.commit()
    db.close()
    o.store._do("delete from usage")
    o.store.used(eid, "night", 1_000_000, 100_000)         # 3 + 1.5 dollars
    o.store.used(eid, "chat", 9_000_000, 9_000_000)        # already in what Hermes counted
    seen, one = us.get("/api/house"), us.get(f"/api/house/{aid}")
    c = next(c for c in seen.json()["customers"] if c["company"] == "Carmel")
    assert c["week"] == 2 and c["cost"] == 7.0 and c["employees"] == 1 and {x["what"] for x in c["wrong"]} == {"answers:1", "night"}
    e = one.json()["employees"][0]
    assert e["cost"] == 7.0 and e["week"] == 2 and e["last"] > 0 and one.json()["people"][0]["seen"] > 0
    know = [i["text"] for i in o.store.employee(eid)["knowledge"]] + [i["text"] for i in o.store.shared(aid)]
    for r in (seen, one):
        assert "SECRET" not in r.text and KEY not in r.text and SECRET not in r.text and "sealed" not in r.text and "password" not in r.text
        assert know and not any(json.dumps(x, ensure_ascii=False)[1:-1] in r.text for x in know)


def test_a_new_customer_opens_their_company_with_a_link(at):
    o, us, _, _, _ = at
    ask = {"action": "open", "company": "New [Co]", "name": "Dana", "email": "Dana@new.test"}
    first = us.post("/api/house", json=ask).json()["word"]
    word = us.post("/api/house", json=ask).json()["word"]            # the second link ends the first
    new = TestClient(us.app)
    assert new.post("/api/join", json={"word": first}).status_code == 404
    assert [x["company"] for x in us.get("/api/house").json()["waiting"]] == ["New Co"]
    assert new.post("/api/join", json={"word": word}).json() == {"company": "New Co", "name": "Dana", "email": "dana@new.test", "kind": "open"}
    assert new.post("/api/join", json={"word": word, "password": "short"}).status_code == 400
    assert new.post("/api/join", json={"word": word, "password": LONG}).status_code == 200
    me = new.get("/api/me").json()["account"]
    assert (me["company"], me["admin"], me["ours"], me["about"]["you"]) == ("New Co", True, False, "Dana")
    assert TestClient(us.app).post("/api/join", json={"word": word, "password": LONG}).status_code == 404      # once
    assert us.get("/api/house").json()["waiting"] == [] and us.post("/api/house", json=ask).status_code == 400          # has an account now
    for bad in ({"company": ""}, {"name": " "}, {"email": "nope"}):
        assert us.post("/api/house", json={**ask, "email": "x@new.test", **bad}).status_code == 400
    late = us.post("/api/house", json={**ask, "email": "y@new.test"}).json()["word"]
    us.post("/api/house", json={"action": "close", "id": us.get("/api/house").json()["waiting"][0]["id"]})
    assert new.post("/api/join", json={"word": late}).status_code == 404


def test_a_link_for_a_new_password(at):
    o, us, them, _, _ = at
    aid, new = theirs(o), TestClient(us.app)
    word = us.post("/api/house", json={"action": "password", "id": aid}).json()["word"]
    assert them.get("/api/me").json()["account"]                      # nothing happens until it is used
    assert new.post("/api/join", json={"word": word}).json()["kind"] == "password"
    assert new.post("/api/join", json={"word": word, "password": "another one"}).status_code == 200
    assert them.get("/api/me").json()["account"] is None              # logged out everywhere else
    assert them.post("/api/login", json={"email": "carmel@site.test", "password": LONG}).status_code == 400 or not them.get("/api/me").json()["account"]
    assert them.post("/api/login", json={"email": "carmel@site.test", "password": "another one"}).status_code == 200
    assert new.post("/api/join", json={"word": word, "password": LONG}).status_code == 404
    got = us.get(f"/api/house/{aid}")
    assert got.status_code == 200, got.text
    did = got.json()["did"]
    assert [d["act"] for d in did] == ["password"] and did[0]["who"]
    assert us.post("/api/house", json={"action": "password", "id": o.store.house()}).status_code == 400       # not each other's
    pid = o.store.invite(aid, "Gil", "gil@site.test", phone="972521111111") and next(p["id"] for p in o.store.people(aid) if p["name"] == "Gil")
    assert us.post("/api/house", json={"action": "password", "id": pid}).status_code == 400                   # never opened the invitation
    late = us.post("/api/house", json={"action": "password", "id": aid}).json()["word"]
    o.store._do("update links set expires=?", time.time() - 1)
    assert new.post("/api/join", json={"word": late}).status_code == 404


def test_a_customer_on_hold_and_back(at):
    o, us, them, eid, _ = at
    aid, do = theirs(o), lambda on, id=None: us.post("/api/house", json={"action": "pause", "id": id or theirs(o), "on": on})
    o.receive(eid, "Hello", person=aid)
    until(lambda: o.store.messages(eid, room=aid)[-1]["status"] == "done")
    before = len(o.store.messages(eid, room=aid))
    o.store._do("insert into planned(employee,job,text,at,repeat,due,created,room,email) values(?,0,'x','','once',?,?,?,0)", eid, time.time() + 1000, time.time(), aid)
    assert do(True).status_code == 200 and o.store.employee(eid)["status"] == "paused"
    with pytest.raises(ValueError, match="on hold"):
        o.receive(eid, "Are you there?", person=aid)
    with pytest.raises(ValueError, match="on hold"):
        o.hire(aid, {})
    assert them.get("/api/me").json()["account"]["paused"] is True and them.get(f"/api/employees/{eid}").status_code == 200
    assert not o.due(o.store.employee(eid)) and len(o.store.messages(eid, room=aid)) == before
    o.store._do("update planned set due=?", time.time() - 5)
    o.ring(False)
    assert len(o.store.messages(eid, room=aid)) == before
    assert do(False).status_code == 200 and o.store.employee(eid)["status"] == "working"
    o.ring(False)                                                       # what was planned for the time in between is skipped
    assert len(o.store.messages(eid, room=aid)) == before
    o.receive(eid, "And now?", person=aid)
    until(lambda: o.store.messages(eid, room=aid)[-1]["status"] == "done")
    assert [d["act"] for d in o.store.did(aid)] == ["resumed", "paused"]
    assert do(True, o.store.house()).status_code == 400 and do(True, "nobody").status_code == 400 and do("yes").status_code == 400


def test_someone_still_getting_ready_is_not_started_by_a_pause(at):
    o, us, _, _, _ = at
    aid = theirs(o)
    new = o.hire(aid, story.ANSWERS)
    until(lambda: o.store.employee(new)["status"] == "review")
    o.pause(aid, True)
    with pytest.raises(ValueError, match="on hold"):
        o.start(new)
    o.pause(aid, False)
    assert o.store.employee(new)["status"] == "review"


def test_our_whatsapp_numbers(at):
    o, us, _, eid, g = at
    line = add(o)
    o.store.take_line(line, eid)
    got = us.get("/api/house").json()["lines"]
    assert [(x["number"], x["state"], x["company"]) for x in got] == [("972500000001", "on", "Carmel")]
    o.whatsapp.ask = lambda *a, **k: {"state": "needs_attention"}
    assert us.get("/api/house").json()["lines"][0]["state"] == "on"                  # a minute is short enough

    def later(monkey=hs):
        monkey.LOOK, was = 0, monkey.LOOK
        try:
            return us.get("/api/house").json()
        finally:
            monkey.LOOK = was
    now = later()
    assert now["lines"][0]["state"] == "off" and {"employee": o.store.employee(eid)["profile"]["name"], "what": "line"} in next(c for c in now["customers"] if c["company"] == "Carmel")["wrong"]
    o.whatsapp.ask = g
    word = us.post("/api/house", json={"action": "line", "url": "https://gateway.example", "number": "+972 50-000-0002"}).json()["word"]
    assert o.whatsapp.new_line(word)
    new = next(x for x in us.get("/api/house").json()["lines"] if x["state"] == "waiting")
    assert us.post("/api/house", json={"action": "unline", "id": line}).status_code == 400             # one that works stays
    assert us.post("/api/house", json={"action": "unline", "id": new["id"]}).status_code == 200 and len(o.store.all_lines()) == 1
    assert us.post("/api/house", json={"action": "line", "url": "http://gateway.example", "number": "1"}).status_code == 400
    assert us.post("/api/house", json={"action": "else"}).status_code == 400
