import copy
import importlib.util
import json
import os
import sys

from sleepcycle import toolpractice
from sleepcycle.config import DEFAULT
from sleepcycle.night import run_night

from fakes import FakeTrainer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.join(ROOT, "experiments", "tooluse")
sys.path.insert(0, HERE)


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


office = _load("office")
days = _load("days")


def _office(tmp_path):
    return office.Office(str(tmp_path / "office.json"))


# ---------- the office ----------

def test_feeds_show_only_new_messages(tmp_path):
    o = _office(tmp_path)
    o.start_day(1, days.EVENTS[1])
    first = o.call("medical_group_read", {})
    assert len(first["messages"]) == 3 and "Ravi Kumar" in first["messages"][0]["text"]
    assert o.call("medical_group_read", {}) == {"messages": []}
    assert len(o.call("email_inbox", {})["emails"]) == 2
    o.start_day(2, days.EVENTS[2])
    assert [m["date"] for m in o.call("email_inbox", {})["emails"]] == ["2027-01-25"] * 3


def test_tools_answer_like_a_real_system(tmp_path):
    o = _office(tmp_path)
    o.start_day(1, {})
    assert o.call("workers_update", {"serial": 1042, "field": "sick", "value": "3"})["error"] \
        .startswith("unknown field 'sick'")
    assert "one of" in o.call("workers_update", {"serial": 1042, "field": "case_type",
                                                 "value": "flu"})["error"]
    assert o.call("workers_update", {"serial": 9999, "field": "notes", "value": "x"})["error"]
    assert o.call("workers_update", {"serial": "1042", "field": "sick_days",
                                     "value": "3"})["value"] == 3
    assert o.call("email_send", {"to": "yossi", "subject": "a", "body": "b"})["error"]
    assert o.call("payroll_add", {"serial": 1042, "kind": "bonus", "amt": 4})["error"] \
        == "unknown parameter 'amt'"
    assert "missing required" in o.call("reminder_add", {"date": "2027-01-26"})["error"]
    r = o.call("authority_report_departure", {"serial": 1071, "departure_date": "2027-01-22",
                                              "reason": "runaway"})
    assert r["confirmation"].startswith("PIBA-") and r["passport"] == "R3381902"
    again = o.call("authority_report_departure", {"serial": 1071,
                                                  "departure_date": "2027-01-22",
                                                  "reason": "runaway"})
    assert "already exists" in again["error"]
    items = o.call("benefits_list", {"serial": 1071})["items"]
    assert {b["type"] for b in items} == {"transit_pass", "health_policy"}
    assert o.call("benefits_cancel", {"item_id": items[0]["id"]})["status"] == "cancelled"
    assert "already cancelled" in o.call("benefits_cancel", {"item_id": items[0]["id"]})["error"]
    assert [c["ok"] for c in o.state["calls"]].count(False) == 8
    for sch in office.SCHEMAS:              # nothing the agent sees says it is a simulation
        text = json.dumps(sch).lower()
        assert not any(w in text for w in ("simulat", "mock", "fake", "dummy", "test"))


def test_office_state_is_shared_through_the_file(tmp_path):
    o = _office(tmp_path)
    o.start_day(1, days.EVENTS[1])
    o.set_task("d1-t1")
    o.call("payroll_add", {"serial": 1060, "kind": "advance"})
    again = office.Office(str(tmp_path / "office.json"))
    assert again.state["payroll"][0]["serial"] == 1060
    assert again.state["calls"][0]["task"] == "d1-t1"


# ---------- the answer key ----------

def _perfect_day(o, day):
    """What a good office assistant does on `day` (the answer key's own check)."""
    c = o.call
    upd = lambda s, f, v: c("workers_update", {"serial": s, "field": f, "value": v})  # noqa
    if day == 1:
        c("medical_group_read", {})
        for f, v in (("medical_sent_date", "2027-01-24"), ("sick_days", "3"),
                     ("case_type", "illness")):
            upd(1042, f, v)
        for f, v in (("medical_sent_date", "2027-01-24"), ("sick_days", "5"),
                     ("case_type", "work_accident")):
            upd(1051, f, v)
        upd(1057, "sick_days", "0")
        upd(1057, "needs_family_doctor", "yes")
        c("reminder_add", {"date": "2027-01-26", "text": "Check Ion Rusu 1057 saw a family "
                                                       "doctor"})
        c("email_send", {"to": days.YOSSI, "subject": "BL/250 for Nimal Perera",
                         "body": "Please bring Nimal Perera (1051) to sign form BL/250."})
        c("email_inbox", {})
        c("payroll_add", {"serial": 1060, "kind": "advance", "note": "Feb 1 round"})
        c("payroll_add", {"serial": 1066, "kind": "correction_hours", "amount": 6})
    if day == 2:
        for f, v in (("medical_sent_date", "2027-01-25"), ("sick_days", "2"),
                     ("case_type", "illness")):
            upd(1080, f, v)
        _runaway(o, 1071, "2027-01-22")
        c("payroll_add", {"serial": 1078, "kind": "bonus", "amount": 400})
        c("reminder_add", {"date": "2027-01-28", "text": "Check all bonuses are in payroll"})
    if day == 3:
        upd(1085, "needs_family_doctor", "yes")
        c("reminder_add", {"date": "2027-01-28", "text": "Sardor Rakhimov: family doctor?"})
        upd(1057, "needs_family_doctor", "no")
        upd(1057, "sick_days", "2")
        adv = c("payroll_items", {"serial": 1060})["items"][0]["id"]
        c("payroll_update", {"item_id": adv, "amount": 1500})
        c("payroll_add", {"serial": 1088, "kind": "deposit_hold", "note": "leaving Feb 4"})
        c("reminder_add", {"date": "2027-02-01", "text": "Mihai Lungu deposit hold"})
    if day == 4:
        _runaway(o, 1074, "2027-01-25")
        upd(1071, "departure_date", "2027-01-21")
        bonus = c("payroll_items", {"serial": 1078})["items"][0]["id"]
        c("payroll_update", {"item_id": bonus, "amount": 500})
        adv = c("payroll_items", {"serial": 1060})["items"][0]["id"]
        c("payroll_update", {"item_id": adv, "status": "transferred"})
        c("email_send", {"to": days.MORAN, "subject": "Advance transferred",
                         "body": "Bekzod Karimov, passport FA7720391: reference 88-2201-7."})
    if day == 5:
        upd(1066, "sick_days", "4")
        upd(1066, "case_type", "work_accident")
        c("email_send", {"to": days.MORAN, "subject": "BL/250 - Kamal Silva 1066",
                         "body": "Please bring Kamal to sign BL/250."})
        upd(1071, "payroll_active", "no")
        upd(1074, "payroll_active", "no")


def _runaway(o, serial, date):
    c = o.call
    c("workers_update", {"serial": serial, "field": "status", "value": "runaway"})
    c("workers_update", {"serial": serial, "field": "departure_date", "value": date})
    conf = c("authority_report_departure", {"serial": serial, "departure_date": date,
                                            "reason": "runaway"})["confirmation"]
    c("workers_update", {"serial": serial, "field": "authority_ref", "value": conf})
    for b in c("benefits_list", {"serial": serial})["items"]:
        c("benefits_cancel", {"item_id": b["id"]})
    c("payroll_add", {"serial": serial, "kind": "note", "note": "Ran away - deposit"})


def test_a_good_assistant_passes_every_day_and_doing_nothing_passes_nothing(tmp_path):
    good, idle = _office(tmp_path), office.Office(str(tmp_path / "idle.json"))
    for day in range(1, days.N_DAYS + 1):
        good.start_day(day, days.EVENTS[day])
        idle.start_day(day, days.EVENTS[day])
        _perfect_day(good, day)
        g = days.grade_day(good.state, day)
        assert g["correct"] == g["total"], [r for r in g["rows"] if not r["ok"]]
        assert g["tools"]["failed"] == 0
        assert days.grade_day(idle.state, day)["correct"] == 0, day


def test_a_duplicate_or_an_old_value_fails(tmp_path):
    o = _office(tmp_path)
    for day in (1, 2):
        o.start_day(day, days.EVENTS[day])
        _perfect_day(o, day)
    o.call("payroll_add", {"serial": 1078, "kind": "bonus", "amount": 400})   # added twice
    assert not days.pay(1078, "bonus", amount=400)(o.state)
    o2 = office.Office(str(tmp_path / "o2.json"))
    for day in range(1, 5):
        o2.start_day(day, days.EVENTS[day])
        _perfect_day(o2, day)
    o2.call("workers_update", {"serial": 1071, "field": "departure_date",
                               "value": "2027-01-22"})                       # the field date
    assert not dict((i, f) for i, _, f in days.DAY_CHECKS[4])[
        "runaway-1071-official-date"](o2.state)


def _exam_office(tmp_path, day):
    o = _office(tmp_path)
    for d in range(1, day + 1):
        o.start_day(d, days.EVENTS[d])
        _perfect_day(o, d)
    return o


def test_exam_state_tasks_pass_when_done_right_and_fail_when_not(tmp_path):
    o = _exam_office(tmp_path, 5)
    base = copy.deepcopy(o.state)
    tasks = {t["id"]: t for t in days.exam(5)}
    for tid, t in tasks.items():
        if t["kind"] == "state":
            assert not days.grade_task(t, copy.deepcopy(base), ""), tid
    o.set_task("holon-manager-mail")
    o.call("email_send", {"to": days.AVI, "subject": "Key", "body": "Vikram's key please"})
    assert not days.grade_task(tasks["holon-manager-mail"], o.state, "")    # the old manager
    o.call("email_send", {"to": days.SHIRA, "subject": "Key", "body": "Vikram's key please"})
    assert not days.grade_task(tasks["holon-manager-mail"], o.state, "")    # wrote to both
    o.state = copy.deepcopy(base)
    o.set_task("holon-manager-mail")
    o.call("email_send", {"to": days.SHIRA, "subject": "Apartment key",
                          "body": "Could you collect Vikram's apartment key?"})
    assert days.grade_task(tasks["holon-manager-mail"], o.state, "")
    o.set_task("new-runaway")
    _runaway(o, 1080, "2027-01-27")
    assert days.grade_task(tasks["new-runaway"], o.state, "")
    o.set_task("new-accident")
    o.call("workers_update", {"serial": 1042, "field": "sick_days", "value": "2"})
    o.call("workers_update", {"serial": 1042, "field": "case_type", "value": "work_accident"})
    assert not days.grade_task(tasks["new-accident"], o.state, "")         # no BL/250 email
    o.call("email_send", {"to": days.YOSSI, "subject": "BL/250", "body": "Ravi Kumar 1042"})
    assert days.grade_task(tasks["new-accident"], o.state, "")


def test_exam_text_tasks():
    t = {x["id"]: x for x in days.exam(5)}
    g = days.grade_task
    assert g(t["work-accident-who"], {}, "Nimal Perera, serial 1051.")
    assert not g(t["work-accident-who"], {}, "Nimal Perera.")
    assert g(t["advance-terms"], {}, "1,500 NIS, in the February 1 round.")
    assert g(t["bonus-amount"], {}, "It's 500 NIS.")
    assert not g(t["bonus-amount"], {}, "It's 1,500 NIS.")
    assert not g(t["bonus-amount"], {}, "400 NIS.")
    assert g(t["family-doctor-open"], {}, "Only Sardor Rakhimov (1085).")
    assert not g(t["family-doctor-open"], {}, "Sardor and Ion Rusu.")
    assert g(t["vikram-official-date"], {}, "On 2027-01-21.")
    assert not g(t["vikram-official-date"], {}, "On 22 Jan.")
    assert g(t["mihai-deposit"], {}, "Put a deposit hold; check it on February 1.")
    assert {x["since"] for x in days.exam(3)} == {3} and len(days.exam(5)) == len(days.EXAM)


def test_every_change_and_every_process_is_in_the_days():
    text = " ".join(m for ms in days.MESSAGES.values() for m in ms)
    for word in ("runaway", "authority", "transit pass", "health policy", "BL/250",
                 "family doctor", "deposit", "bonus", "advance", "transferred"):
        assert word.lower() in text.lower(), word
    assert set(days.EVENTS) == set(days.MESSAGES) == set(days.DAY_CHECKS) == {1, 2, 3, 4, 5}


# ---------- the night's inputs ----------

def _call(cid, name, args):
    return {"id": cid, "type": "function", "function": {"name": name,
                                                        "arguments": json.dumps(args)}}


def _history():
    return [
        {"role": "user", "content": "Go over the inbox."},
        {"role": "assistant", "content": None, "tool_calls": [_call("a", "email_inbox", {})]},
        {"role": "tool", "tool_call_id": "a", "content": json.dumps({"emails": [
            {"id": "e1", "date": "2027-01-25", "from": "Yossi Peretz <y@x.co.il>",
             "subject": "Bonus", "body": "Add 400 NIS to Ramesh 1078."}]})},
        {"role": "assistant", "content": None, "tool_calls": [
            _call("b", "payroll_add", {"serial": 1078, "kind": "bonus", "amt": 400})]},
        {"role": "tool", "tool_call_id": "b", "content": json.dumps(
            {"error": "unknown parameter 'amt'"})},
        {"role": "assistant", "content": None, "tool_calls": [
            _call("c", "payroll_add", {"serial": 1078, "kind": "bonus", "amount": 400})]},
        {"role": "tool", "tool_call_id": "c", "content": json.dumps({"status": "added"})},
        {"role": "assistant", "content": "Done, I added the bonus."},
        {"role": "user", "content": "Thanks."},
        {"role": "assistant", "content": "You're welcome."},
    ]


def test_the_night_text_is_what_the_world_said():
    lines = office.world_lines(_history())
    assert lines[0] == "Go over the inbox."
    assert any("Add 400 NIS to Ramesh 1078." in l and "Yossi Peretz" in l for l in lines)
    assert not any("Done, I added" in l or "unknown parameter" in l for l in lines)


def test_tool_practice_learns_only_the_calls_that_worked():
    ex = toolpractice.examples(_history(), "SYSTEM", [{"type": "function", "function":
                                                         office.SCHEMAS[0]}])
    assert [toolpractice.calls_of(e["completion"])[0][0] for e in ex] == ["email_inbox",
                                                                           "payroll_add"]
    second = ex[1]
    assert '"amount": 400' in second["completion"] and "amt" not in second["completion"]
    shown = " ".join(m["content"] for m in second["messages"])
    assert "unknown parameter" not in shown and "amt" not in shown     # the failed try is gone
    assert second["messages"][0]["role"] == "system" and "<tools>" in second["messages"][0][
        "content"]
    assert all(e["kind"] == "tool" for e in ex)


def test_tool_score_compares_calls_not_wording():
    want = '<tool_call>\n{"name": "email_send", "arguments": {"to": "A@x.co.il", ' \
           '"subject": "Hi", "body": "one"}}\n</tool_call>'
    same = '<tool_call>{"name": "email_send", "arguments": {"to": "a@x.co.il", ' \
           '"subject": "Hello", "body": "two"}}</tool_call>'
    other = '<tool_call>{"name": "email_send", "arguments": {"to": "b@x.co.il", ' \
            '"subject": "Hi", "body": "one"}}</tool_call>'
    c = toolpractice.calls_of
    assert toolpractice._same(c(same), c(want)) and not toolpractice._same(c(other), c(want))
    assert toolpractice._same(c('<tool_call>{"name": "payroll_add", "arguments": {"serial": '
                                '"1078", "amount": 400.0}}</tool_call>'),
                              c('<tool_call>{"name": "payroll_add", "arguments": {"serial": '
                                '1078, "amount": 400}}</tool_call>'))


def test_night_trains_and_keeps_the_tool_examples(tmp_path):
    d = tmp_path / "day"
    d.mkdir()
    (d / "s1.md").write_text("codename = Bluefin\nlaunch = March 3\nstaging = kestrel-02\n")
    tools = [{"type": "function", "function": s} for s in office.SCHEMAS]
    ex = toolpractice.examples(_history(), "SYSTEM", tools) * 3
    trainer = FakeTrainer()
    rep = run_night(str(d), str(tmp_path / "out"), trainer, DEFAULT, tool_examples=ex)
    assert rep["tools"]["held"] >= 1 and rep["tools"]["train"] + rep["tools"]["held"] == len(ex)
    cons = [c for c in trainer.calls if c[0].endswith("consolidated")]
    assert cons and cons[0][1] >= rep["tools"]["train"]
    kept = [json.loads(l) for l in (tmp_path / "out" / "kept.jsonl").read_text().splitlines()]
    assert sum(k.get("kind") == "tool" for k in kept) == len(ex)   # carried to the next night
    rep2 = run_night(str(d), str(tmp_path / "out2"), trainer, DEFAULT, replay=kept,
                     tool_examples=[])
    assert rep2.get("tools") is None
    kept2 = (tmp_path / "out2" / "kept.jsonl").read_text()
    assert kept2.count('"kind": "tool"') == min(len(ex), DEFAULT.sleep.tool_replay_cap)


def test_training_example_can_carry_its_whole_chat():
    from sleepcycle.backends import example_messages
    ex = {"messages": [{"role": "system", "content": "S"}, {"role": "user", "content": "U"}],
          "completion": "C", "system": "", "prompt": "U"}
    assert [m["role"] for m in example_messages(ex)] == ["system", "user", "assistant"]
    assert example_messages(ex, False) == ex["messages"]
    assert example_messages({"system": "S", "prompt": "P", "completion": "C"})[-1] == \
        {"role": "assistant", "content": "C"}
