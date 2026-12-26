"""More people of one company: who gets in, what they may do, and how an employee knows who is writing."""
import sqlite3
import time

import pytest

pytest.importorskip("anthropic")
from starlette.testclient import TestClient

from portal import clock, hire, knowledge as k, night
from portal.app import create
from portal.store import Store, introduced
from tests import portal_script as story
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
    yonis = next(p["id"] for p in o.store.people(first) if p["name"] == "Yoni")
    name = lambda c, id, n, title="": c.post("/api/people", json={"action": "name", "id": id, "name": n, "title": title}).status_code
    assert name(boss, first, " ") == 400 and name(dana, first, "Me") != 200 and name(boss, "nobody", "Me") == 400
    yoni.post(f"/api/employees/{eid}/chat", json={"text": "Hi"})
    until(lambda: not o.now)
    assert name(yoni, yonis, "Yoni Levi", "the owner") == 200 == name(boss, first, "Rami [boss] Cohen-Levi", "Yoni's son")
    assert "- Rami boss Cohen-Levi, Yoni's son: the person you work for" in book() and "- Yoni Levi, the owner: manages you too" in book()
    assert hire.boss(o.store.employee(eid)) == "Rami boss Cohen-Levi (the person you work for)" and [m["writer"] for m in o.store.messages(eid) if m["who"] == "person"][-1] == "Yoni Levi"
    o.store.connect(eid + "+person", "someone@example.com", ["mail", "calendar"], "", first)
    assert "the mailbox of someone@example.com, the office's own, in the private chat of anyone who manages you" in book() and "the calendar of someone@example.com, the office's own" in book()
    # Whoever opened the company is not always the boss.
    crown = lambda c, id: c.post("/api/people", json={"action": "boss", "id": id}).status_code
    danas = next(p["id"] for p in o.store.people(first) if p["name"] == "Dana")
    assert crown(boss, danas) == 400 == crown(boss, "nobody") and crown(dana, danas) != 200 and crown(boss, yonis) == 200
    assert "- Yoni Levi, the owner: the person you work for, who has the last word" in book() and "Yoni's son: opened the company here, and manages you too" in book()
    assert hire.boss(o.store.employee(eid)) == "Rami boss Cohen-Levi (who manages you)"
    assert [p["boss"] for p in boss.get("/api/people").json()["people"]] == [0, 1, 0]
    other = hired(o)                                                                               # another company's people are not among them
    assert "Yoni" not in hire.files(o.store.employee(other), o.settings, "/w")["work/AGENTS.md"]


def test_another_email_to_log_in_with(at):
    """The company was opened with the office's address: its person moves to one of their own, and nothing else changes."""
    o, eid, boss, new = at
    yoni = joined(boss, new)
    mine = next(p for p in boss.get("/api/people").json()["people"] if p["me"])
    move = lambda c, email, password: c.post("/api/people", json={"action": "email", "email": email, "password": password})
    log = lambda email: new().post("/api/login", json={"email": email, "password": "long enough"}).status_code
    assert move(boss, "me@home.example", "wrong").status_code == 400 and move(boss, "no", "long enough").status_code == 400
    assert move(boss, "yoni@example.com", "long enough").status_code == 400 and log(mine["email"]) == 200                   # somebody else's
    assert move(boss, "Me@Home.example", "long enough").status_code == 200
    assert log("me@home.example") == 200 and log(mine["email"]) == 403
    assert boss.get(f"/api/employees/{eid}/messages").status_code == 200 and o.store.employee(eid)["company_email"] == "me@home.example"
    assert {p["email"] for p in yoni.get("/api/people").json()["people"]} == {"me@home.example", "yoni@example.com"}


def test_every_employee_of_a_company_knows_the_same_people(at):
    """The people belong to the company, not to one employee: who is hired later knows them too, and a change on the Users page reaches everyone."""
    o, eid, boss, new = at
    first = o.store.employee(eid)["account"]
    yoni = joined(boss, new)
    second = o.hire(first, {**story.ANSWERS, "name": "Dalia"}, "Asia/Jerusalem")
    until(lambda: o.store.employee(second)["status"] == "review")
    o.start(second)
    book = lambda e: hire.files(o.store.employee(e), o.settings, "/w")["work/AGENTS.md"]
    people = lambda e: book(e).split("## The people who work with you here")[1].split("##")[0]
    yonis = next(p["id"] for p in o.store.people(first) if p["name"] == "Yoni")
    yoni.post("/api/people", json={"action": "name", "id": yonis, "name": "Yoni Levi", "title": "the owner"})
    assert people(eid) == people(second) and "- Yoni Levi, the owner: manages you too" in people(second)
    ours = {e: o.store.employee(e)["profile"]["name"] for e in (eid, second)}
    for me, other in ((eid, second), (second, eid)):
        team = book(me).split("## The other AI employees here")[1].split("##")[0]
        assert f"- {ours[other]}, " in team and (ours[me] == ours[other] or f"- {ours[me]}, " not in team)
    yoni.post(f"/api/employees/{eid}/chat", json={"text": "I told her about the order"})
    until(lambda: not o.now)
    o.where[second] = first, first                                                    # what was said to one is not in the chats of the other
    assert "the order" not in o.clock.use(second, "other_chats", {"who": "Yoni"}, time.time())[0]
    o.where[eid] = first, first
    assert "the order" in o.clock.use(eid, "other_chats", {"who": "Yoni"}, time.time())[0]
    assert "The other AI employees here" not in book(hired(o))                        # another company


def test_the_name_moves_from_the_company_to_the_person(tmp_path):
    """"I'm Rami the son of the owner Yoni ..." stood on the company's page, and all of it was taken for one name."""
    for you, name, title in (("רמי כהן הבן של הבעלים יוני כהן הבעלים של כ.ה.ן(כהן)", "רמי כהן", "הבן של הבעלים יוני כהן הבעלים של כ.ה.ן(כהן)"), ("Maya Levi, the owner", "Maya Levi", "the owner"), ("אני מאיה", "מאיה", "")):
        assert introduced(you) == (name, title)
        st = Store(tmp_path / f"{len(you)}.db")
        a = st.sign_up("Carmel", "maya@example.com", "long enough")
        st.tell(a, {"you": you, "business": "x"})
        st._do("pragma user_version=0")
        st.close()
        for _ in range(2):
            st = Store(tmp_path / f"{len(you)}.db")
            assert (st.person(a)["name"], st.person(a)["title"]) == (name, title)
            st.close()


def test_the_language_is_that_of_the_message_not_of_the_name():
    assert "[Answer in" not in k.in_its_language(k.by("יוני", "Hi"), ["Hello"], "Hi")


def test_a_company_from_before_keeps_its_login(tmp_path):
    st = Store(tmp_path / "a.db")
    a = st.sign_up("Carmel", "maya@example.com", "long enough")
    token = st.log_in(a)
    st.close()
    db = sqlite3.connect(tmp_path / "a.db")
    db.executescript("pragma user_version=0; drop table people; drop table invites; alter table logins drop column person; alter table messages drop column writer; alter table waiting drop column writer; alter table messages drop column room; "
                     "alter table waiting drop column room; alter table waiting drop column person; alter table planned drop column room; alter table news drop column room; "
                     "alter table circles drop column person;")
    db.close()
    for _ in range(2):
        st = Store(tmp_path / "a.db")
        assert st.account(token)["id"] == a and st.check_password("maya@example.com", "long enough") == a and len(st.people(a)) == 1
        st.close()
