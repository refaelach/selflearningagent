"""An emoji on a message itself, in both directions."""
import time

import pytest

pytest.importorskip("anthropic")
pytest.importorskip("cryptography")

from portal import whatsapp as w
from tests.test_portal import FakeDesk, until
from tests.test_portal_whatsapp import GUEST, IN_ROOM, MAYA, ROOM, at, come, connect, meant, room, says, turn  # noqa: F401


def puts(o, eid, monkeypatch, emoji, final):
    """The employee puts this emoji on whatever it is told, and then says this."""
    def chat(self, session, text, before="", timeout=900):
        self.said, self.before = (self.said or []) + [(session, text)], before
        if emoji:
            assert not o.clock.use(eid, "react", {"emoji": emoji}, time.time())[1]
            yield "doing", "react"
        for part in (final[:4], final[4:]):
            yield "text", part
        yield "done", {"text": final, "usage": {}}
    monkeypatch.setattr(FakeDesk, "chat", chat)


def rows(web, eid, room="", **more):
    return web.get(f"/api/employees/{eid}/messages", params={**({"room": room} if room else {}), **more}).json()


def test_an_emoji_can_be_the_whole_answer(at, monkeypatch):
    o, g, eid, web = at
    connect(o, g, web, eid)
    g.sent.clear()
    rows(web, eid, seen=1)
    puts(o, eid, monkeypatch, "🙏", "NOTHING")
    m = come(o, g, web, MAYA, "Thanks!")
    assert g.marks() == [(m["id"], "🙏")] and not g.texts()
    person, answer = rows(web, eid)[-2:]
    assert (person["text"], person["mark"], answer["status"], answer["text"]) == ("Thanks!", "🙏", "mark", "")
    assert rows(web, eid, after=answer["id"], marks=1) == [person] and rows(web, eid, after=answer["id"]) == []
    chats = web.get(f"/api/employees/{eid}/rooms").json()
    assert chats[0]["last"]["text"] == "Thanks!" and not chats[0]["new"]


def test_an_emoji_and_then_the_answer(at, monkeypatch):
    o, g, eid, web = at
    connect(o, g, web, eid)
    g.sent.clear()
    puts(o, eid, monkeypatch, "👍", "The list is ready.")
    m = room(o, g, web, "Noa, make the list")
    assert g.marks(ROOM) == [(m["id"], "👍")] and g.texts(ROOM) == ["The list is ready."] and not g.marks()


def test_nothing_is_never_sent_as_a_word(at, monkeypatch):
    o, g, eid, web = at
    connect(o, g, web, eid)
    g.sent.clear()
    puts(o, eid, monkeypatch, "", "NOTHING")
    m = come(o, g, web, MAYA, "ok")
    assert g.marks() == [(m["id"], "👍")] and not g.texts()


def test_on_the_page_the_word_is_not_seen_either(at, monkeypatch):
    o, g, eid, web = at
    puts(o, eid, monkeypatch, "🙏", "NOTHING")
    r = web.post(f"/api/employees/{eid}/chat", json={"text": "Thanks"}).text
    assert "NOTH" not in r and '"status": "mark"' in r
    until(lambda: not o.now)
    assert rows(web, eid)[-2]["mark"] == "🙏" and not g.sent
    puts(o, eid, monkeypatch, "👍", "NOTe: done.")
    assert "NOTe: done." in web.post(f"/api/employees/{eid}/chat", json={"text": "Do it"}).text


def test_what_whatsapp_did_not_take_is_not_on_the_page(at, monkeypatch):
    o, g, eid, web = at
    connect(o, g, web, eid)
    puts(o, eid, monkeypatch, "🙏", "NOTHING")
    g.fail = [w.GatewayError(404, "message_not_found")]
    come(o, g, web, MAYA, "Thanks!")
    assert rows(web, eid)[-2]["mark"] == "" and not o.store.phone(eid)["trouble"]


def test_only_one_emoji_and_only_on_a_message(at):
    o, g, eid, web = at
    assert "no message" in o.clock.use(eid, "react", {"emoji": "🙏"}, time.time())[0]
    assert all(map(w.is_emoji, "🙏 ❤️ 👍🏽 😂 👨‍👩‍👧 ✅".split())) and not any(map(w.is_emoji, ["", "ok", "תודה", "👍 👍", "!", "<b>"]))


def test_a_thank_you_in_a_group_gets_an_emoji(at):
    o, g, eid, web = at
    connect(o, g, web, eid)
    room(o, g, web, "Noa, hi")
    g.sent.clear()
    meant(o, False, "🙏")                                                # nobody called: only a look, no answer
    m = room(o, g, web, "Thanks!")
    assert g.marks(ROOM) == [(m["id"], "🙏")] and not g.texts(ROOM)
    says(o, "", emoji="❤️")
    m = room(o, g, web, "Thanks Noa", who=GUEST)
    assert g.marks(ROOM)[-1] == (m["id"], "❤️") and not g.texts(ROOM) and rows(web, eid, IN_ROOM)[-1]["mark"] == "❤️"


def test_it_hears_of_an_emoji_on_its_own_message(at):
    o, g, eid, web = at
    connect(o, g, web, eid)
    come(o, g, web, MAYA, "Hello")
    its = o.store.messages(eid)[-1]
    assert its["wa"].startswith("WA")
    put = lambda emoji, on, chat=MAYA, **more: come(o, g, web, chat, emoji, type="reaction", reply_to={"id": on, "text": None}, **more)
    before = len(g.sent), len(o.store.messages(eid))
    put("👍", its["wa"])
    put("❤️", its["wa"])                                                 # another one takes its place
    put("😂", "somebody else's")
    assert (len(g.sent), len(o.store.messages(eid))) == before           # no answer to an emoji
    assert rows(web, eid)[-1]["mark"] == "❤️"
    come(o, g, web, MAYA, "Next")
    said = o.building.desk(eid).said[-1][1]
    assert "They put ❤️ on your message “Got it: " in said and "never a yes" in said and "👍 on" not in said and "😂" not in said
    put("👍", o.store.messages(eid)[-1]["wa"])
    put("", o.store.messages(eid)[-1]["wa"])                             # taken off again
    come(o, g, web, MAYA, "And now?")
    assert "on your message" not in o.building.desk(eid).said[-1][1]


def test_in_a_group_it_hears_who_put_it(at):
    o, g, eid, web = at
    connect(o, g, web, eid)
    room(o, g, web, "Noa, hi")
    come(o, g, web, ROOM, "🙏", chat_type="group", type="reaction", reply_to={"id": o.store.messages(eid)[-1]["wa"], "text": None}, **{"from": GUEST})
    room(o, g, web, "Noa, next")
    assert f"{w.name_of(GUEST)} put 🙏 on your message" in o.building.desk(eid).said[-1][1]


def test_an_emoji_is_no_yes(at):
    o, g, eid, web = at
    connect(o, g, web, eid)
    n = o.store.ask(eid, o.store.say(eid, "employee", "Shall I?"), {"tool": "send_message", "lines": [], "text": "x"}, ("send_message", {}))
    o.store.asking(o.store.phone(eid), n)
    come(o, g, web, MAYA, "👍", type="reaction", reply_to={"id": "x", "text": "Send this email?"})
    assert o.store.asked(eid, n)["status"] == "open"


def test_a_message_that_waited_gets_its_own_emoji(at, monkeypatch):
    o, g, eid, web = at
    connect(o, g, web, eid)
    o.now[eid] = {"id": 0, "text": ""}                                   # busy with something else
    m = g.message(MAYA, "Thanks!")
    o.whatsapp.handle(o.store.phone(eid)["line"], MAYA, [m])
    assert o.store.waiting(eid)[0]["wa"] == m["id"]
    puts(o, eid, monkeypatch, "🙏", "NOTHING")
    del o.now[eid]
    o.next(eid)
    turn(o)
    assert g.marks() == [(m["id"], "🙏")]


def test_an_emoji_and_words_for_somebody_else_too(at):
    o, g, eid, web = at
    connect(o, g, web, eid)
    room(o, g, web, "Noa, hi")
    g.sent.clear()
    says(o, "What news! Congratulations.", emoji="🥳")
    m = room(o, g, web, "Noa, we signed the new clinic", who=GUEST)
    assert g.marks(ROOM) == [(m["id"], "🥳")] and g.texts(ROOM) == ["What news! Congratulations."]
    assert "reaction" in g.sent[0]                                      # the emoji comes first
    asked = lambda: [p for shape, p in o.brain.asked if shape == "Guest"][-1]
    assert asked().endswith("[Answer in the language of this message, not in Hebrew.]")
    room(o, g, web, "Noa, מתי פותחים?", who={**GUEST, "name": "Dana"})
    assert asked().endswith("[Answer in Hebrew.]")
