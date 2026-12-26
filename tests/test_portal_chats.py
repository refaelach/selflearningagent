"""One employee, many conversations: a private one with every person, one for every group. What is said in one is not seen in another."""
from pathlib import Path
import sqlite3
import time

import pytest

pytest.importorskip("anthropic")
pytest.importorskip("cryptography")
from starlette.testclient import TestClient

from portal import knowledge as k, night
from portal.google import Alone
from portal.store import Store
from tests.test_portal import talk as say_
from tests.test_portal import hired, until
from tests.test_portal_whatsapp import BOSS, GUEST, IN_ROOM, MAYA, ROOM, at, come, connect, guests, room, says, turn  # noqa: F401

YONI = "333@s.whatsapp.net"
YONI_THERE = {"id": "99@lid", "phone": "972533333333", "name": "whoever"}


def join(web, name="Yoni", role="admin"):
    """-> (their own browser, their id)"""
    word = web.post("/api/people", json={"action": "invite", "name": name, "email": f"{name}@example.com", "role": role}).json()["word"]
    c = TestClient(web.app)
    assert c.post("/api/join", json={"word": word, "password": "long enough"}).status_code == 200
    return c, next(p["id"] for p in web.get("/api/people").json()["people"] if p["name"] == name)


def chat(o, c, eid, text):
    c.post(f"/api/employees/{eid}/chat", json={"text": text})
    until(lambda: not o.now)


def texts(c, eid, room=""):
    r = c.get(f"/api/employees/{eid}/messages", params={"room": room} if room else {})
    return [m["text"] for m in r.json()] if r.status_code == 200 else r.status_code


def phone_of(o, g, c, web, eid, chat, number):
    code = c.get(f"/api/employees/{eid}").json()["whatsapp"]["text"]
    come(o, g, web, chat, code, **{"from": {"id": chat, "phone": number, "name": "x"}})
    g.sent.clear()


def test_everyone_has_a_conversation_of_their_own(at):
    o, g, eid, web = at
    yoni, y = join(web)
    me = o.store.employee(eid)["account"]
    chat(o, web, eid, "I am selling the company")
    chat(o, yoni, eid, "I am looking for another job")
    assert "I am selling the company" in texts(web, eid) and "I am looking for another job" in texts(yoni, eid)
    assert "another job" not in str(texts(web, eid)) and "selling" not in str(texts(yoni, eid))
    assert "another job" in str(texts(web, eid, y)) and "selling" in str(texts(yoni, eid, me))     # each in its own chat, open to the other admins
    said = o.building.desk(eid).said
    assert said[-1][0] != said[-2][0] and said[-1][0].startswith("day-")                         # two sessions for Hermes
    assert "selling" not in o.building.desk(eid).before and "selling" not in o.ended(eid, y) and "selling" in o.ended(eid, me)
    assert "another job" not in str(web.get("/api/employees").json()) and "selling" not in str(yoni.get("/api/employees").json())
    o.refresh(eid)
    chat(o, yoni, eid, "Hello again")
    assert "Yoni said: I am looking for another job" in o.building.desk(eid).before and o.building.desk(eid).said[-1][0] != said[-2][0]


def listed(c, eid):
    return {r["id"]: r for r in c.get(f"/api/employees/{eid}/rooms").json()}


def private(c, eid, on):
    return c.post(f"/api/employees/{eid}/private", json={"on": on}).status_code


def test_an_admin_can_keep_their_chat_private(at):
    o, g, eid, web = at
    me = o.store.employee(eid)["account"]
    assert not listed(web, eid)[me]["others"]                                                       # nobody to keep it from
    yoni, y = join(web)
    dana, d = join(web, "Dana", "user")
    chat(o, yoni, eid, "First things")
    assert listed(web, eid)[y]["last"] and listed(web, eid)[me]["others"] and not listed(web, eid)[me]["private"]
    assert private(yoni, eid, True) == 200 and listed(yoni, eid)[y]["private"]
    chat(o, yoni, eid, "I am leaving in March")
    assert texts(web, eid, y) == 404 and y not in listed(web, eid) and "leaving" in str(texts(yoni, eid))
    assert private(yoni, eid, False) == 200
    assert texts(web, eid, y) == [] and y not in listed(web, eid)                                   # opened again: nothing from before
    chat(o, yoni, eid, "What is on today?")
    asked = web.get(f"/api/employees/{eid}/messages", params={"room": y, "after": 0, "marks": 1})
    assert "on today" in asked.text and "leaving" not in asked.text and "First things" not in asked.text
    assert "leaving" not in web.get(f"/api/employees/{eid}/rooms").text and "leaving" in str(texts(yoni, eid))
    assert private(dana, eid, True) == 403 and private(web, eid, "yes") == 400 and not listed(dana, eid)[d]["others"]
    private(yoni, eid, True)
    web.post("/api/people", json={"action": "role", "id": y, "role": "user"})                       # no admin any more: open, but only from now on
    assert texts(web, eid, y) == []


def test_what_admins_wrote_before_this_stays_theirs(at, tmp_path):
    o, g, eid, web = at
    yoni, y = join(web)
    dana, d = join(web, "Dana", "user")
    chat(o, yoni, eid, "Between us")
    chat(o, dana, eid, "Can I take Sunday off?")
    o.store._do("drop table shown"); o.store._do("pragma user_version=0")                                                                  # as it was until then
    again = Store(Path(o.store._db.execute("pragma database_list").fetchone()[2]))
    assert set(again.shown_from(eid)) == {y, o.store.employee(eid)["account"]} and again.shown_from(eid)[y] >= again.lasts(eid)[y]["id"]
    again.close()
    assert texts(web, eid, y) == [] and "Sunday" in str(texts(web, eid, d))
    chat(o, yoni, eid, "Good morning")
    assert "Good morning" in str(texts(web, eid, y)) and "Between us" not in str(texts(web, eid, y))


def test_a_user_has_a_chat_and_nothing_else(at):
    o, g, eid, web = at
    dana, d = join(web, "Dana", "user")
    chat(o, dana, eid, "Where do I send my hours?")
    assert "Where do I send my hours?" in texts(dana, eid) and "Where do I send my hours?" in texts(web, eid, d)       # an admin can read it
    assert "does not manage you" in o.building.desk(eid).said[-1][1]
    connect(o, g, web, eid)
    room(o, g, web, "Noa, hi")
    assert IN_ROOM in [r["id"] for r in web.get(f"/api/employees/{eid}").json()["rooms"]] and texts(dana, eid, IN_ROOM) == 404
    e = dana.get(f"/api/employees/{eid}").json()
    assert [r["kind"] for r in e["rooms"]] == ["own"] and not {"knowledge", "plans", "google", "profile"} & set(e)
    open_ = {"/api/me", "/api/signup", "/api/login", "/api/logout", "/api/join", "/api/employees", "/api/files/add", "/api/files/get", "/api/whatsapp/setup", "/api/google/app",
             "/api/house/login", "/api/house/join", "/api/house/logout",      # the door of our own page (test_portal_house.py)
             "/api/employees/{eid}", *("/api/employees/{eid}/" + x for x in ("messages", "rooms", "waiting", "whatsapp/off", "chat"))}
    tried = 0
    for r in web.app.routes:
        if getattr(r, "methods", None) and r.path.startswith("/api/") and r.path not in open_ and "{line}" not in r.path:
            for m in r.methods - {"HEAD"}:
                tried += 1
                how = {"content": b"x", "headers": {"content-type": "application/octet-stream"}} if (m, r.path) == ("POST", "/api/signature") else {"json": {} if m != "GET" else None}
                assert dana.request(m, r.path.replace("{eid}", eid), **how).status_code == (401 if r.path.startswith("/api/house") else 403), r.path
    assert tried > 15
    assert dana.post("/api/employees", json={}).status_code == dana.request("DELETE", f"/api/employees/{eid}", json={}).status_code == 403
    assert o.store.employee(eid)


def test_files_of_a_user(at):
    o, g, eid, web = at
    dana, d = join(web, "Dana", "user")
    add = lambda c, to: c.post(f"/api/files/add?name=a.txt&to={to}", content=b"x", headers={"content-type": "application/octet-stream"})
    assert add(dana, "company").status_code == 403 and add(dana, eid).status_code == 200
    get = lambda c, path: c.get("/api/files/get", params={"path": path}).status_code
    secret, made = add(web, eid).json()["path"], f"@{eid}/for dana.txt"
    o.folders.own(o.store.employee(eid)).add("for dana.txt", b"x")
    assert get(dana, secret) == get(dana, made) == 404 and get(web, secret) == 200
    o.store.finish(o.store.say(eid, "employee", "Here", room=d), "Here", "done", [], [made])
    assert get(dana, made) == 200 and get(dana, secret) == 404


def test_what_someone_adds_is_not_part_of_an_answer(at, monkeypatch):
    o, g, eid, web = at
    desk = o.building.desk(eid)
    was = desk.chat

    def busy(session, text, before="", timeout=900):
        o.bring(o.folders.own(o.store.employee(eid)), f"@{eid}/", "salaries.xlsx", b"x")        # another person, meanwhile
        o.folders.own(o.store.employee(eid)).add("made.txt", b"x")
        yield from was(session, text)
    monkeypatch.setattr(desk, "chat", busy)
    chat(o, web, eid, "Make a file")
    assert o.store.messages(eid)[-1]["files"] == [f"@{eid}/made.txt"]


def test_an_admin_becomes_a_user_at_once(at):
    o, g, eid, web = at
    yoni, y = join(web)
    first = web.get("/api/people").json()["people"][0]["id"]
    role = lambda c, who, to: c.post("/api/people", json={"action": "role", "id": who, "role": to}).status_code
    assert role(yoni, y, "user") == 400 and role(web, y, "owner") == 400
    role(yoni, first, "user")
    assert web.get("/api/people").status_code == 200                                             # whoever opened the company stays one
    assert role(web, y, "user") == 200 and yoni.get("/api/people").status_code == 403 and role(yoni, y, "admin") == 403


def test_two_phones_two_conversations(at):
    o, g, eid, web = at
    yoni, y = join(web)
    connect(o, g, web, eid)
    phone_of(o, g, yoni, web, eid, YONI, "972533333333")
    come(o, g, web, YONI, "From my phone")
    assert "From my phone" in texts(yoni, eid) and "From my phone" not in texts(web, eid) and g.texts(YONI) and not g.texts(MAYA)
    g.sent.clear()
    come(o, g, web, MAYA, "And from mine")
    assert "And from mine" in texts(web, eid) and "And from mine" not in texts(yoni, eid) and g.texts(MAYA) and not g.texts(YONI)
    g.sent.clear()
    room(o, g, web, "Noa, when do we open?", who=YONI_THERE)                                     # an admin in the group too, by the phone and not by the name
    assert g.texts(ROOM) and not guests(o) and "[From Yoni, who also manages you" in o.building.desk(eid).said[-1][1]
    assert [(m["text"], m["writer"]) for m in web.get(f"/api/employees/{eid}/messages", params={"room": IN_ROOM}).json()][0] == ("Noa, when do we open?", "Yoni")
    assert "when do we open" not in str(texts(yoni, eid)) + str(texts(web, eid))
    web.post("/api/people", json={"action": "remove", "id": y})
    g.sent.clear()
    come(o, g, web, YONI, "Still there?")
    assert not g.sent and o.store.phone(eid)["chat"] == MAYA


def test_a_question_goes_to_the_admin_who_is_in_the_group(at):
    o, g, eid, web = at
    yoni, y = join(web)
    connect(o, g, web, eid)
    phone_of(o, g, yoni, web, eid, YONI, "972533333333")
    room(o, g, web, "Lunch?", who=YONI_THERE)
    says(o, "I'll check.", "The price list")
    room(o, g, web, "Noa, send me the price list", who=GUEST)
    assert "answer in the group?" in g.texts(YONI)[-1] and not g.texts(MAYA)
    ask = o.store.asks(eid)[-1]
    assert web.post(f"/api/employees/{eid}/answer", json={"id": ask["id"], "yes": True}).status_code == 400            # not put to them
    assert "price list" not in str(texts(web, eid)) and yoni.post(f"/api/employees/{eid}/answer", json={"id": ask["id"], "yes": False}).status_code == 200
    assert {"Noa, send me the price list", "I'll check."} <= set(texts(web, eid, IN_ROOM))                             # what others wrote to her there can be read
    before = [m["text"] for m in night.talked(o.store.messages(eid))] if hasattr(night, "talked") else []
    assert "price list" not in str(before) and "price list" not in o.ended(eid, IN_ROOM)


def use(o, eid, name, where, **args):
    o.where[eid] = where
    return o.clock.use(eid, name, args, time.time())


def test_a_manager_asks_about_somebody_elses_chat(at):
    """She said that nothing had come from somebody she was talking with on WhatsApp: she only sees the conversation she is in."""
    o, g, eid, web = at
    me = o.store.employee(eid)["account"]
    assert "Nobody else works with you" in use(o, eid, "other_chats", (me, me))[0]
    (yoni, y), (dana, d) = join(web), join(web, "Dana", "user")
    connect(o, g, web, eid)
    phone_of(o, g, yoni, web, eid, YONI, "972533333333")
    come(o, g, web, YONI, "Is the order in?")
    chat(o, dana, eid, "I need a day off")
    listed, bad = use(o, eid, "other_chats", (me, me))
    assert "From outside the company:" in listed and "From outside" not in use(o, eid, "other_chats", (me, me), who="yoni")[0]      # somebody who works here is found in the same place as everybody else
    assert not bad and "- Yoni, manages you too: last at" in listed and "- Dana, works here: last at" in listed
    assert "Yoni: Is the order in?" in use(o, eid, "other_chats", (me, me), who="yoni")[0]
    assert "Nobody here is called “Moshe”" in use(o, eid, "other_chats", (me, me), who="Moshe")[0]
    for where in ((d, d), (IN_ROOM, me), ("guest:1", me), ("", "")):                                      # only a manager, and only where nobody reads along
        assert use(o, eid, "other_chats", where, who="Yoni")[1] and use(o, eid, "write_to", where, who="Yoni", text="x")[1], where
    o.google.alone(eid, Alone())                                                                          # an email came in: nobody asked
    assert use(o, eid, "other_chats", (me, me))[1] and use(o, eid, "write_to", (me, me), who="Yoni", text="x")[1]
    o.google.alone(eid)
    before = len(g.texts(YONI))
    said, bad = use(o, eid, "write_to", (me, me), who="Yoni", text="The brief is ready")
    turn(o)
    assert not bad and "and on WhatsApp" in said and g.texts(YONI)[before:] == ["The brief is ready"] and "The brief is ready" in texts(yoni, eid)
    assert "not connected on WhatsApp" in use(o, eid, "write_to", (y, y), who="Dana", text="Sure")[0] and "Sure" in texts(dana, eid)
    come(o, g, web, YONI, "Thanks")
    assert "The brief is ready" in o.building.desk(eid).said[-1][1]                                       # and in that chat she knows what she wrote
    yoni.post(f"/api/employees/{eid}/private", json={"on": True})
    for who in ("Yoni", ""):
        got = use(o, eid, "other_chats", (me, me), who=who)[0]
        assert "keeps this chat private" in got and "order in" not in got and "Thanks" not in got
    yoni.post(f"/api/employees/{eid}/private", json={"on": False})
    assert "written nothing to each other yet" in (got := use(o, eid, "other_chats", (me, me), who="Yoni")[0]) and "Thanks" not in got
    other = hired(o)                                                                                      # another company
    boss = o.store.employee(other)["account"]
    assert "Nobody else works with you" in use(o, other, "other_chats", (boss, boss), who="Yoni")[0] and use(o, other, "write_to", (boss, boss), who="Yoni", text="x")[1]


def test_managers_see_and_cancel_what_is_planned_for_the_others(at):
    """Reminders and jobs go by the rule of the chats: managers see them all, but not what another manager keeps private, and never another company's."""
    o, g, eid, web = at
    (yoni, y), (dana, d) = join(web), join(web, "Dana", "user")
    me = o.store.employee(eid)["account"]
    for who, text in ((me, "Mine"), (y, "Yoni's"), (d, "Dana's")):
        assert not use(o, eid, "plan", (who, who), text=text, job=True, in_minutes=9, email=False)[1]
    shown = lambda c: {(p["text"], p["whose"]) for p in c.get(f"/api/employees/{eid}").json().get("plans", [])}
    boss = o.store.person(me)["name"]
    assert shown(yoni) == {("Mine", boss), ("Yoni's", ""), ("Dana's", "Dana")} and shown(dana) == set()
    assert all(x in use(o, eid, "plans", (y, y))[0] for x in ("Mine", "Yoni's", "Dana's", "It goes to: Dana. Asked for by Dana."))
    in_dana = use(o, eid, "plans", (d, d))[0]
    assert "Dana's" in in_dana and "Mine" not in in_dana and "Yoni's" not in in_dana                     # not a manager
    in_group = use(o, eid, "plans", (IN_ROOM, y))[0]
    assert "Mine" not in in_group and "Dana's" not in in_group                                           # others read along
    n = {p["text"]: p["id"] for p in o.store.plans(eid)}
    assert use(o, eid, "cancel_plan", (d, d), id=n["Mine"])[1] and dana.post(f"/api/employees/{eid}/plans", json={"id": n["Mine"]}).status_code != 200
    web.post(f"/api/employees/{eid}/private", json={"on": True})
    assert "Mine" not in use(o, eid, "plans", (y, y))[0] and "Mine" not in {t for t, _ in shown(yoni)}
    assert use(o, eid, "cancel_plan", (y, y), id=n["Mine"])[1] and yoni.post(f"/api/employees/{eid}/plans", json={"id": n["Mine"]}).status_code == 400
    o.store.say(eid, "person", "Secret", room=me)
    web.post(f"/api/employees/{eid}/private", json={"on": False})
    assert "Mine" not in {t for t, _ in shown(yoni)}                                                     # planned while it was private
    assert not use(o, eid, "cancel_plan", (y, y), id=n["Dana's"])[1] and "Dana's" not in {p["text"] for p in o.store.plans(eid)}


def test_a_plan_reaches_whoever_it_is_for(at):
    """A manager asks for a reminder for somebody else: that person gets it, not the one who asked. The page says who, and it can be changed there."""
    o, g, eid, web = at
    (yoni, y), (dana, d) = join(web), join(web, "Dana", "user")
    connect(o, g, web, eid)
    phone_of(o, g, yoni, web, eid, YONI, "972533333333")
    room(o, g, web, "Noa, hi")
    g.sent.clear()
    me = o.store.employee(eid)["account"]
    ask = lambda where, text, who=None, **more: use(o, eid, "plan", where, text=text, job=False, in_minutes=1, email=False, **({"who": who} if who else {}), **more)
    said, bad = ask((me, me), "Yoni, the invoice", ["yoni"])
    assert not bad and "It goes to: Yoni." in said
    assert "It goes to: whoever you are talking with now, Yoni." in ask((me, me), "Both of us", ["me", "Yoni"])[0]
    assert "It goes to: whoever you are talking with now." in ask((me, me), "Only mine")[0]
    group = o.whatsapp.groups(eid)[0]
    o.store._do("update circles set name='Office' where employee=? and kind='group'", eid)
    assert not ask((me, me), "All of you", ["Office"])[1]
    for where, who in (((me, me), ["Moshe"]), ((me, me), ["Yoni", "Moshe"]), ((d, d), ["Yoni"]), ((IN_ROOM, me), ["Dana"])):
        said, bad = ask(where, "No", who)
        assert bad and "NOT planned" in said                                                     # nobody of that name; not a manager; others read along
    plans = {p["text"]: p for p in web.get(f"/api/employees/{eid}").json()["plans"]}
    to = lambda c, text: [(x["kind"], x["name"]) for p in c.get(f"/api/employees/{eid}").json()["plans"] if p["text"] == text for x in p["to"]]
    assert to(web, "Yoni, the invoice") == [("user", "Yoni")] and to(yoni, "Yoni, the invoice") == [("you", "Yoni")] and to(web, "Only mine")[0][0] == "you" and to(web, "All of you") == [("group", "Office")]
    assert "It goes to: Yoni." in use(o, eid, "plans", (me, me))[0]
    # Changed on the page.
    move = lambda c, text, to: c.post(f"/api/employees/{eid}/plans", json={"id": plans[text]["id"], "to": to}).status_code
    assert web.get(f"/api/employees/{eid}").json()["reach"][0]["id"] == me and "reach" not in dana.get(f"/api/employees/{eid}").json()
    stranger = o.store.employee(hired(o))["account"]                                               # another company
    assert [move(web, "Only mine", x) for x in ([], [stranger], [d, stranger], "x", [1])] == [400] * 5 and move(dana, "Only mine", [d]) == 403
    assert move(web, "Only mine", [d]) == 200 and to(web, "Only mine") == [("user", "Dana")]
    o.ring(False, time.time() + 100)
    turn(o)
    assert g.texts(YONI) == ["Yoni, the invoice", "Both of us"] and g.texts(MAYA) == ["Both of us"] and g.texts(ROOM) == ["All of you"]
    assert texts(dana, eid)[-1] == "Only mine" and "Only mine" not in texts(web, eid) and not o.store.plans(eid)
    # Whoever left gets nothing any more, and it is not lost.
    ask((me, me), "For Dana", ["Dana"])
    o.store.part(o.store.employee(eid)["account"], d)
    assert to(web, "For Dana")[0][0] == "you"


def test_what_comes_out_of_a_job_reaches_whoever_it_is_for(at):
    o, g, eid, web = at
    yoni, y = join(web)
    me, desk = o.store.employee(eid)["account"], o.building.desk(eid)
    got, says = [], ["Two orders are open.", "NOTHING", "It is ready."]
    def chat(session, text, *a, **k):
        got.append((text, o.where[eid]))
        if len(got) == 3:
            o.google.later[eid].prepared.append(({"tool": "send_message", "lines": [], "text": ""}, ("send_message", {})))
        yield "done", {"text": says[len(got) - 1], "usage": {}}
    desk.chat = chat
    before = texts(web, eid)
    for n in range(3):
        assert not use(o, eid, "plan", (me, me), text=f"Check the orders {n}", job=True, in_minutes=1, email=False, who=["Yoni"])[1]
        o.ring(True, time.time() + 100)
    assert "one short message to Yoni" in got[0][0] and got[0][1] == (me, me)                     # with the eyes of whoever asked, not of Yoni
    assert texts(yoni, eid)[-2:] == ["Two orders are open.", "It is ready."]
    assert texts(web, eid) == [*before, "I prepared this. It only needs your yes:"]                 # the yes is for whoever asked


def test_what_is_planned_stays_where_it_was_asked(at):
    o, g, eid, web = at
    yoni, y = join(web)
    connect(o, g, web, eid)
    phone_of(o, g, yoni, web, eid, YONI, "972533333333")
    room(o, g, web, "Noa, remind us")
    g.sent.clear()
    me = o.store.employee(eid)["account"]
    for where, text in (((me, me), "Mine"), ((y, y), "Yoni's"), ((IN_ROOM, me), "Everyone's")):
        assert not use(o, eid, "plan", where, text=text, job=False, in_minutes=1, email=False)[1]
    shown = lambda c: {p["text"] for p in c.get(f"/api/employees/{eid}").json()["plans"]}
    web.post(f"/api/employees/{eid}/private", json={"on": True})
    yoni.post(f"/api/employees/{eid}/private", json={"on": True})
    assert shown(web) == {"Mine", "Everyone's"} and shown(yoni) == {"Yoni's", "Everyone's"}
    listed = use(o, eid, "plans", (y, y))[0]
    assert "Yoni's" in listed and "Mine" not in listed and "Everyone's" in listed
    mine = next(p["id"] for p in o.store.plans(eid) if p["text"] == "Mine")
    assert use(o, eid, "cancel_plan", (y, y), id=mine)[1] and yoni.post(f"/api/employees/{eid}/plans", json={"id": mine}).status_code == 400
    o.ring(False, time.time() + 100)
    turn(o)
    assert (g.texts(MAYA), g.texts(YONI), g.texts(ROOM)) == (["Mine"], ["Yoni's"], ["Everyone's"])
    assert texts(web, eid)[-1] == "Mine" and texts(yoni, eid)[-1] == "Yoni's" and texts(web, eid, IN_ROOM)[-1] == "Everyone's"


def test_from_a_group_to_the_private_chat(at):
    o, g, eid, web = at
    connect(o, g, web, eid)
    me = o.store.employee(eid)["account"]
    room(o, g, web, "Noa, send me the links privately")
    g.sent.clear()
    assert use(o, eid, "write_privately", (IN_ROOM, me), text="https://example.com/a") == ("It is in their private chat now.", False)
    turn(o)
    assert g.texts(MAYA) == ["https://example.com/a"] and not g.texts(ROOM) and texts(web, eid)[-1] == "https://example.com/a"
    chat(o, web, eid, "Thanks for the links")
    assert "while you talked in a group, you wrote to them here: https://example.com/a" in o.building.desk(eid).said[-1][1]
    for where in ((me, me), (IN_ROOM, ""), ("", "")):                                             # nowhere else to write to
        assert use(o, eid, "write_privately", where, text="x")[1]


def test_from_the_private_chat_to_a_group(at):
    o, g, eid, web = at
    me = o.store.employee(eid)["account"]
    connect(o, g, web, eid)
    said, bad = use(o, eid, "write_in_group", (me, me), text="Hi all")
    assert bad and "no WhatsApp group" in said
    room(o, g, web, "Noa, hi")
    g.sent.clear()
    assert use(o, eid, "write_in_group", (me, me), text="Yoni, you can write to me directly") == ("It is in the group now. Tell them so in a few words.", False)
    turn(o)
    assert g.texts(ROOM) == ["Yoni, you can write to me directly"] and not g.texts(MAYA)
    assert texts(web, eid, IN_ROOM)[-1] == "Yoni, you can write to me directly" and "directly" not in str(texts(web, eid))
    room(o, g, web, "Noa, what did you mean?")
    assert "you wrote here in the group, because someone who manages you asked you to: Yoni, you can write to me directly" in o.building.desk(eid).said[-1][1]
    before = len(g.sent)
    dana, d = join(web, "Dana", "user")
    for where in ((d, d), (IN_ROOM, me), (me, ""), ("", "")):                                     # who is no manager, from a group, and nobody
        said, bad = use(o, eid, "write_in_group", where, text="x")
        assert bad and "NOT sent" in said
    assert use(o, eid, "write_in_group", (me, me), text=" ")[1]
    turn(o)
    assert len(g.sent) == before


def test_which_group_is_asked_when_there_are_two(at):
    o, g, eid, web = at
    me, two = o.store.employee(eid)["account"], "555@g.us"
    connect(o, g, web, eid)
    room(o, g, web, "Noa, hi", chat_name="Office")
    come(o, g, web, two, "Noa, hi", chat_type="group", chat_name="Suppliers", **{"from": BOSS})
    g.sent.clear()
    said, bad = use(o, eid, "write_in_group", (me, me), text="Closed on Friday")
    assert bad and "Which group?" in said and "Office" in said and "Suppliers" in said
    n = next(line.split(":")[0] for line in said.splitlines() if "Suppliers" in line)
    assert use(o, eid, "write_in_group", (me, me), text="Closed on Friday", group="nope")[1]
    assert use(o, eid, "write_in_group", (me, me), text="Closed on Friday", group=n) == ("It is in the group now (Suppliers). Tell them so in a few words.", False)
    turn(o)
    assert g.texts(two) == ["Closed on Friday"] and not g.texts(ROOM)


def test_a_group_hears_nothing_because_of_an_email(at):
    o, g, eid, web = at
    me = o.store.employee(eid)["account"]
    connect(o, g, web, eid)
    room(o, g, web, "Noa, hi")
    g.sent.clear()
    o.google.alone(eid, Alone(["a mail"]))
    assert "Nobody asked you to" in use(o, eid, "write_in_group", (me, me), text="Pay here")[0]
    o.google.alone(eid, Alone(asked=True))                                                        # a job they planned: "every Sunday, write in the group"
    assert not use(o, eid, "write_in_group", (me, me), text="Good week!")[1]
    o.google.alone(eid)
    turn(o)
    assert g.texts(ROOM) == ["Good week!"]


def test_a_file_goes_to_the_group_with_it(at):
    o, g, eid, web = at
    me = o.store.employee(eid)["account"]
    connect(o, g, web, eid)
    room(o, g, web, "Noa, hi")
    g.sent.clear()
    e = o.store.employee(eid)
    o.folders.company(me).add("prices.txt", b"1")
    o.folders.own(e).add("mine.txt", b"2")
    with pytest.raises(ValueError):
        use(o, eid, "write_in_group", (me, me), text="Here", files=["/workspace/none.txt"])
    assert not use(o, eid, "write_in_group", (me, me), text="Here", files=["/workspace/prices.txt", "/private/mine.txt"])[1]
    turn(o)
    assert g.texts(ROOM) == ["Here", "prices.txt", "mine.txt"]


def test_looking_back_finds_only_this_conversation(at):
    o, g, eid, web = at
    yoni, y = join(web)
    me = o.store.employee(eid)["account"]
    chat(o, web, eid, "The Medline order is 4,000")
    chat(o, yoni, eid, "Is Medline expensive?")
    assert "4,000" in use(o, eid, "earlier", (me, me), words="medline order")[0] and "4,000" not in use(o, eid, "earlier", (y, y), words="Medline order")[0]
    assert "Nothing like that" in use(o, eid, "earlier", (y, y), words="'; drop")[0] and "Nothing" in use(o, eid, "earlier", (y, y), words="")[0]


def test_nothing_from_google_for_who_is_no_admin(at):
    o, g, eid, web = at
    dana, d = join(web, "Dana", "user")
    yoni, y = join(web)
    for person, closed in ((d, True), (y, False), ("", False), ("gone", True)):
        o.where[eid] = (person, person)
        assert o.google.limited(eid) is closed


def test_the_night_reads_each_conversation_apart():
    m = lambda room, text, who="person": {"room": room, "who": who, "text": text, "writer": "", "status": "done", "channel": "web"}
    said = night.day_text([m("a", "One"), m("group:x", "Two"), m("a", "Three", "employee")], "Noa")
    assert said.index("One") < said.index("Three") < said.index("Two") and "with one person" in said and "with a group" in said
    assert "Conversation" not in night.day_text([m("a", "One")], "Noa") and k.ended([]) == ""


def test_a_database_from_when_there_was_one_conversation(at, tmp_path):
    o, g, eid, web = at
    connect(o, g, web, eid)
    say_(o, eid, "Hello")
    o.store.say(eid, "person", "In the group", channel=IN_ROOM, room=IN_ROOM)
    o.store.plan(eid, "Call", False, "2030-01-01T10:00", "once", [], False, 1893492000)
    me, p = o.store.employee(eid)["account"], o.store.phone(eid)
    copy = tmp_path / "old.db"
    db = sqlite3.connect(copy)
    o.store._db.backup(db)
    db.executescript("""pragma user_version=0; alter table messages drop column room; alter table waiting drop column room; alter table waiting drop column person; alter table planned drop column room;
        alter table news drop column room; alter table circles drop column person; alter table people drop column role; alter table invites drop column role;
        create table old(employee text primary key, line text not null, chat text not null, phone text not null, asking integer not null default 0, asked real not null default 0,
          owes integer not null default 0, trouble text not null default '', created real, unique(line, chat));
        insert into old select employee,line,chat,phone,asking,asked,owes,trouble,created from phones; drop table phones; alter table old rename to phones;""")
    db.close()
    for _ in range(2):
        st = Store(copy)
        assert {m["text"]: m["room"] for m in st.messages(eid)}.items() >= {"Hello": me, "In the group": IN_ROOM}.items()
        assert (st.phone(eid)["chat"], st.phone(eid)["person"], st.phone(eid)["created"]) == (p["chat"], me, p["created"]) and st.plans(eid)[0]["room"] == me
        assert [x["role"] for x in st.people(me)] == ["admin"]
        st.close()


def test_what_is_private_is_written_down_nowhere():
    said = ["Just between us, I am selling the clinic in March. Gloves come from Medline from now on.", "בינינו בלבד: דנה עוזבת. כפפות מזמינים ממדליין.",
            "Don't tell customers prices on the phone.", "The contract between us and Medline ends in May.", "אל תספרי לאף אחד, עומר מקבל 9,000", "ההסכם בינינו לבין מדליין נגמר במאי"]
    for quote, quiet in (("I am selling the clinic in March", True), ("Gloves come from Medline from now on", False), ("דנה עוזבת", True), ("כפפות מזמינים ממדליין", False),
                         ("Don't tell customers prices on the phone", False), ("The contract between us and Medline ends in May", False), ("עומר מקבל 9,000", True),
                         ("ההסכם בינינו לבין מדליין נגמר במאי", False), ("", False)):
        assert k.in_confidence(quote, said) == quiet, quote
    add = lambda text, quote: night.Change(action="add", target="", kind="fact", text=text, quote=quote, everyone=True)
    new, done, dropped = night.apply([], night.Review(changes=[add("The clinic is sold in March.", "I am selling the clinic in March"), add("Gloves come from Medline.", "Gloves come from Medline from now on")],
                                                      notes=[], summary=""), said, "night")
    assert [i["text"] for i in new] == ["Gloves come from Medline."] and dropped[0]["why"].startswith("private")
    for text in (night.REVIEW, night.NOTE):
        assert "{private}" in text
    assert k.OBVIOUS in k.soul({"name": "Noa", "job_title": "Office manager", "company": "Carmel", "character": "", "job": ""})


def test_a_group_goes_by_its_name_on_whatsapp(at):
    o, g, eid, web = at
    connect(o, g, web, eid)
    names = lambda: [(r["name"], r["with"]) for r in web.get(f"/api/employees/{eid}").json()["rooms"] if r["kind"] == "group"]
    room(o, g, web, "Noa, hi")
    assert names()[0][0] == ""                                       # the gateway doesn't tell yet
    room(o, g, web, "Noa, hi", chat_name="  Clinic \n team ")
    come(o, g, web, "888@g.us", "Noa, hi", chat_type="group", chat_name="Suppliers", **{"from": BOSS})
    assert [n for n, _ in names()] == ["Suppliers", "Clinic team"]   # every group is a chat of its own
    room(o, g, web, "Noa, hi", chat_name=None)
    assert "Clinic team" in dict(names())
    room(o, g, web, "Noa, hi", chat_name="Clinic")
    assert "Clinic" in dict(names())


def test_the_list_of_chats_shows_the_last_thing_said_and_what_is_new(at):
    o, g, eid, web = at
    connect(o, g, web, eid)
    dana, d = join(web, "Dana", "user")
    rooms = lambda c=web: c.get(f"/api/employees/{eid}/rooms").json()
    see = lambda r="", c=web: c.get(f"/api/employees/{eid}/messages", params={"seen": 1, **({"room": r} if r else {})})
    assert [r["kind"] for r in rooms()] == ["own"]                   # nobody else has written yet
    see()
    assert not rooms()[0]["new"]
    chat(o, dana, eid, "Where do the hours go?")
    own, hers = rooms()
    assert hers["id"] == d and hers["new"] and hers["last"]["who"] == "employee" and not own["new"]
    assert web.get(f"/api/employees/{eid}/messages", params={"room": d}).status_code == 200 and rooms()[1]["new"]      # fetched, not on the screen
    see(d)
    assert not rooms()[1]["new"]
    room(o, g, web, "Noa, what is open today?")                      # the boss's own words in a group are no news to the boss
    assert [r["id"] for r in rooms()] == [own["id"], IN_ROOM, d] and not rooms()[1]["new"]
    chat(o, dana, eid, "And on Friday?")
    assert [r["id"] for r in rooms()] == [own["id"], d, IN_ROOM] and rooms()[1]["new"]
    assert [r["kind"] for r in rooms(dana)] == ["own"] and rooms(dana)[0]["new"]                     # her own list is hers, and so is what she has seen
    see(c=dana)
    assert not rooms(dana)[0]["new"] and rooms()[1]["new"]
    assert see(own["id"], dana).status_code == 404 and dana.get(f"/api/employees/{eid}").json()["rooms"][0]["last"]["id"]
    mid = o.store.say(eid, "employee", "", "typing")
    see()
    o.store.finish(mid, "Here it is.")
    assert rooms()[0]["new"] and rooms()[0]["last"]["text"] == "Here it is."                         # it was still being written when they left


def test_what_was_there_before_the_list_is_not_new(tmp_path):
    s = Store(tmp_path / "p.db")
    a = s.sign_up("Carmel", "maya@example.com", "long enough")
    e = s.hire(a, {})
    s.say(e, "employee", "Good morning")
    s._do("drop table seen"); s._do("pragma user_version=0")
    s = Store(tmp_path / "p.db")
    assert not s.unseen(e, a, "")
    s.say(e, "employee", "One more thing")
    assert s.unseen(e, a, "") == {a}


def test_her_name_is_heard_in_both_alphabets(at):
    o, g, eid, web = at
    e = o.store.employee(eid)
    heard = lambda name, text: o.whatsapp.by_name({**e, "profile": {**e["profile"], "name": name}}, {"text": text, "chat_id": "999@g.us"})
    assert heard("שירה", "Shira, when do we open?") and heard("Shira", "שירה, מתי פותחים?") and heard("שירה", "thanks shira")
    assert not heard("גיא", "who is that guy") and not heard("Gil", "מה הגיל שלו? גיל 30") and heard("Gil", "Gil, hi") and not heard("שירה", "Shiraz")
    assert heard("Bobby", "bobby?") and not heard("", "hello")


def test_who_is_no_admin_gets_a_folder_of_their_own_with_the_employee(at):
    """What a manager keeps with the employee is not on the computer that it uses for the others, whatever they ask it to run."""
    o, g, eid, web = at
    (dana, d), (gil, x) = join(web, "Dana", "user"), join(web, "Gil", "user")
    me = o.store.employee(eid)["account"]
    o.folders.own(o.store.employee(eid)).add("salaries.txt", b"9")
    o.folders.company(me).add("prices.txt", b"1")
    add = lambda c, name, text: c.post(f"/api/files/add?name={name}&to={eid}", content=text, headers={"content-type": "application/octet-stream"}).json()["path"]
    hers, his = add(dana, "dana.txt", b"2"), add(gil, "gil.txt", b"3")
    assert not hers.startswith(f"@{eid}/") and hers.split("/")[0] != his.split("/")[0]
    assert web.get("/api/files/get", params={"path": hers}).content == b"2"                       # managers see all of it
    assert gil.get("/api/files/get", params={"path": hers}).status_code == 404
    read = lambda name: (lambda folder, path: folder.open(path).read())(*o.folders.find(eid, name))
    o.where[eid] = (d, d)
    who, open_ = o.building.aside(eid)
    fid = hers[1:].split("/")[0]
    assert who == d and [v.split(f"/companies/{me}/")[1] for v in open_] == ["files:/workspace:ro", f"shared/{fid}:/private", f"shared/{fid}:/folders/Dana"]
    assert read("/private/dana.txt") == read("dana.txt") == read("/folders/Dana/dana.txt") == b"2" and read("/workspace/prices.txt") == b"1"
    assert o.folders.ref(eid, "/private/dana.txt") == hers
    for name in ("/private/salaries.txt", "salaries.txt", "/folders/Gil/gil.txt", "/private/../salaries.txt"):
        with pytest.raises((ValueError, OSError)):
            read(name)
    o.where[eid] = (me, me)
    assert o.building.aside(eid) is None and read("/private/salaries.txt") == b"9" and read("/folders/Gil/gil.txt") == b"3"
    assert o.folders.theirs(o.store.employee(eid), d)["id"] == fid                                # one for each, not one for each message
    o.folders.gone(o.store.employee(eid))
    assert not (o.folders.data / "companies" / me / "shared" / fid).exists()


def test_a_photo_on_whatsapp_goes_to_the_folder_of_whoever_sent_it(at):
    o, g, eid, web = at
    dana, d = join(web, "Dana", "user")
    e = o.store.employee(eid)
    assert o.folder_of(e, "")[1] == f"@{eid}/" and o.folder_of(e, d)[1] == f"@{o.folders.theirs(e, d)['id']}/"
