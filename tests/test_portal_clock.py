"""Reminders and jobs at a set time: when they happen, what the employee may do then, and that none is lost or done twice."""
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from portal import clock
from portal.app import create
from tests import portal_script as story
from tests.test_portal import hired, office, talk, until

TZ = ZoneInfo("Asia/Jerusalem")
at = lambda text: datetime.strptime(text, clock.AT).replace(tzinfo=TZ).timestamp()
NOON = at("2026-12-25T12:00")                # a Friday


@pytest.fixture
def o(tmp_path):
    o = office(tmp_path)
    yield o
    o.close()


def plan(o, eid, now=NOON, **args):
    return o.clock.use(eid, "plan", {"text": "Call Dana", "job": False, **args}, now)


def said(o, eid):
    return [(m["channel"], m["text"]) for m in o.store.messages(eid)][1:]          # after the first message


@pytest.mark.parametrize("args, when", [
    ({"at": "13:00"}, "2026-12-25T13:00"), ({"at": "9:30"}, "2026-12-26T09:30"), ({"at": "12:00"}, "2026-12-26T12:00"),
    ({"at": "2027-01-31T08:00"}, "2027-01-31T08:00"), ({"at": "2027-01-31 08:00:00"}, "2027-01-31T08:00"), ({"in_minutes": 30}, "2026-12-25T12:30"),
    ({"at": "09:00", "repeat": "week", "days": ["sun", "wed"]}, "2026-12-27T09:00"), ({"at": "2026-12-01T09:00", "repeat": "week"}, "2026-12-29T09:00"),
    ({"at": "2026-12-01T09:00", "repeat": "day"}, "2026-12-26T09:00"), ({"at": "2026-10-31T09:00", "repeat": "month"}, "2026-12-31T09:00")])
def test_when(o, args, when):
    eid = hired(o)
    text, bad = plan(o, eid, **args)
    assert not bad and [p["due"] for p in o.store.plans(eid)] == [at(when)], text
    assert datetime.fromtimestamp(at(when), TZ).strftime("%A %d %B %Y, %H:%M") in text


def test_in_a_few_minutes_is_to_the_second(o):
    eid = hired(o)
    plan(o, eid, now=NOON + 41, in_minutes=1)
    assert o.store.plans(eid)[0]["due"] == NOON + 101
    o.ring(False, NOON + 100)
    assert said(o, eid) == []
    for later in (101, 106, 200):                                            # and never a second time at the full minute
        o.ring(False, NOON + later)
    assert said(o, eid) == [("reminder", "Call Dana")] and not o.store.plans(eid)


@pytest.mark.parametrize("args", [{}, {"at": "2026-12-25T11:59"}, {"at": "tomorrow"}, {"at": "25:00"}, {"at": "13:00", "text": " "},
                                  {"at": "13:00", "text": "x" * 1001}, {"at": "13:00", "repeat": "hour"}])
def test_what_is_not_a_plan(o, args):
    eid = hired(o)
    text, bad = plan(o, eid, **args)
    assert bad and "NOT planned" in text and not o.store.plans(eid)


@pytest.mark.parametrize("text, shown", [
    ("לפתוח את /workspace/קבלה 1.png ולדווח", "לפתוח את קבלה 1.png ולדווח"), ("לעבור על הקבצים ב-/workspace ולכתוב", "לעבור על הקבצים בתיקיית החברה ולכתוב"),
    ("Look in /workspace/, then write.", "Look in the company's folder, then write."), ("Open /workspace/a/b.xlsx", "Open a/b.xlsx")])
def test_people_do_not_see_her_paths(o, text, shown):
    eid = hired(o)
    plan(o, eid, text=text, at="13:00")
    assert o.store.plans(eid)[0]["text"] == shown


def test_the_hour_and_the_last_day_stay():
    times, t = [], at("2027-03-25T09:00") - 1
    for _ in range(3):
        times.append(t := clock.next_time("2027-03-25T09:00", "day", [], TZ, t))      # the clocks change on the 26th
    assert [datetime.fromtimestamp(t, TZ).strftime("%d %H:%M") for t in times] == ["25 09:00", "26 09:00", "27 09:00"]
    times, t = [], at("2027-01-31T09:00") - 1
    for _ in range(4):
        times.append(t := clock.next_time("2027-01-31T09:00", "month", [], TZ, t))
    assert [datetime.fromtimestamp(t, TZ).strftime("%d.%m") for t in times] == ["31.01", "28.02", "31.03", "30.04"]


def test_a_reminder_goes_out_once_without_the_model(o):
    eid = hired(o)
    plan(o, eid, at="13:00")
    plan(o, eid, at="13:00")                                                # said twice is planned once
    o.ring(False, at("2026-12-25T12:59"))
    assert said(o, eid) == []
    o.ring(True, at("2026-12-25T13:00"))                                    # the other thread leaves it alone
    for _ in range(2):
        o.ring(False, at("2026-12-25T13:00"))
    assert said(o, eid) == [("reminder", "Call Dana")] and not o.building.desk(eid).said and not o.store.plans(eid)
    talk(o, eid, "Done, thanks")
    assert "your reminder went out: Call Dana]" in o.building.desk(eid).said[-1][1]        # so the employee knows what "done" is about
    talk(o, eid, "And now?")
    assert "went out" not in o.building.desk(eid).said[-1][1]


def test_what_was_missed_happens_once(o):
    eid = hired(o)
    plan(o, eid, at="13:00", repeat="day")
    for _ in range(3):
        o.ring(False, at("2026-12-29T15:00"))
    assert len(said(o, eid)) == 1 and o.store.plans(eid)[0]["due"] == at("2026-12-30T13:00")


def answers(o, eid, *texts):
    desk, texts, desk.got = o.building.desk(eid), list(texts), []

    def chat(session, text, timeout=900):
        desk.got.append(text)
        say = texts.pop(0)
        if isinstance(say, Exception):
            raise say
        yield "done", {"text": say(eid) if callable(say) else say, "usage": {"input_tokens": 3, "output_tokens": 1}}
    desk.chat = chat
    return desk


def test_a_job(o):
    eid = hired(o)
    more = lambda eid: plan(o, eid, at="15:00")[0]
    desk = answers(o, eid, "Two orders are open.", "NOTHING", more, RuntimeError("down"))
    plan(o, eid, text="Check the open orders", job=True, at="13:00", repeat="day")
    for day in (25, 26, 27, 28):
        for _ in range(2):
            o.ring(True, at(f"2026-12-{day}T13:00"))
    assert "Check the open orders" in desk.got[0] and "Friday 25 December 2026, 13:00" in desk.got[0] and len(desk.got) == 4
    got = said(o, eid)
    assert got[0] == ("job", "Two orders are open.") and got[1] == ("job", clock.ALONE)            # a job plans no jobs
    assert got[2][0] == "job" and got[2][1].startswith("I couldn't do what I had planned") and len(got) == 3
    assert [p["text"] for p in o.store.plans(eid)] == ["Check the open orders"] and not o.store.cut_off()


def test_a_job_that_was_cut_off_is_said(o):
    eid = hired(o)
    plan(o, eid, text="Check the orders", job=True, at="13:00")
    p, = o.store.plans(eid)
    o.clock.take(p, at("2026-12-25T13:00"))                                 # and then the portal stops
    o.building.desk(eid).outdated = lambda e: False
    o.refresh_all()
    assert "Check the orders" in said(o, eid)[0][1] and not o.store.cut_off() and not o.store.plans(eid)


def test_a_job_cancelled_while_it_waited(o):
    eid = hired(o)
    desk = answers(o, eid, "Never")
    plan(o, eid, job=True, at="13:00")
    with o.lock(eid):
        t = threading.Thread(target=o.ring, args=(True, at("2026-12-25T13:00")))
        t.start()
        time.sleep(0.1)
        o.store.unplan(eid, o.store.plans(eid)[0]["id"])
    t.join(5)
    assert not desk.got and said(o, eid) == []


def test_looking_and_cancelling(o):
    eid, other = hired(o), hired(o)
    assert o.clock.use(eid, "plans", {}, NOON) == ("It is now Friday 25 December 2026, 12:00.\nNothing is planned.", False)
    plan(o, eid, at="09:00", repeat="week", days=["wed", "sun"])
    p, = o.store.plans(eid)
    assert f"{p['id']}. Sunday 27 December 2026, 09:00, every week on wed, sun (a reminder): Call Dana" in o.clock.use(eid, "plans", {}, NOON)[0]
    assert o.clock.use(other, "cancel_plan", {"id": p["id"]}, NOON) == (clock.NOT_THERE, True) and o.store.plans(eid)
    assert not o.clock.use(eid, "cancel_plan", {"id": p["id"]}, NOON)[1] and not o.store.plans(eid)
    for n in range(clock.MOST + 1):
        got = plan(o, eid, text=f"Number {n}", at="13:00")
    assert got == (clock.FULL, True)
    o.let_go(eid)
    assert not o.store.plans(eid)


def test_on_the_page(o):
    from starlette.testclient import TestClient
    with TestClient(create(o, watch=False)) as c:
        c.post("/api/signup", json={"company": "Carmel", "email": "m@x.example", "password": "long enough"})
        c.post("/api/company", json={"answers": {"you": "Maya", "business": "A clinic", "people": "Dana"}})
        e = c.post("/api/employees", json={"answers": story.ANSWERS, "tz": "Asia/Jerusalem"}).json()["id"]
        until(lambda: o.store.employee(e)["status"] == "review")
        o.start(e)
        plan(o, e, at="13:00", now=time.time())
        theirs = hired(o)
        plan(o, theirs, at="13:00", now=time.time())
        p, = c.get(f"/api/employees/{e}").json()["plans"]
        assert p["text"] == "Call Dana"
        assert c.post(f"/api/employees/{e}/plans", json={"id": o.store.plans(theirs)[0]["id"]}).status_code == 400
        assert c.post(f"/api/employees/{e}/plans", json={"id": p["id"]}).status_code == 200
        assert c.get(f"/api/employees/{e}").json()["plans"] == [] and o.store.plans(theirs)


def test_people_read_names_not_places():
    from portal.clock import people
    assert people("הקבצים נפלו שוב ל-workspace, אקרא אותם") == "הקבצים נפלו שוב לתיקיית החברה, אקרא אותם"
    assert people("It is in /private/offer.pdf and in /workspace.") == "It is in offer.pdf and in the company's folder."
    for same in ("We use Google Workspace.", "https://x.example/workspace/a", "https://workspace.google.com", "admin@workspace.example", "a co-workspace"):
        assert people(same) == same
