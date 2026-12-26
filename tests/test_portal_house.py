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
        assert them.post("/api/signup", json={"company": "Carmel", "email": "Carmel@site.test", "password": LONG, "invite": "word"}).status_code == 200
        assert us.post("/api/house/join", json={"word": o.store.owner_link("Tal", "tal@us.test"), "password": LONG}).status_code == 200
        eid = hired(o)
        o.store._do("update employees set account=(select id from accounts where company='Carmel') where id=?", eid)
        yield o, us, them, eid, g


def theirs(o):
    return o.store._one("select id from accounts where company='Carmel'")["id"]


def test_no_company_gets_in(at):
    """Not the first one, not the one that we opened ourselves to try things: only a login of our own."""
    o, us, them, _, _ = at
    aid = theirs(o)
    word = them.post("/api/people", json={"action": "invite", "name": "Gil", "email": "gil@site.test", "role": "admin"}).json()["word"]
    admin, nobody = TestClient(us.app), TestClient(us.app)
    assert admin.post("/api/join", json={"word": word, "password": LONG}).status_code == 200
    token = them.cookies["portal"]
    for c in (them, admin, nobody, TestClient(us.app, cookies={"manage": token})):
        for r in (c.get("/api/house"), c.get("/api/house/us"), c.get(f"/api/house/customer/{aid}"), c.post("/api/house", json={"action": "pause", "id": aid, "on": True}),
                  c.post("/api/house", json={"action": "owner", "name": "Eve", "email": "eve@site.test"})):
            assert r.status_code == 401
    assert "ours" not in them.get("/api/me").json()["account"] and not o.store.paused(aid)
    assert them.post("/api/house/login", json={"email": "carmel@site.test", "password": LONG}).status_code == 403      # the login of a company
    assert us.get("/api/house").status_code == 200 and us.get("/api/house/customer/nobody").status_code == 404
    assert us.get("/api/me").json()["account"] is None and us.get("/api/employees").status_code == 401                  # and ours opens no company


def test_our_own_logins(at):
    o, us, _, _, _ = at
    ask = lambda name, email: us.post("/api/house", json={"action": "owner", "name": name, "email": email})
    word, two = ask("Noam", "Noam@us.test").json()["word"], TestClient(us.app)
    assert two.post("/api/join", json={"word": word}).status_code == 404                      # no use on the customers' page
    theirs_ = us.post("/api/house", json={"action": "open", "company": "New", "name": "D", "email": "d@new.test"}).json()["word"]
    assert two.post("/api/house/join", json={"word": theirs_, "password": LONG}).status_code == 404          # nor theirs on ours
    assert two.post("/api/house/join", json={"word": word}).json() == {"name": "Noam", "email": "noam@us.test"}
    assert two.post("/api/house/join", json={"word": word, "password": "short"}).status_code == 400
    assert two.post("/api/house/join", json={"word": word, "password": LONG}).status_code == 200
    assert TestClient(us.app).post("/api/house/join", json={"word": word, "password": LONG}).status_code == 404            # once
    got = two.get("/api/house/us")
    assert [(p["name"], p["me"]) for p in got.json()["people"]] == [("Tal", False), ("Noam", True)] and "password" not in got.text
    late = TestClient(us.app)
    assert late.post("/api/house/login", json={"email": "NOAM@us.test", "password": LONG}).status_code == 200 and late.get("/api/house").status_code == 200
    assert late.post("/api/house/logout", json={}).status_code == 200 and late.get("/api/house").status_code == 401
    again = ask("Noam", "noam@us.test").json()["word"]                                         # a new password: the old one and its logins end
    assert late.post("/api/house/join", json={"word": again, "password": "another one"}).status_code == 200
    assert two.get("/api/house").status_code == 401 and two.post("/api/house/login", json={"email": "noam@us.test", "password": LONG}).status_code == 403
    noam = next(p["id"] for p in late.get("/api/house/us").json()["people"] if p["me"])
    assert late.post("/api/house", json={"action": "part", "id": noam}).status_code == 400      # not yourself
    assert us.post("/api/house", json={"action": "part", "id": noam}).status_code == 200 and late.get("/api/house").status_code == 401
    for _ in range(9):
        r = late.post("/api/house/login", json={"email": "tal@us.test", "password": "wrong"})
    assert r.status_code == 429


def test_whose_company_it_is(at):
    o, us, _, _, _ = at
    seen = lambda: next(c["kind"] for c in us.get("/api/house").json()["customers"] if c["company"] == "Carmel")
    assert seen() == "customer"
    for on, now in ((True, "ours"), (False, "customer")):
        assert us.post("/api/house", json={"action": "ours", "id": theirs(o), "on": on}).status_code == 200 and seen() == now
    o.store._do("update accounts set email='x@try.example', test='' where id=?", theirs(o))
    assert seen() == "test"


def test_what_needs_one_of_us(at):
    """Not only what is broken: also who went quiet, who never started, and who costs more than they pay."""
    o, us, _, eid, _ = at
    aid, notes = theirs(o), lambda: us.get(f"/api/house/customer/{theirs(o)}").json()["notes"]
    price = lambda x: us.post("/api/house", json={"action": "price", "id": aid, "price": x}).status_code
    assert notes() == []
    o.store._do("update accounts set created=?", time.time() - 5 * 86400)
    assert notes() == ["quiet:5"]
    o.receive(eid, "Hello", person=aid)
    until(lambda: o.store.messages(eid, room=aid)[-1]["status"] == "done")
    assert notes() == []
    assert [price(x) for x in ("10 a month", "-3", "0", "$1,200.50", "", "0.01")] == [400, 400, 400, 200, 200, 200]
    o.store.used(eid, "night", 1_000_000, 0)                          # 3 dollars
    o.costs.count()
    assert notes() == [next(f"over:{round(c['ahead'])}" for c in us.get("/api/house").json()["customers"] if c["id"] == aid)]
    o.store._do("update employees set status='review'")
    assert "unstarted" in notes()
    us.post("/api/house", json={"action": "ours", "id": aid, "on": True})
    assert notes() == []


def test_a_line_that_a_company_brought_without_a_number(at):
    o, us, _, eid, _ = at
    o.store._do("delete from lines")
    assert o.store.own_line("own-1", eid, "", "the-service-calls-it-so", "https://gateway.example", "x")
    seen, one = us.get("/api/house"), us.get(f"/api/house/customer/{theirs(o)}")
    assert seen.status_code == 200 and one.status_code == 200                  # it was a page that did not open at all
    assert seen.json()["lines"][0]["number"] == one.json()["employees"][0]["number"] == "the-service-calls-it-so"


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
    db.execute("create table sessions(id text, started_at real, estimated_cost_usd real)")
    db.executemany("insert into sessions values(?,?,?)", [("a", time.time(), 2.5), ("b", time.time() - 40 * 86400, 100)])
    db.commit()
    db.close()
    o.store._do("delete from usage")
    o.store.used(eid, "night", 1_000_000, 100_000)         # 3 + 1.5 dollars
    o.store.used(eid, "chat", 9_000_000, 9_000_000)        # already in what Hermes counted
    seen, one = us.get("/api/house"), us.get(f"/api/house/customer/{aid}")
    c = next(c for c in seen.json()["customers"] if c["company"] == "Carmel")
    assert c["week"] == 2 and 7 <= c["cost"] < 9 and c["employees"] == 1 and {x["what"] for x in c["wrong"]} == {"answers:1", "night"}
    e = one.json()["employees"][0]
    assert one.json()["cost"] == c["cost"] and e["week"] == 2 and e["last"] > 0 and one.json()["people"][0]["seen"] > 0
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
    assert (me["company"], me["admin"]) == ("New Co", True) and new.get("/api/people").json()["people"][0]["name"] == "Dana"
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
    got = us.get(f"/api/house/customer/{aid}")
    assert got.status_code == 200, got.text
    did = got.json()["did"]
    assert [d["act"] for d in did] == ["password"] and did[0]["who"]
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
    assert do(True, "nobody").status_code == 400 and do("yes").status_code == 400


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
