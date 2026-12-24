"""Google through the gate: what an employee can do alone, what waits for a person, and what never leaves the office."""
import asyncio
import queue
import threading
from urllib.parse import parse_qs, urlparse

import pytest

pytest.importorskip("mcp")
pytest.importorskip("cryptography")
from starlette.testclient import TestClient

from portal import google as g
from portal.app import create
from tests import portal_script as story
from tests.fake_google import ID, SECRET, FakeGoogle
from tests.test_portal import hired, office, until


@pytest.fixture
def fake(monkeypatch):
    f = FakeGoogle().use(monkeypatch)
    yield f
    f.close()


@pytest.fixture
def o(tmp_path, fake):
    o = office(tmp_path, key="k" * 32, computer="an-image", google_setup="our-word")
    yield o
    o.close()


def connect(o, eid):
    account = o.store.employee(eid)["account"]
    o.google.set_client(ID, SECRET)
    state = parse_qs(urlparse(o.google.begin(eid, account, "http://x/back")).query)["state"][0]
    o.connected(o.google.back(account, state), "code-1")
    until(lambda: (o.building.desk(eid).home / "SOUL.md").read_text().count("# Email and calendar"))


@pytest.fixture
def eid(o):
    eid = hired(o)
    connect(o, eid)
    return eid


class Person:
    """Someone at the page: sees each question and presses."""

    def __init__(self, o, eid, *says):
        self.seen, self.parts, says = [], queue.Queue(), list(says)
        o.google.talking(eid, 1, self.parts)

        def press():
            while says:
                a = self.parts.get(timeout=20)["ask"]
                if a["status"] == "open":
                    self.seen.append(a)
                    o.google.decide(eid, a["id"], says.pop(0))
        threading.Thread(target=press, daemon=True).start()


def use(o, eid, name, **args):
    return asyncio.run(o.google.use(eid, name, args))


LETTER = {"to": ["dana@medline.example"], "subject": "Order", "body": "Hi Dana,\n20 boxes please.\nMaya"}


# ---- connecting ----

def test_the_way_to_google_and_back(o, fake):
    eid = hired(o)
    account = o.store.employee(eid)["account"]
    with TestClient(create(o, watch=False)) as c:
        c.cookies.set("portal", o.store.log_in(account))
        one = f"/api/employees/{eid}"
        assert c.get(one).json()["google"] is None                          # nothing to connect to yet: coming soon
        assert c.post(one + "/google", json={"action": "connect"}).status_code == 404
        ours = lambda **body: c.post("/api/google/app", json=body)
        for word in ("", "wrong", None):
            assert ours(word=word, id=ID, secret=SECRET).status_code == 404 and not o.google.client()
        back = ours(word="our-word").json()["back"]
        assert ours(word="our-word", id="wrong", secret=SECRET).status_code == 400
        assert ours(word="our-word", id=ID, secret=SECRET).status_code == 200
        assert ours(word="our-word", id=ID, secret="another-secret-1").status_code == 404 == ours(word="our-word").status_code   # once
        q = parse_qs(urlparse(c.post(one + "/google", json={"action": "connect"}).json()["go"]).query)
        assert q["redirect_uri"] == [back] == ["http://testserver/api/google/callback"]
        assert q["access_type"] == ["offline"] and q["code_challenge_method"] == ["S256"] and SECRET not in str(q)
        r = c.get("/api/google/callback", params={"state": q["state"][0], "code": "c"}, follow_redirects=False)
        assert r.headers["location"] == f"/#/e/{eid}/tools"
        got = c.get(one).json()["google"]
        assert got == {"status": "on", "email": "maya@carmel.example", "can": ["mail", "calendar"], "trouble": "", "said": ""}
        again = c.get("/api/google/callback", params={"state": q["state"][0], "code": "c"}, follow_redirects=False)
        assert again.headers["location"] == "/" and fake.forms[0]["code_verifier"]       # each sign-in counts once
        everything = c.get(one).text + c.get(one + "/files").text + c.get("/api/me").text
    assert not any(x in everything for x in (SECRET, "refresh-1", "access-1"))
    raw = b"".join(f.read_bytes() for f in o.settings.data.glob("portal.db*"))
    assert b"maya@carmel.example" in raw and b"refresh-1" not in raw and SECRET.encode() not in raw                           # locked, also on the disk


def test_without_a_word_in_the_settings_no_link_opens(tmp_path):
    o = office(tmp_path, key="k" * 32)
    assert not o.google.may_set("") and not o.google.may_set("None")
    o.close()


def test_one_google_app_serves_every_company(o, fake):
    first, second = hired(o), hired(o)
    connect(o, first)
    account = o.store.employee(second)["account"]
    assert account != o.store.employee(first)["account"]
    with TestClient(create(o, watch=False)) as c:
        c.cookies.set("portal", o.store.log_in(account))
        assert c.get(f"/api/employees/{second}").json()["google"]["status"] is None          # may connect, sees nothing of the first
        go = c.post(f"/api/employees/{second}/google", json={"action": "connect"}).json()["go"]
        assert parse_qs(urlparse(go).query)["client_id"] == [ID] and not o.google.connected(second)
        assert c.post(f"/api/employees/{first}/google", json={"action": "disconnect"}).status_code == 404


def test_only_the_company_that_began_can_finish(o, eid):
    other = o.store.sign_up("Other", "other@example.com", "long enough")
    account = o.store.employee(eid)["account"]
    state = parse_qs(urlparse(o.google.begin(eid, account, "http://x")).query)["state"][0]
    assert o.google.back(other, state) is None and o.google.back(account, state) is None   # tried once: gone


def test_a_wrong_secret_is_said_plainly(o, fake):
    eid = hired(o)
    account = o.store.employee(eid)["account"]
    o.google.set_client(ID, "not-the-right-secret")
    state = parse_qs(urlparse(o.google.begin(eid, account, "http://x")).query)["state"][0]
    with pytest.raises(g.GoogleError, match="didn't accept the client secret"):
        o.connected(o.google.back(account, state), "c")
    assert not o.google.connected(eid)


def test_a_service_that_is_switched_off(o, fake):
    fake.off = {"calendar"}
    eid = hired(o)
    connect(o, eid)
    assert o.google.trouble[eid] == "The calendar MCP API is switched off in project 123."
    assert "search_threads" in asyncio.run(o.google.tools(eid))                            # the email works all the same


def test_without_a_key_there_is_no_google(tmp_path):
    o = office(tmp_path)
    eid = hired(o)
    with TestClient(create(o, watch=False)) as c:
        c.cookies.set("portal", o.store.log_in(o.store.employee(eid)["account"]))
        assert c.get(f"/api/employees/{eid}").json()["google"] is None
        assert c.post(f"/api/employees/{eid}/google", json={"action": "connect"}).status_code == 404
    o.close()


# ---- what goes through ----

def test_the_tools_are_ours_to_choose(o, eid):
    have = asyncio.run(o.google.tools(eid))
    assert set(have) == {"search_threads", "get_thread", "create_draft", "send_message", "list_events", "get_event",
                         "create_event", "delete_event"}
    fields = have["send_message"][1].input_schema["properties"]
    assert "files" in fields and not {"attachments", "htmlBody", "draftId"} & set(fields)
    meeting = have["create_event"][1].input_schema
    assert set(meeting["properties"]) == {"summary", "startTime", "endTime", "attendees"}
    assert set(meeting["$defs"]) == {"Attendee"} and set(meeting["$defs"]["Attendee"]["properties"]) == {"email"}
    assert set(have["delete_event"][1].input_schema["properties"]) == {"eventId"} and "$defs" not in fields
    for name in ("reply", "trash_thread", "create_filter", "nothing"):
        assert use(o, eid, name, messageId="1") == (g.NONE, True)


def test_reading_needs_nobody(o, eid, fake):
    text, bad = use(o, eid, "search_threads", query="medline")
    assert "Prices for January" in text and not bad and o.store.asks(eid) == []


def test_an_email_goes_out_after_a_yes(o, eid, fake):
    o.folder(o.store.employee(eid)["account"]).add("order.csv", b"gloves,20\n")
    p = Person(o, eid, True)
    text, bad = use(o, eid, "send_message", **LETTER, files=["order.csv"])
    assert not bad and "SENT" in text
    assert p.seen[0]["what"] == {"tool": "send_message", "text": LETTER["body"], "lines": [
        ["to", "dana@medline.example"], ["subject", "Order"], ["files", "order.csv"]]}
    sent, = fake.did("send_message")
    assert {f: sent[f] for f in LETTER} == LETTER and sent["attachments"] == [
        {"filename": "order.csv", "mimeType": "text/csv", "content": "Z2xvdmVzLDIwCg=="}]
    assert [a["status"] for a in o.store.asks(eid)] == ["yes"]


@pytest.mark.parametrize("says, word", [(False, "pressed no"), (None, "Nobody pressed yes")])
def test_no_yes_no_email(o, eid, fake, says, word):
    Person(o, eid, says)
    text, bad = use(o, eid, "send_message", **LETTER)
    assert bad and word in text and "NOT done" in text and fake.did("send_message") == []


def test_with_nobody_there_nothing_goes_out(o, eid, fake):
    text, bad = use(o, eid, "send_message", **LETTER)                                     # no one is being answered
    assert bad and fake.did("send_message") == [] and o.store.asks(eid) == []


def test_a_question_closes_when_the_answer_ends(o, eid, fake):
    parts, got = queue.Queue(), []
    o.google.talking(eid, 1, parts)
    t = threading.Thread(target=lambda: got.append(use(o, eid, "send_message", **LETTER)))
    t.start()
    n = parts.get(timeout=20)["ask"]["id"]
    o.google.talking(eid)
    t.join(20)
    assert got[0][1] and not o.google.decide(eid, n, True) and fake.did("send_message") == []


def test_what_is_not_on_the_card_is_refused(o, eid, fake):
    p = Person(o, eid, True)
    assert not use(o, eid, "create_event", summary="Sales", startTime="2026-12-28T10:00:00", attendees=[{"email": "dan@x.example"}])[1]
    assert ["attendees", "dan@x.example"] in p.seen[0]["what"]["lines"] and len(o.store.asks(eid)) == 1
    for hidden in ({"draftId": "d1"}, {"htmlBody": "<b>x</b>"}, {"attachments": []}, {"surprise": "x"}):
        Person(o, eid, True)
        text, bad = use(o, eid, "send_message", **LETTER, **hidden)
        assert bad and text.startswith("Unknown: ")
    for path in ("../../../portal.db", "/etc/passwd", "missing.csv"):
        with pytest.raises(ValueError):
            use(o, eid, "send_message", **LETTER, files=[path])
    assert fake.did("send_message") == [] and len(o.store.asks(eid)) == 1


def test_a_meeting_is_shown_by_name(o, eid, fake):
    p = Person(o, eid, False, True)
    assert use(o, eid, "delete_event", eventId="ev1")[1] and "ev1" in fake.events
    assert p.seen[0]["what"]["about"] == {"summary": "Dr. Levi, team meeting", "start": "2026-12-28T10:00:00+02:00"}
    assert not use(o, eid, "delete_event", eventId="ev1")[1] and fake.events == {}


def test_googles_own_question_reaches_the_person(o, eid, fake):
    fake.asks = True
    p = Person(o, eid, True, True)
    assert not use(o, eid, "send_message", **LETTER)[1]
    assert p.seen[1]["what"]["text"] == "Allow sending to someone outside your organization?"
    assert fake.did("said") == [{"state": "state-1", "action": "accept", "content": {"approval_choice": "ALLOW_ONCE"}}]
    Person(o, eid, True, False)
    assert use(o, eid, "send_message", **LETTER)[1] and len(fake.did("send_message")) == 1


# ---- the end of it ----

def test_only_its_own_people_may_press(o, eid):
    parts = queue.Queue()
    o.google.talking(eid, 1, parts)
    threading.Thread(target=lambda: use(o, eid, "send_message", **LETTER), daemon=True).start()
    n = parts.get(timeout=20)["ask"]["id"]
    assert not o.google.decide("someone-else", n, True)
    with TestClient(create(o, watch=False)) as c:
        c.cookies.set("portal", o.store.log_in(o.store.sign_up("Other", "x@example.com", "long enough")))
        assert c.post(f"/api/employees/{eid}/answer", json={"id": n, "yes": True}).status_code == 404
        c.cookies.set("portal", o.store.log_in(o.store.employee(eid)["account"]))
        assert c.post(f"/api/employees/{eid}/answer", json={"id": n, "yes": "true"}).status_code == 400
        assert c.post(f"/api/employees/{eid}/answer", json={"id": n, "yes": False}).status_code == 200
        assert c.post(f"/api/employees/{eid}/answer", json={"id": n, "yes": True}).status_code == 400


def test_taken_back_at_google(o, eid, fake):
    fake.dead = True
    o.google.forget(eid)
    with pytest.raises(g.GoogleError, match="has ended"):
        use(o, eid, "search_threads", query="x")
    assert o.store.employee(eid)["google"] == "ended" and o.building.desk(eid).outdated(o.store.employee(eid))


def test_disconnect_and_let_go(o, eid, fake):
    second = o.hire(o.store.employee(eid)["account"], story.ANSWERS)
    until(lambda: o.store.employee(second)["status"] == "review")
    o.start(second)
    connect(o, second)
    o.disconnected(eid)                                          # the same mailbox: the colleague keeps it
    assert not [f for f in fake.forms if "revoke" in f] and not o.google.connected(eid)
    until(lambda: "# Email and calendar" not in (o.building.desk(eid).home / "SOUL.md").read_text())
    o.let_go(second)
    assert [f for f in fake.forms if "revoke" in f] == [{"revoke": "refresh-1"}] and o.store.connection(second) is None


def test_the_gate_wants_its_key(o, eid):
    import httpx
    port, key = o.google.open_gate(), o.google.key_for(eid)
    ask = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    head = {"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18"}

    def said(k):
        return httpx.post(f"http://127.0.0.1:{port}/mcp", json=ask, headers={**head, "Authorization": f"Bearer {k}"}, trust_env=False).text
    until(lambda: "search_threads" in said(key))
    assert "search_threads" not in said("wrong")
    new = o.google.key_for(eid)
    assert "search_threads" not in said(key) and "search_threads" in said(new)
