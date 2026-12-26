"""Writing to an employee who is still busy with the last message."""
import threading

import pytest

pytest.importorskip("anthropic")
from starlette.testclient import TestClient

from portal.app import create
from portal.runtime import DeskError
from tests.test_portal import FakeDesk, hired, office, until


@pytest.fixture
def busy(tmp_path, monkeypatch):
    """An employee that answers only when it is let go on: once for each `go.release()`."""
    o = office(tmp_path)
    go, eid = threading.Semaphore(0), hired(o)

    def chat(self, session, text, timeout=900):
        self.said = (self.said or []) + [text]
        yield "text", "Half "
        yield "doing", "terminal"
        assert go.acquire(timeout=10)
        if "break" in text:
            raise DeskError("The model did not answer. Try again in a moment.")
        yield "done", {"text": f"Answer {len(self.said)}", "usage": {}}
    monkeypatch.setattr(FakeDesk, "chat", chat)
    yield o, eid, go
    go.release(20)
    o.close()


def talk(o, eid):
    return [(m["who"], m["text"], m["status"]) for m in o.talk(eid)]


def said(o, eid):
    return o.building.desk(eid).said or []


def test_messages_wait_and_go_together(busy):
    o, eid, go = busy
    assert o.receive(eid, "Move the files")[1]
    until(lambda: talk(o, eid)[-1] == ("employee", "Half \n", "typing"))                       # what is there so far
    assert o.receive(eid, "And check they are gone") == (0, None) and o.receive(eid, "Thanks") == (0, None)
    assert talk(o, eid)[-2:] == [("person", "And check they are gone", "waiting"), ("person", "Thanks", "waiting")]
    assert len(said(o, eid)) == 1 and [m["text"] for m in o.store.messages(eid) if m["who"] == "person"] == ["Move the files"]
    go.release()
    until(lambda: len(said(o, eid)) == 2)
    assert said(o, eid)[1].startswith("[From the page: they wrote this while you were still working") and "And check they are gone\n\nThanks" in said(o, eid)[1]
    go.release()
    until(lambda: not o.now)
    assert talk(o, eid)[-5:] == [("person", "Move the files", "done"), ("employee", "Answer 1", "done"), ("person", "And check they are gone", "done"),
                                 ("person", "Thanks", "done"), ("employee", "Answer 2", "done")]
    o.receive(eid, "Next")
    until(lambda: len(said(o, eid)) == 3)
    assert "while you were still working" not in said(o, eid)[2]
    go.release()
    until(lambda: not o.now)


def test_taking_one_back_and_too_many(busy):
    o, eid, go = busy
    other = hired(o)
    o.receive(eid, "One")
    for i in range(10):
        o.receive(eid, f"More {i}")
    with pytest.raises(ValueError, match="Too many"):
        o.receive(eid, "Eleven")
    o.take_back(other, o.store.waiting(eid)[0]["id"])                      # not theirs
    assert len(o.store.waiting(eid)) == 10
    for w in o.store.waiting(eid)[1:]:
        o.take_back(eid, w["id"])
    go.release(2)
    until(lambda: len(said(o, eid)) == 2 and not o.now)              # for a moment between the two nobody is busy
    assert said(o, eid)[1].endswith("More 0") or "More 0" in said(o, eid)[1]
    assert "More 1" not in said(o, eid)[1] and o.store.waiting() == []


def test_after_an_answer_that_failed_the_next_still_goes(busy):
    o, eid, go = busy
    o.receive(eid, "break")
    o.receive(eid, "Still there?")
    go.release(2)
    until(lambda: len(said(o, eid)) == 2 and not o.now)
    assert [m["status"] for m in o.store.messages(eid)][-4:] == ["done", "failed", "done", "done"]


def test_a_restart_loses_nothing(busy):
    o, eid, go = busy
    o.store.wait(eid, "Written just before the restart", "web")
    go.release()
    o.refresh_all()
    until(lambda: o.store.waiting() == [] and not o.now)
    assert talk(o, eid)[-2:] == [("person", "Written just before the restart", "done"), ("employee", "Answer 1", "done")]


def test_letting_go_empties_it(busy):
    o, eid, go = busy
    o.receive(eid, "One")
    until(lambda: said(o, eid))
    o.receive(eid, "Two")
    t = threading.Thread(target=o.let_go, args=(eid,))
    t.start()
    go.release(5)
    t.join(10)
    until(lambda: not o.now)
    assert o.store.employee(eid) is None and o.store.waiting() == [] and o.store.messages(eid) == []


def test_on_the_page(busy):
    o, eid, go = busy
    c = TestClient(create(o, watch=False))
    c.cookies.set("portal", o.store.log_in(o.store.employee(eid)["account"]))
    o.receive(eid, "One")
    at = f"/api/employees/{eid}"
    assert c.post(at + "/chat", json={"text": "Two"}).json() == {"waiting": True}
    last = c.get(at + "/messages").json()[-1]
    assert (last["text"], last["status"], last["asks"]) == ("Two", "waiting", [])
    assert c.post(at + "/waiting", json={"id": last["id"]}).status_code == 200
    assert c.get(at + "/messages").json()[-1]["status"] == "typing"
