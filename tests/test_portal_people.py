"""More people of one company: who gets in, what they may do, and how an employee knows who is writing."""
import sqlite3
import time

import pytest

pytest.importorskip("anthropic")
from starlette.testclient import TestClient

from portal import clock, hire, knowledge as k, night
from portal.app import create
from portal.store import Store
from tests.test_portal import hired, office, until


@pytest.fixture
def at(tmp_path):
    o = office(tmp_path)
    eid = hired(o)
    app = create(o, watch=False)
    with TestClient(app) as boss:
        boss.cookies.set("portal", o.store.log_in(o.store.employee(eid)["account"]))
        yield o, eid, boss, lambda: TestClient(app)
    o.close()


def invite(c, name="Yoni", email="Yoni@example.com", role="admin"):
    return c.post("/api/people", json={"action": "invite", "name": name, "email": email, "role": role})


def joined(boss, new, **who):
    word, c = invite(boss, **who).json()["word"], new()
    assert c.post("/api/join", json={"word": word, "password": "long enough"}).status_code == 200
    return c


def test_an_invitation_works_once(at):
    o, eid, boss, new = at
    word, c = invite(boss).json()["word"], new()
    assert word not in str(boss.get("/api/people").json()) and boss.get("/api/people").json()["invites"][0]["email"] == "yoni@example.com"
    assert c.post("/api/join", json={"word": word}).json() == {"company": boss.get("/api/me").json()["account"]["company"], "name": "Yoni", "email": "yoni@example.com"}
    assert c.post("/api/join", json={"word": word, "password": "short"}).status_code == 400 and c.get("/api/employees").status_code == 401
    assert c.post("/api/join", json={"word": word, "password": "long enough"}).status_code == 200
    assert [e["id"] for e in c.get("/api/employees").json()] == [eid] and c.get("/api/me").json()["account"]["name"] == "Yoni"
    for used in ({"word": word}, {"word": word, "password": "another one"}, {"word": ""}, {}):
        assert new().post("/api/join", json=used).status_code == 404
    assert new().post("/api/login", json={"email": "YONI@example.com", "password": "long enough"}).status_code == 200
    assert not boss.get("/api/people").json()["invites"] and "already" in invite(boss).json()["error"]


def test_a_new_link_ends_the_one_before_and_a_week_ends_them_all(at, monkeypatch):
    o, eid, boss, new = at
    first, second = invite(boss).json()["word"], invite(boss).json()["word"]
    assert [new().post("/api/join", json={"word": x}).status_code for x in (first, second)] == [404, 200]
    later = time.time() + 8 * 86400
    monkeypatch.setattr("portal.store.time.time", lambda: later)
    assert new().post("/api/join", json={"word": second, "password": "long enough"}).status_code == 404


@pytest.mark.parametrize("name, email", [("", "a@b.co"), ("Yoni", "nothing"), ("Yoni", "a b@c.co"), ("x" * 61, "a@b.co")])
def test_what_is_not_an_invitation(at, name, email):
    assert invite(at[2], name, email).status_code == 400


def test_who_can_be_removed(at):
    o, eid, boss, new = at
    yoni = joined(boss, new)
    dana = joined(yoni, new, name="Dana", email="dana@example.com")             # the same rights as whoever opened the company
    first, y, d = boss.get("/api/people").json()["people"]
    assert (first["first"], first["me"], y["name"], d["name"]) == (1, True, "Yoni", "Dana")
    gone = lambda c, who: c.post("/api/people", json={"action": "remove", "id": who["id"]}).status_code
    assert gone(yoni, y) == 400 and gone(yoni, first) == 200 and boss.get("/api/employees").status_code == 200       # the first one stays
    assert gone(boss, y) == 200 and yoni.get("/api/employees").status_code == 401 and dana.get("/api/employees").status_code == 200
    assert new().post("/api/login", json={"email": "yoni@example.com", "password": "long enough"}).status_code == 403


def test_another_company_has_no_say(at):
    o, eid, boss, new = at
    joined(boss, new)
    word = invite(boss, "Dana", "dana@example.com").json()["word"]
    other = new()
    assert other.get("/api/people").status_code == 401 and invite(other).status_code == 401
    other.cookies.set("portal", o.store.log_in(o.store.sign_up("Other", "other@example.com", "long enough")))
    for x in [*boss.get("/api/people").json()["people"], *boss.get("/api/people").json()["invites"]]:
        other.post("/api/people", json={"action": "remove", "id": x["id"]})
    assert len(boss.get("/api/people").json()["people"]) == 2 and new().post("/api/join", json={"word": word}).status_code == 200
    assert len(other.get("/api/people").json()["people"]) == 1 and other.get(f"/api/employees/{eid}/messages").status_code == 404


def test_the_employee_knows_who_is_writing(at):
    o, eid, boss, new = at
    heard, desk = [], o.building.desk(eid)
    chat = desk.chat
    desk.chat = lambda session, text, *a, **kw: (heard.append(text), chat(session, text, *a, **kw))[1]
    o.building.desk = lambda _: desk
    yoni = joined(boss, new)
    for c, text in ((boss, "Hi"), (yoni, "I'm away on Sunday")):
        c.post(f"/api/employees/{eid}/chat", json={"text": text})
        until(lambda: not o.now)
    assert heard[0] == "[From Maya Levi (the person you work for), in your private chat with them.]\nHi" and heard[1].startswith("[From Yoni, who also manages you at the company, in your private chat with them.]\n") and heard[1].endswith("I'm away on Sunday\n\n[Answer in the language of this message, not in Hebrew.]")
    said = [m for m in o.store.messages(eid) if m["who"] == "person"]
    assert [(m["text"], m["writer"]) for m in said[-2:]] == [("Hi", ""), ("I'm away on Sunday", "Yoni")]
    assert "[Yoni, another manager] I'm away on Sunday" in night.day_text(said, "Noa") and "[Maya] Hi" in night.day_text(said, "Noa", "Maya")
    yonis = next(p["id"] for p in o.store.people(o.store.employee(eid)["account"]) if p["name"] == "Yoni")
    assert o.who_asked(eid, yonis) == "Yoni, who also manages you," and o.who_asked(eid, o.store.employee(eid)["account"]) == "Maya Levi (the person you work for)"
    assert "Yoni, who also manages you, asked you earlier" in clock.task("Send the brief", "9:00", "Hebrew", o.who_asked(eid, yonis))


def test_the_employee_knows_everyone_on_the_users_page_and_whose_mailbox_it_is(at):
    """She called one manager's mailbox "your email" to the other one: nothing told her who works here, or whose it was."""
    o, eid, boss, new = at
    first = o.store.employee(eid)["account"]
    book = lambda: hire.files(o.store.employee(eid), o.settings, "/w")["work/AGENTS.md"]
    assert "## The people who work with you here" not in book()                                   # one person: nobody to mix up
    yoni, dana = joined(boss, new), joined(boss, new, name="Dana", email="dana@example.com", role="user")
    assert "- Maya Levi: the person you work for, who opened the company here\n- Yoni: manages you too\n- Dana: works here, and does not manage you" in book()
    boss.post("/api/company", json={"answers": {"you": "Rami Cohen, the owner", "business": "A clinic", "people": "Dana"}})
    assert [p["name"] for p in yoni.get("/api/people").json()["people"]] == ["Rami Cohen", "Yoni", "Dana"]
    assert yoni.post("/api/people", json={"action": "name", "name": "Me"}).status_code == 400 and boss.post("/api/people", json={"action": "name", "name": " "}).status_code == 400
    assert boss.post("/api/people", json={"action": "name", "name": "Rami [boss] Cohen-Levi"}).status_code == 200
    assert "- Rami boss Cohen-Levi: the person you work for" in book() and hire.boss(o.store.employee(eid)) == "Rami boss Cohen-Levi (the person you work for)"
    yonis = next(p["id"] for p in o.store.people(first) if p["name"] == "Yoni")
    for owner, name in ((first, "Rami boss Cohen-Levi"), (yonis, "Yoni")):
        o.store.connect(eid + "+person", "someone@example.com", ["mail", "calendar"], "", owner)
        assert f"the mailbox of someone@example.com (it belongs to {name}, and to nobody else here)" in book() and f"the calendar of someone@example.com (it belongs to {name}" in book()
    other = hired(o)                                                                               # another company's people are not among them
    assert "Yoni" not in hire.files(o.store.employee(other), o.settings, "/w")["work/AGENTS.md"]


def test_the_language_is_that_of_the_message_not_of_the_name():
    assert "[Answer in" not in k.in_its_language(k.by("יוני", "Hi"), ["Hello"], "Hi")


def test_a_company_from_before_keeps_its_login(tmp_path):
    st = Store(tmp_path / "a.db")
    a = st.sign_up("Carmel", "maya@example.com", "long enough")
    token = st.log_in(a)
    st.close()
    db = sqlite3.connect(tmp_path / "a.db")
    db.executescript("drop table people; drop table invites; alter table logins drop column person; alter table messages drop column writer; alter table waiting drop column writer; alter table messages drop column room; "
                     "alter table waiting drop column room; alter table waiting drop column person; alter table planned drop column room; alter table news drop column room; "
                     "alter table circles drop column person;")
    db.close()
    for _ in range(2):
        st = Store(tmp_path / "a.db")
        assert st.account(token)["id"] == a and st.check_password("maya@example.com", "long enough") == a and len(st.people(a)) == 1
        st.close()
