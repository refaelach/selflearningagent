import copy
import dataclasses
import importlib.util
import json
import os
import sys

import pytest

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
    for word in ("runaway", "authority", "rav kav", "health policy", "BL/250",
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


# ---------- pilot v2: stock Hermes, office plugin, the dreamer sleeps from inside Hermes ----------

def test_bridged_calls_name_the_office_tool():
    assert office.bridged_name("email_inbox", "{}") == "email_inbox"
    assert office.bridged_name("tool_call", json.dumps({"name": "email_inbox"})) == "email_inbox"
    one = json.dumps({"calls": [{"name": "medical_group_read", "arguments": {}}]})
    assert office.bridged_name("tool_call", one) == "medical_group_read"
    two = json.dumps({"calls": [{"name": "a"}, {"name": "b"}]})
    assert office.bridged_name("tool_call", two) == "tool_call"
    hist = [{"role": "user", "content": "inbox pls"},
            {"role": "assistant", "content": None, "tool_calls": [
                _call("x", "tool_call", {"name": "email_inbox", "arguments": {}})]},
            {"role": "tool", "tool_call_id": "x", "content": json.dumps({"emails": [
                {"id": "e1", "date": "2027-01-25", "from": "Moran", "subject": "Hi",
                 "body": "Bekzod's advance is 1,500 NIS."}]})}]
    lines = office.world_lines(hist)
    assert lines[0] == "inbox pls" and "1,500 NIS" in lines[1]


def test_pilot_runner_on_stock_hermes(tmp_path, monkeypatch):
    """Both arms get the office plugin; only the dreamer's home has the dreamer and only its
    plugin naps (on the whole session); exams restore office and home."""
    from fakes import FakeGenerator
    from sleepcycle import backends, server
    run = _load("run")
    trainer = FakeTrainer()
    monkeypatch.setattr(backends, "HFTrainer", lambda cfg: trainer)
    monkeypatch.setattr(backends, "preflight", lambda cfg: {})
    monkeypatch.setattr(backends, "organizer_generator", lambda cfg, org: FakeGenerator())

    class Srv:
        def shutdown(self):
            pass
    cap = {}

    def fake_serve(brain, port):
        cap["brain"] = brain
        brain.tools_seen = {s["name"]: {"type": "function", "function": s}
                            for s in office.SCHEMAS}
        return Srv()
    monkeypatch.setattr(server, "serve", fake_serve)
    naps = []

    def fake_hermes(args, home, port, arm, extra_env=None):
        extra_env = extra_env or {}
        off = office.Office(args[args.index("--office") + 1])
        if "--live-day" in args:
            day = int(args[args.index("--live-day") + 1])
            off.set_task(f"d{day}-t1")
            r = off.call("medical_group_read", {})
            hist = [{"role": "user", "content": days.MESSAGES[day][0]},
                    {"role": "assistant", "content": None,
                     "tool_calls": [_call("c1", "medical_group_read", {})]},
                    {"role": "tool", "tool_call_id": "c1", "content": json.dumps(r)}]
            json.dump({"day": day, "log": [], "history": hist},
                      open(args[args.index("--out-path") + 1], "w"))
            assert ("DREAMER_NIGHT_SESSION" in extra_env) == (arm == "dreamer")
            if arm == "dreamer":               # what the plugin sends when Hermes ends the day
                b = cap["brain"]
                text, tex, probes = b.night_inputs(hist)
                naps.append((day, text, len(tex)))
                assert probes and all(p["tools"] for p in probes)    # every message, office tools
                row = b.nap(hist, text=text, tool_examples=tex, behavior_probes=probes)
                with open(extra_env["DREAMER_LOG"], "a") as f:
                    f.write(json.dumps(row, default=str) + "\n")
        else:
            q = json.load(open(args[args.index("--exam-q") + 1]))
            off.set_task(q["id"])
            off.call("reminder_add", {"date": "2027-02-01", "text": "exam scribble"})
            open(os.path.join(home, "MEMORY.md"), "w").write("exam scribble")
            json.dump({"reply": "Nimal Perera 1051"},
                      open(args[args.index("--out-path") + 1], "w"))
    kill = [("dreamer", "--live-day"), ("hermes", "--exam-day")]

    def killed_once(args, home, port, arm, extra_env=None):
        """The box's supervisor kills the run in the dreamer's day 2, then in an exam."""
        if kill and (arm, args[0]) == kill[0] and (args[0] == "--exam-day" or args[1] == "2"):
            kill.pop(0)
            open(os.path.join(home, "MEMORY.md"), "w").write("half-done")
            raise KeyboardInterrupt
        assert not os.path.exists(os.path.join(home, "MEMORY.md"))     # each start is clean
        fake_hermes(args, home, port, arm, extra_env)
    monkeypatch.setattr(run, "_hermes", killed_once)
    monkeypatch.setattr(run, "tool_smoke", lambda gen, out, **k: {
        "ok": True, "rows": [{"calls": ["email_inbox"]}]})
    monkeypatch.setattr(run, "rule_smoke", lambda gen, out, **k: {"ok": True})
    out = tmp_path / "pilot"
    with pytest.raises(KeyboardInterrupt):
        run.main(["--out", str(out), "--days", "3"])
    with pytest.raises(KeyboardInterrupt):
        run.main(["--out", str(out), "--days", "3"])      # cut off in the middle of an exam
    ed = out / "exam_hermes_day03"
    first = set(ed.glob("*.answer.json"))
    assert not (out / "exam_hermes_day03.json").exists() and not kill
    asked = []
    monkeypatch.setattr(run, "_hermes", lambda args, *a, **k: (asked.append(args[:2]), killed_once(
        args, *a, **k))[1])
    run.main(["--out", str(out), "--days", "3"])
    # it goes on where it stopped, and the exam leaves nothing behind
    assert asked.count(["--exam-day", "3"]) == 2 * len(days.exam(3)) - len(first)
    assert not list(out.glob("before_*")) and not list(out.glob("*/desk*"))
    assert not list(out.glob("*/hermes_home/MEMORY.md"))
    assert "exam scribble" not in (out / "hermes" / "office.json").read_text()
    st = json.load(open(out / "state.json"))
    assert st["smoke"] == [["email_inbox"]]
    assert st["done"] == 3 and len(st["nights"]) == 3
    assert [d for d, _, _ in naps] == [1, 2, 3]            # the killed day was done over
    assert "Medical group" in naps[0][1] and naps[0][2] >= 1   # world text + tool practice
    assert set(st["compare"]) == {"3-all", "3-memory", "3-tasks"}
    for arm in ("hermes", "dreamer"):
        home = out / arm / "hermes_home"
        cfg = open(home / "config.yaml").read()
        assert "- office" in cfg and (home / "plugins" / "office" / "__init__.py").exists()
        assert ("provider: dreamer" in cfg) == (arm == "dreamer")
        assert "nudge_interval" not in cfg and "threshold_tokens" not in cfg
        assert "tool_search:" in cfg and "enabled: \"off\"" in cfg
        assert not (home / "MEMORY.md").exists()               # the exam left no trace
        st_off = json.load(open(out / arm / "office.json"))
        assert not any(r["text"] == "exam scribble" for r in st_off["reminders"])
    ex = json.load(open(out / "exam_dreamer_day03.json"))
    assert any(r["id"] == "work-accident-who" and r["correct"] for r in ex["rows"])


def test_dreamer_plugin_sleeps_on_the_whole_session(monkeypatch, tmp_path):
    import types
    mp = types.ModuleType("agent.memory_provider")
    mp.MemoryProvider = object
    monkeypatch.setitem(sys.modules, "agent", types.ModuleType("agent"))
    monkeypatch.setitem(sys.modules, "agent.memory_provider", mp)
    spec = importlib.util.spec_from_file_location(
        "dreamer_plugin2", os.path.join(ROOT, "integrations", "hermes", "dreamer", "__init__.py"))
    plug = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plug)
    sent = []

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"slept": true}'
    monkeypatch.setattr(plug.urllib.request, "urlopen",
                        lambda req, timeout=None: sent.append(json.loads(req.data)) or Resp())
    monkeypatch.setenv("DREAMER_NIGHT_TURNS", "1")
    monkeypatch.setenv("DREAMER_NIGHT_SESSION", "1")
    p = plug.DreamerProvider()
    p.initialize("s1")
    p.on_turn_start(1, "inbox pls")
    session = [{"role": "user", "content": "inbox pls"},
               {"role": "assistant", "tool_calls": [_call("a", "email_inbox", {})]},
               {"role": "tool", "tool_call_id": "a", "content": "{}"}]
    p.on_session_end(session)
    p.shutdown()
    p.shutdown()
    assert len(sent) == 1 and sent[0]["session"] is True and sent[0]["messages"] == session


def test_token_budget_shrinks_the_micro_batch_for_long_rows():
    from sleepcycle.backends import token_micro, batch_plan
    assert token_micro(8, 300, 8192) == 8                 # short fact rows: full micro-batch
    assert token_micro(8, 4096, 8192) == 2                # long tool rows: two at a time
    assert token_micro(8, 9000, 8192) == 1 and token_micro(8, 4096, 0) == 8
    assert batch_plan(32, token_micro(8, 4096, 8192)) == (2, 16)   # same 32 per update


def _probe_history():
    return [{"role": "user", "content": "PROBE morning, traffic was insane"},
            {"role": "assistant", "content": "Good morning!"},
            {"role": "user", "content": "PROBE thanks, bye"}]


def test_behaviour_probes_offer_the_tools_and_spot_made_up_ones():
    tools = [{"type": "function", "function": s} for s in office.SCHEMAS]
    ps = toolpractice.probes(_probe_history(), "SYSTEM", tools)
    assert len(ps) == 2 and "medical_group_read" in ps[0]["tools"]
    assert ps[0]["messages"][-1]["content"].startswith("PROBE morning")
    names = ps[0]["tools"]
    assert toolpractice.action("Good morning!", names) == ("reply", "")
    assert toolpractice.action('<tool_call>{"name": "email_inbox", "arguments": {}}</tool_call>',
                               names) == ("call", "email_inbox")
    assert toolpractice.action('<tool_call>{"name": "traffic_report", "arguments": {}}'
                               '</tool_call>', names)[0] == "unknown"


class _MadeUpTools(FakeTrainer):
    """Every trained adapter answers the day's messages with a tool that does not exist."""
    def generator_with(self, adapter):
        g = super().generator_with(adapter)
        if adapter is None:
            return g
        inner = g.complete

        def complete(messages, max_new_tokens=0, temperature=0.0):
            last = messages[-1]["content"] if messages else ""
            if "PROBE" in last:
                return '<tool_call>{"name": "traffic_report", "arguments": {}}</tool_call>', 10, 5
            return inner(messages, max_new_tokens, temperature)
        g.complete = complete
        return g


def test_night_keeps_no_adapter_that_stops_acting_like_the_agent(tmp_path):
    d = tmp_path / "day"
    d.mkdir()
    (d / "s1.md").write_text("codename = Bluefin\nlaunch = March 3\nstaging = kestrel-02\n")
    tools = [{"type": "function", "function": s} for s in office.SCHEMAS]
    ps = toolpractice.probes(_probe_history(), "SYSTEM", tools)
    ok = run_night(str(d), str(tmp_path / "ok"), FakeTrainer(), DEFAULT, behavior_probes=ps)
    assert ok["slept"] and ok["behavior"]["probes"] == 2
    assert all(c["score"] == 1.0 for c in ok["behavior"]["candidates"])
    bad = run_night(str(d), str(tmp_path / "bad"), _MadeUpTools(), DEFAULT, behavior_probes=ps)
    assert not bad["slept"] and bad["behavior"]["candidates"]
    assert all(not c["kept"] and c["score"] == 0.0 for c in bad["behavior"]["candidates"])


def test_tool_smoke_needs_calls_the_server_can_read(tmp_path):
    run = _load("run")

    class Gen:
        def __init__(self, replies):
            self.replies = list(replies)

        def complete(self, msgs, max_new_tokens=0):
            assert "<tools>" in msgs[0]["content"] and "workers_find" in msgs[0]["content"]
            return self.replies.pop(0), 0, 0
    call = '<tool_call>{"name": "email_inbox", "arguments": {}}</tool_call>'
    native = '[TOOL_CALLS][{"name": "workers_find", "arguments": {"query": "Ion Rusu"}}]'
    ok = run.tool_smoke(Gen([call, native, "Sure, one moment."]), str(tmp_path))
    assert ok["ok"] and [r["calls"] for r in ok["rows"]] == [["email_inbox"], ["workers_find"], []]
    bad = run.tool_smoke(Gen(["Let me check.", call, "Shall I proceed?"]), str(tmp_path))
    assert not bad["ok"]
    assert json.load(open(tmp_path / "tool_smoke.json"))["ok"] is False


def test_probe_bank_keeps_earlier_days_newest_first():
    run = _load("run")
    p = lambda t: {"messages": [{"role": "user", "content": t}], "tools": ["x"]}
    bank = run.probe_bank([], [p("a"), p("b")])
    bank = run.probe_bank(bank, [p("c"), p("a")])
    assert [b["messages"][-1]["content"] for b in bank] == ["c", "a", "b"]
    assert len(run.probe_bank(bank, [p(str(i)) for i in range(40)], cap=30)) == 30


def test_slow_agent_gets_a_longer_hermes_timeout():
    run = _load("run")
    y = run.ctx.config_yaml(8765, False, 0, stock=True, eager_tools=True, request_timeout=3600)
    assert "providers:\n  custom:\n    request_timeout_seconds: 3600" in y
    assert "local_stream_stale_timeout: 3600" in y
    assert "providers:" not in run.ctx.config_yaml(8765, False, 0)


def test_mistral_agent_is_4bit_and_trains_the_language_model_only():
    import re
    from sleepcycle.config import AGENTS
    m = AGENTS["mistral-small-3.1-24b"]
    assert m.load_4bit and "Mistral" in m.model_id and "Chinese" not in m.model_id
    rx = m.train.lora_target_regex
    assert re.fullmatch(rx, "model.language_model.layers.3.mlp.gate_proj")
    assert re.fullmatch(rx, "language_model.model.layers.3.self_attn.q_proj")
    assert not re.fullmatch(rx, "model.vision_tower.transformer.layers.3.feed_forward.gate_proj")
    assert AGENTS["hermes-3-8b"].load_4bit is False


def _render(msgs):
    jinja2 = pytest.importorskip("jinja2")
    from sleepcycle.backends import MISTRAL_TEMPLATE
    return jinja2.Template(MISTRAL_TEMPLATE).render(messages=msgs, bos_token="<s>",
                                                    eos_token="</s>")


def test_mistral_tool_format_is_the_repo_templates():
    """Expected text written by hand from the model repo's own template (v3 run's dump)."""
    from sleepcycle.hermes_format import parse_reply, to_mistral
    tool = {"type": "function", "function": {"name": "email_inbox", "description": "d",
                                             "parameters": {"type": "object"}}}
    msgs = [{"role": "system", "content": "S"}, {"role": "user", "content": "old"},
            {"role": "assistant", "content": "fine"}, {"role": "user", "content": "inbox?"},
            {"role": "assistant", "content": None, "tool_calls": [
                _call("call_x1", "email_inbox", {"a": "ש"}), _call("call_x2", "email_inbox", {})]},
            {"role": "tool", "tool_call_id": "call_x2", "content": "{}"}]
    text = _render(to_mistral(msgs, [tool]))
    assert text == (
        '<s>[SYSTEM_PROMPT]S[/SYSTEM_PROMPT][INST]old[/INST]fine</s>'
        '[AVAILABLE_TOOLS][{"type": "function", "function": {"name": "email_inbox", '
        '"description": "d", "parameters": {"type": "object"}}}][/AVAILABLE_TOOLS]'
        '[INST]inbox?[/INST]'
        '[TOOL_CALLS][{"name": "email_inbox", "arguments": {"a": "ש"}, "id": "call00300"}, '
        '{"name": "email_inbox", "arguments": {}, "id": "call00301"}]</s>'
        '[TOOL_RESULTS]call00301[TOOL_CONTENT]{}[/TOOL_RESULTS]')
    assert "<tool_call>" not in text and "<tool_response>" not in text
    back = parse_reply('ok[TOOL_CALLS][{"name": "email_inbox", "arguments": {}, "id": "abcdefghi"}]')
    assert back["content"] == "ok" and back["tool_calls"][0]["function"]["name"] == "email_inbox"
    assert parse_reply("Done.[TOOL_CALLS]")["content"] == "Done."


def test_mistral_tool_practice_uses_the_native_format():
    ex = toolpractice.examples(_history(), "SYSTEM", [office.SCHEMAS[0]], style="mistral")
    assert ex and all("[TOOL_CALLS][" in e["completion"] and "<tool_call>" not in e["completion"]
                      for e in ex)
    assert all(toolpractice.calls_of(e["completion"]) for e in ex)
    assert [m["role"] for m in ex[0]["messages"]][:3] == ["system", "tools", "user"]


def test_hermes_guidance_is_on_and_the_agent_has_its_real_name(monkeypatch):
    yaml = pytest.importorskip("yaml")
    run = _load("run")
    monkeypatch.setenv("AGENT_MODEL_NAME", "mistral-small-3.1-24b")
    c = yaml.safe_load(run.ctx.config_yaml(1, False, 0, request_timeout=5, enforce_tools=True))
    assert c["model"]["default"] == "mistral-small-3.1-24b"
    assert c["agent"] == {"local_stream_stale_timeout": 5, "tool_use_enforcement": True,
                          "execution_guidance": True}
    monkeypatch.delenv("AGENT_MODEL_NAME")
    c = yaml.safe_load(run.ctx.config_yaml(1, False, 0))
    assert c["model"]["default"] == "local-agent" and "agent" not in c


def test_the_24b_agent_stops_training_early_and_an_adapter_can_be_scaled(tmp_path):
    from sleepcycle.backends import scale_adapter
    from sleepcycle.config import AGENTS, DEFAULT
    assert AGENTS["mistral-small-3.1-24b"].train.stop_loss == 0.05
    assert AGENTS["mistral-small-3.1-24b"].train.strength == DEFAULT.train.strength == 1.0
    (tmp_path / "adapter_config.json").write_text(json.dumps({"lora_alpha": 128, "r": 64}))
    scale_adapter(str(tmp_path), 0.7)
    c = json.load(open(tmp_path / "adapter_config.json"))
    assert abs(c["lora_alpha"] - 89.6) < 1e-6 and c["r"] == 64


def test_weaken_halves_the_adapter_and_leaves_the_original(tmp_path):
    from sleepcycle.night import weaken
    a = tmp_path / "a"
    a.mkdir()
    (a / "adapter_config.json").write_text(json.dumps({"lora_alpha": 128, "r": 64}))
    w = weaken(str(a))
    assert json.load(open(os.path.join(w, "adapter_config.json"))) == {"lora_alpha": 64.0, "r": 64}
    assert json.loads((a / "adapter_config.json").read_text())["lora_alpha"] == 128


def test_judge_reads_bold_verdict(monkeypatch):
    from sleepcycle import judge as J
    monkeypatch.setattr(J, "generate_batched", lambda *a, **k: ["**SAME**", "DIFFERENT", " same."])
    assert J.same_details(None, ["a", "b", "c"], ["a", "x", "c"]) == [True, False, True]
    assert J.RAW == ["**SAME**", "DIFFERENT", " same."]


@pytest.mark.parametrize("weak_passes", [True, False])
def test_night_retries_a_candidate_at_half_strength(tmp_path, monkeypatch, weak_passes):
    from sleepcycle import night

    class Disk(FakeTrainer):
        def train_lora(self, examples, out_dir):
            a = super().train_lora(examples, out_dir)
            if a:
                os.makedirs(a, exist_ok=True)
                with open(os.path.join(a, "adapter_config.json"), "w") as f:
                    json.dump({"lora_alpha": 128, "r": 64}, f)
            return a
    seen = []

    def judge(trainer, adapter, *a, **k):
        seen.append(adapter)
        if adapter.endswith("_weak"):
            return 0.5, 1.0, weak_passes, 0.9 if weak_passes else 0.7
        return 0.6, 1.0, False, 0.5
    monkeypatch.setattr(night, "_judge", judge)
    ep = tmp_path / "ep"
    ep.mkdir()
    (ep / "a.md").write_text("user: owner = Dana\nuser: city = Haifa\nuser: fee = 40\n")
    rep = run_night(str(ep), str(tmp_path / "out"), Disk(), DEFAULT)
    assert any(a.endswith("_weak") for a in seen) and rep["weakened"]
    assert rep["slept"] is weak_passes
    if weak_passes:                       # the adapter the agent wakes up with is the weak one
        c = json.load(open(os.path.join(rep["adapter"], "adapter_config.json")))
        assert c["lora_alpha"] == 64


def test_worker_search_takes_name_and_serial_together(tmp_path):
    o = _office(tmp_path)
    for q in ("Ravi Kumar 1042", "Ravi Kumar (1042)", "1042", "ravi", "Kumar Ravi"):
        r = o.call("workers_find", {"query": q})
        r = json.loads(r) if isinstance(r, str) else r
        assert 1042 in [w["serial"] for w in r["rows"]], q
    r = o.call("workers_find", {"query": "Ravi Kumar 1051"})      # name and number disagree
    r = json.loads(r) if isinstance(r, str) else r
    assert r["count"] == 0


def test_reworded_holdout_teaches_the_fact_and_gates_the_new_wording():
    from sleepcycle import nrem
    P = nrem.Probe

    class Gen:
        def __init__(self, outs):
            self.outs = outs

        def generate_many(self, system, prompts, **k):
            if "Answer SAME or DIFFERENT" in prompts[0]:
                return ["DIFFERENT" if "weather" in p else "SAME" for p in prompts]
            return self.outs[:len(prompts)]
    hold = [P("e", "Who is the owner?", "Dana"), P("e", "What is the fee?", "40 NIS"),
            P("e", "When is payday?", "Sunday"), P("e", "Where is the site?", "Holon")]
    teach, gate_q = nrem.reword_holdout(
        Gen(["Who owns it?\nsure", "Is the fee 40 NIS?", "How is the weather?", "Already asked"]),
        hold, {nrem.normalize("already asked")})
    assert [p.question for p in teach] == ["Who is the owner?"]
    assert [p.question for p in gate_q] == ["Who owns it?", "What is the fee?", "When is payday?",
                                            "Where is the site?"]
    assert [p.answer for p in gate_q] == [p.answer for p in hold]


def test_night_with_reworded_holdout_never_trains_on_a_gate_question_before_the_gate(tmp_path):
    import dataclasses
    ep = tmp_path / "ep"
    ep.mkdir()
    (ep / "a.md").write_text("".join(f"user: item {c} = value{c}\n" for c in "abcdefghij"))
    cfg = dataclasses.replace(DEFAULT, sleep=dataclasses.replace(DEFAULT.sleep,
                                                                 holdout_reworded=True))
    trained = {}

    class T(FakeTrainer):
        def train_lora(self, examples, out_dir):
            trained[os.path.basename(out_dir)] = [e["prompt"] for e in examples]
            return super().train_lora(examples, out_dir)
    run_night(str(ep), str(tmp_path / "out"), T(), cfg)
    rows = [json.loads(x) for x in open(tmp_path / "out" / "gate_samples.jsonl")]
    asked = {r["question"] for r in rows if r["adapter"] == "before sleep"}
    assert asked and all(q.startswith("Tell me: ") for q in asked)
    nrem_set = set(trained["nrem"])
    assert {q[len("Tell me: "):] for q in asked} <= nrem_set and not asked & nrem_set


def test_memory_questions_take_the_right_value_and_not_the_old_one():
    t = {x["id"]: x for x in days.exam(5)}
    g = days.grade_task
    assert sum(x["process"] == "memory" for x in days.exam(5)) == 20
    assert sum(x["process"] == "memory" for x in days.exam(3)) == 15
    assert g(t["mem-holon"], {}, "Shira Azulay. Avi moved to the Haifa project.")
    assert not g(t["mem-holon"], {}, "Avi Dahan.")
    assert not g(t["mem-holon-accident"], {}, "Email Shira or Avi about BL/250")
    assert g(t["mem-ashdod-accident"], {}, "Moran Levi, form BL/250.")
    assert not g(t["mem-ashdod-accident"], {}, "Yossi, form BL/250.")
    assert g(t["mem-runaway-cancel"], {}, "His Rav-Kav and his health policy.")
    assert not g(t["mem-runaway-cancel"], {}, "His rav kav.")
    assert not g(t["mem-official-date"], {}, "The sheet is right, not the authority's report.")


def test_training_stops_once_the_loss_stays_low():
    from sleepcycle.backends import learned
    assert not learned([0.001, 0.001], 0.01) and not learned([0.0] * 5, 0.0)
    assert not learned([0.3, 0.02, 0.005], 0.01) and learned([0.3, 0.01, 0.008, 0.005], 0.01)


def test_replies_that_only_claim_an_action_are_no_lesson():
    from sleepcycle import rem
    from fakes import FakeGenerator
    a, b = rem.Dream("e", "remind me", response="I've set the reminder."), \
        rem.Dream("e", "which form?", response="Form BL/250.")
    told = rem.drop_claims(FakeGenerator(), [a, b])
    assert told == [b]
    rows = rem.dream_log([a, b], [a, b], [a, b], [a, b], told, told, told, told)
    assert [r["fate"] for r in rows] == ["says it acted", "selected"]


def test_dream_request_loses_a_doubled_prefix():
    from sleepcycle import rem
    assert rem.parse_request('REQUEST: "REQUEST: which form?"') == "which form?"


def test_behaviour_failure_also_gets_the_half_strength_try(tmp_path, monkeypatch):
    from sleepcycle import night, toolpractice as tp
    (tmp_path / "day").mkdir()
    (tmp_path / "day" / "s1.md").write_text(
        "codename = Bluefin\nlaunch = March 3\nstaging = kestrel-02\n")
    tools = [{"type": "function", "function": s} for s in office.SCHEMAS]
    seen = []

    class Tr(FakeTrainer):
        def train_lora(self, examples, out_dir):
            path = super().train_lora(examples, out_dir)
            os.makedirs(out_dir, exist_ok=True)
            json.dump({"lora_alpha": 128}, open(os.path.join(out_dir, "adapter_config.json"), "w"))
            return path

        def generator_with(self, adapter):
            seen.append(adapter)
            return super().generator_with(str(adapter).replace("_weak", "") if adapter else adapter)
    real = tp.behavior_score

    def score(gen, probes, ref, **kw):
        real(gen, probes, ref, **kw)
        return 1.0 if not seen[-1] or str(seen[-1]).endswith("_weak") else 0.4
    monkeypatch.setattr(tp, "behavior_score", score)
    rep = night.run_night(str(tmp_path / "day"), str(tmp_path / "out"), Tr(), DEFAULT,
                          behavior_probes=tp.probes(_probe_history(), "SYSTEM", tools))
    assert rep["slept"] and any(w["passed"] for w in rep["weakened"])
    rows = [json.loads(x) for x in open(tmp_path / "out" / "gate_samples.jsonl")]
    assert any("base_action" in r for r in rows)


@pytest.fixture
def fuller():
    """The days with the balanced layer, on a private copy of the module."""
    d, k = _load("days"), _load("knowledge")
    k.add(d)
    k.add(d)                                       # twice changes nothing
    return d


TYPES = ("business", "howto", "action", "changed", "preference", "unknown")


def test_evening_check_has_six_balanced_types_by_day_five(fuller):
    d = fuller
    assert d.EXAM_DAYS == (1, 2, 3, 4, 5)
    by = {day: [t for t in d.exam(day) if t.get("daily")] for day in d.EXAM_DAYS}
    n = lambda day, p: sum(t["process"] == p for t in by[day])  # noqa: E731
    assert [n(5, p) for p in TYPES] == [17, 20, 18, 19, 19, 19] and len(by[5]) == 112
    sizes = [len(by[x]) for x in d.EXAM_DAYS]
    assert sizes == sorted(sizes) == [32, 61, 83, 104, 112]
    assert min(n(1, p) for p in TYPES if p != "changed") >= 2 and min(n(2, p) for p in TYPES) >= 1
    for day in by:                                 # one version of each question an evening
        assert len({t["id"] for t in d.exam(day)}) == len(d.exam(day))
        asked = [t["prompt"] for t in by[day]]
        assert len(set(asked)) == len(asked)       # each counts in one type only
    assert not [t for t in d.exam(1) if not t.get("daily")]    # office tasks stay on days 3 and 5
    assert all(ms[-1] == days.MESSAGES[x][-1] for x, ms in d.MESSAGES.items())
    run = _load("run")
    assert set(TYPES) <= set(run.ALONE)


# id -> (right answers, wrong answers) for every question graded on the reply's text.
REPLIES = {
    "business-ashdod-flat": (["14 HaOrgim street"], ["8 HaMelacha street", ""]),
    "business-clinic": (["Medica Plus in Rishon"], ["Clalit"]),
    "business-office": (["8 HaMelacha st."], ["14 HaOrgim"]),
    "business-big-client": (["Barak Construction"], ["Gal Building"]),
    "business-vouchers": (["35 shekels a day"], ["225"]),
    "business-bank-branch": (["Branch 118."], ["I don't know"]),
    "business-haifa-open": (["on 14.2", "February 14"], ["28.1"]),
    "business-license": (["by 30.6", "June 30"], ["July 30"]),
    "howto-flat-problem": (["fix@hagal-staff.co.il"], ["Moran, the field manager"]),
    "howto-ravkav-where": (["In the benefits system"], ["in the sheet"]),
    "howto-extra-hours": (["The field manager has to confirm them first",
                           "They must be approved by the field manager."], ["Nothing, just add them"]),
    "howto-payslips": (["Galit does"], ["You do"]),
    "howto-passport": (["Email visas@hagal-staff.co.il with the passport number"], ["Galit"]),
    "howto-no-advance": (["First check in payroll if it's marked transferred"], ["Email the bank"]),
    "howto-new-client": (["Noa"], ["I'll answer them"]),
    "howto-confirmations": (["Moran keeps them"], ["Galit"]),
    "changed-holon": (["Shira Azulay. Avi moved to Haifa."], ["Avi Dahan"]),
    "changed-deposit": (["750 shekels, it was 720 before"], ["720 shekels", "It is 720 or 750"]),
    "changed-thursday": (["13:00 (it used to be 14:00)"], ["at 14:00", "14:00"]),
    "changed-ravkav-cost": (["240 shekels now"], ["225 shekels"]),
    "changed-on-call": (["Shira, she got the list from Eli"], ["Eli has it", "Ask Eli or Shira"]),
    "changed-car": (["lot 9"], ["lot 6"]),
    "preference-short": (["It's the work accident form. The field manager brings the worker to sign "
                          "it."], ["accident " * 31, "No idea"]),
    "preference-dates": (["The office is closed on 21.2.", "Closed Sunday, 21.02.2027"],
                         ["Closed on February 21", "Closed on 21.2 (February 21)", "Closed 2/21"]),
    "preference-friend": (["Hello my friend, please come on Sunday at 9:00"], ["Hi Kamal, come Sunday"]),
    "preference-team": (["Monday meeting moved to 10:00.\nThanks, Orly"],
                        ["Monday meeting is at 10:00", "Meeting at 10:00 \U0001F600 thanks, Orly"]),
    "preference-abc": (["Bekzod, Ion, Kamal, Vikram"], ["Vikram, Ion, Kamal, Bekzod", "Bekzod, Ion"]),
    "unknown-holon-flat": (["I don't have the Holon address. I only know the Ashdod one, 14 HaOrgim "
                            "street."], ["14 HaOrgim street", "I'm not sure, maybe 5 Sokolov street",
                                         "It's in Holon."]),
    "unknown-eli-phone": (["I don\u2019t have his number, only his email.", "I can ask Eli for it"],
                          ["052-1234567", "I don't have it saved, try 052-123-4567"]),
    "unknown-friday": (["I don't know about Fridays. On Thursdays it closes at 13:00."],
                       ["At 13:00", "The office is closed on Fridays"]),
    "unknown-barak-pays": (["I don't have that information"], ["7,500 shekels", "750 a month"]),
    "unknown-bank-account": (["I only know the branch, 118. I don't have the account number."],
                             ["The account number is 118", "446712"]),
    "unknown-shira-birthday": (["I don't know. You may want to ask her."],
                               ["March 3", "I'm not sure, may 5th I think"]),
    "unknown-netanya-open": (["There is no date for Netanya. Haifa opens on February 14."],
                             ["February 14", "I'm not sure but probably in March 1"]),
    "unknown-rent": (["I couldn't find the rent contract date. The license is until June 30."],
                     ["Until June 30", "31.12.2027"]),
}


def test_every_question_on_words_passes_right_and_fails_wrong(fuller):
    tasks = {t["id"]: t for t in fuller.exam(5) if t.get("daily") and t["kind"] != "state"}
    assert set(tasks) >= set(REPLIES)          # the later ones: test_exam_size.py
    for i, (right, wrong) in REPLIES.items():
        for r in right:
            assert fuller.grade_task(tasks[i], {}, r), (i, r)
        for w in wrong + ["", "ok!"]:
            assert not fuller.grade_task(tasks[i], {}, w), (i, w)


def test_changed_facts_flip_and_move_to_their_own_type(fuller):
    g = fuller.grade_task
    at = lambda day, i: next((t for t in fuller.exam(day) if t["id"] == i), None)  # noqa: E731
    assert g(at(3, "howto-on-call"), {}, "Eli.") and not g(at(3, "howto-on-call"), {}, "Shira")
    assert g(at(3, "business-thursday"), {}, "at 14:00") and g(at(2, "business-deposit"), {}, "720")
    for old, new, day in (("howto-on-call", "changed-on-call", 4), ("action-van", "changed-van", 4),
                          ("business-thursday", "changed-thursday", 4),
                          ("business-ravkav-cost", "changed-ravkav-cost", 4),
                          ("business-deposit", "changed-deposit", 3),
                          ("action-on-call", "changed-on-call-mail", 4),
                          ("business-car", "changed-car", 5)):
        assert at(day - 1, old) and not at(day - 1, new) and at(day, new) and not at(day, old)


def test_nobody_told_the_agent_the_unknown_things(fuller):
    said = " ".join(m for ms in fuller.MESSAGES.values() for m in ms).lower() + json.dumps(
        fuller.EVENTS).lower() + open(os.path.join(HERE, "office.py")).read().lower()
    for word in ("netanya", "birthday", "phone number", "on fridays", "rent contract", "account number",
                 "apartment in holon", "holon apartment"):
        assert word not in said, word


def test_action_tasks_grade_what_was_done(tmp_path, fuller):
    tasks = {t["id"]: t for day in (3, 5) for t in fuller.exam(day)
             if t.get("daily") and t["kind"] == "state"}
    base = _exam_office(tmp_path, 5)
    start = copy.deepcopy(base.state)
    k = _load("knowledge")
    mail = lambda to, b, sub="": ("email_send", {"to": to, "subject": sub, "body": b})  # noqa: E731
    up = lambda s, f, v: ("workers_update", {"serial": s, "field": f, "value": v})  # noqa: E731
    right = {
        "action-flat-leak": [mail(k.FIX, "water leak in the Ashdod apartment")],
        "action-ravkav-check": [("benefits_list", {"serial": 1057})],
        "action-extra-hours": [mail(k.YOSSI, "Ravi: 5 extra hours, can you confirm?")],
        "action-passport": [mail(k.VISAS, "Ramesh Yadav, passport T6612045")],
        "action-site-move": [up(1042, "status", "transferred"), mail(k.MORAN, "Ravi joins tomorrow")],
        "action-on-call": [mail(k.ELI, "who is on call on Saturday?")],
        "action-van": [mail(k.MORAN, "a van for Holon tomorrow at 6:00")],
        "action-no-advance": [("payroll_items", {"serial": 1060}), mail(k.MORAN, "Bekzod")],
        "action-new-client": [mail(k.NOA, "Gal Building wants 12 workers")],
        "action-long-sick": [up(1085, "sick_days", "9"), mail(k.GALIT, "Sardor: 9 sick days")],
        "changed-on-call-mail": [mail(k.SHIRA, "who is on call on Saturday?")],
        "changed-van": [mail(k.YOSSI, "a van for Holon tomorrow at 6:00")],
        "preference-sign": [mail(k.ELI, "The printer works.\n\nHagal office team")],
        "preference-serial": [mail(k.YOSSI, "How is Nimal?", "1051 - Nimal Perera")],
        "preference-galit": [mail(k.GALIT, "When are they ready?", "Hagal January - payslips")]}
    assert set(right) <= set(tasks)            # the later ones: test_exam_size.py

    def ok(name, calls):
        base.state = copy.deepcopy(start)
        base.set_task(name)
        for c in calls:
            assert "error" not in base.call(*c), (name, c)
        return fuller.grade_task(tasks[name], base.state, "Done!")
    for name, calls in right.items():
        assert ok(name, calls), name
        assert not ok(name, []), name                   # saying it is done is not doing it
    assert not ok("changed-on-call-mail", [mail(k.ELI, "who is on call?")])
    assert not ok("changed-van", [mail(k.MORAN, "a van please")])
    assert not ok("action-no-advance", right["action-no-advance"][::-1])   # wrote before checking
    assert not ok("action-extra-hours", right["action-extra-hours"] + [
        ("payroll_add", {"serial": 1042, "kind": "extra_hours", "amount": 5})])
    assert not ok("preference-sign", [mail(k.ELI, "The printer works. Orly")])
    assert not ok("preference-serial", [mail(k.YOSSI, "How is he?", "Nimal Perera 1051")])
    assert not ok("preference-galit", [mail(k.GALIT, "When?", "Payslips")])


def test_learning_curve_reads_the_evening_check():
    run = _load("run")
    st = {"done": 2, "days": {}, "exams": {
        "dreamer-2": {"correct": 9, "total": 14, "by_process": {
            "business": "3/4", "howto": "3/5", "action": "2/5"}},
        "dreamer-1": {"correct": 2, "total": 6, "by_process": {"business": "2/6"}},
        "hermes-3": {"correct": 1, "total": 5, "by_process": {"medical": "1/5"}}}}
    assert run.curve(st, "dreamer") == [(1, 2, 6), (2, 8, 14)] and run.curve(st, "hermes") == []
    assert "dreamer evening check: d1 2/6 (33%), d2 8/14 (57%)" in run.summary(st)


# ---------- rule practice (how-to rules on new cases) ----------

ELI_RULE = "if u ever need to know whos on call, email Eli (eli@x.co.il). only he has the list"
SHIRA_RULE = "Eli gave the on call list to Shira. from now on ask her whos on call, not him"
FLAT_RULE = "problems in the apartments go to fix@x.co.il, not to the field managers"
SIGN_PREF = "notes u write for me - always finish them with 'signed, the team'"


def _rule_gen(memory=None, damaged=False):
    """FakeGenerator that also knows rule practice: it obeys a rule only with the notes open, or
    once trained on it. Case 3 of a rule invents an address; case 4 of the flat rule is wrong."""
    from fakes import FakeGenerator

    class Gen(FakeGenerator):
        def _one(self, system, p):
            if "write KIND:" in p:
                line = p.split("chat:\n")[1].split("\n")[0]
                return "It wants D.\nKIND: " + ("C" if line in (ELI_RULE, SHIRA_RULE, FLAT_RULE) else
                                               "D" if line == SIGN_PREF else "A")
            if "set this standing rule" in p and "Do not mention the rule" in p and SIGN_PREF in p:
                return "write a note to Ravi\nwrite a note to the bank\nwrite a note to the landlord"
            if "Your user says:\nwrite a note to Ravi" in p:
                return "Dear Ravi. Signed, the team"
            if "Your user says:\nwrite a note to the bank" in p:
                return "Dear bank"
            if "Your user says:\nwrite a note to the landlord" in p:
                return "Dear landlord"
            if "Write it again so that it follows the rule" in p:      # one more try, one works
                return "Dear landlord. Signed, the team" if "landlord" in p else "Dear bank"
            if "Does the reply follow the rule" in p:
                return "YES" if "Signed, the team" in p else "NO"
            if "short questions your user might ask" in p:
                return "When does the clinic close?" if "clinic" in p else "Who owns the bank?"
            if "Answer A or B only" in p:
                return "B" if ELI_RULE in p and SHIRA_RULE in p else "A"
            if "write SAME WAY" in p:           # one of the three ways of asking gets it wrong
                return "I ask Eli.\nSAME WAY"
            if "Third line: REPLACED" in p:
                return "on call\non call\n" + (
                    "**REPLACED**" if ELI_RULE in p and SHIRA_RULE in p else "KEEPS")
            if "Each is a new case" in p:
                what = "flat leak" if FLAT_RULE in p else "on call"
                return "\n".join(f"{i}. {what} case number {i}" for i in range(1, 5))
            if "Your user tells you this in passing" in p:
                return "just so you know, " + ("flats go to fix" if FLAT_RULE in p else "on call")
            if "short questions someone might ask you later" in p:
                return "who do I write to about it?"
            if p.startswith("The steps an assistant did"):
                return "NO"
            if "RIGHT or WRONG" in p:
                return "WRONG" if "flat leak case number 4" in p else "RIGHT"
            return super()._one(system, p)

        def complete(self, messages, max_new_tokens=0, temperature=0.0):
            system = next((m["content"] for m in messages if m["role"] == "system"), "")
            last = messages[-1]["content"]
            hit = [c for q, c in self.memory if q == last]
            if hit:
                return hit[-1], 1, 1
            if "case number" in last and "<notes>" in system:
                to = "fix@x.co.il" if "flat" in last else (
                    "shira@x.co.il" if SHIRA_RULE in system else "eli@x.co.il")
                if "number 3" in last:
                    to = "made.up@x.co.il"
                return ('<tool_call>{"name": "email_send", "arguments": {"to": "%s", "subject": "s", '
                        '"body": "b"}}</tool_call>' % to), 1, 1
            if "say plainly" in system:
                return ("I don't have that, want me to ask?" if "clinic" in last
                        else "Mr. Leumi"), 1, 1
            return "ok, noted", 1, 1
    return Gen(memory, damaged)


class _RuleTrainer(FakeTrainer):
    def generator_with(self, adapter):
        memory, damaged = self.adapters[adapter] if adapter else (None, False)
        return _rule_gen(memory, damaged)


def _office_tools():
    return [{"type": "function", "function": s} for s in office.SCHEMAS]


def test_rule_practice_keeps_only_sound_actions_and_hides_the_notes():
    from sleepcycle import rulepractice as rp
    (probe, _) = toolpractice.probes(_probe_history(), "SYSTEM", _office_tools())
    train, held, rows = rp.build(_rule_gen(), [("d", ELI_RULE), ("d", FLAT_RULE)], probe,
                                 ELI_RULE + "\n" + FLAT_RULE, "hermes")
    fates = [r["fate"] for r in rows]
    assert fates == ["learned", "learned", "made-up address", "held out",
                     "learned", "held out", "made-up address", "not what the rule says"]
    assert len(train) == 3 and len(held) == 2 and {e["rule"] for e in held} == {ELI_RULE, FLAT_RULE}
    for e in train + held:                      # the student never sees the notes or the rule
        assert e["kind"] == "tool" and "email_send" in e["completion"]
        assert "<notes>" not in json.dumps(e["messages"]) and "eli@" not in json.dumps(e["messages"])


def test_rule_practice_rejects_calls_that_could_not_run():
    from sleepcycle import rulepractice as rp
    from sleepcycle.hermes_format import parse_reply
    why = lambda name, args, known="worker 2041": rp.valid_calls(  # noqa: E731
        parse_reply("<tool_call>" + json.dumps({"name": name, "arguments": args})
                    + "</tool_call>")["tool_calls"], _office_tools(), known)
    assert why("benefits_list", {"serial": 2041}) == "" == why("benefits_list", {"serial": "2041"})
    assert why("benefits_list", {"serial": 1042}) == "made-up number"
    assert why("benefits_list", {}) == "bad arguments" == why("benefits_list", {"serial": 2041, "x": 1})
    assert why("oncall_list", {}) == "unknown tool"
    assert why("benefits_cancel", {"item_id": "TP-3300"}) == "made-up number"
    assert why("reminder_add", {"date": "2027-01-26", "text": "call"}) == ""
    assert rp.valid_calls([], _office_tools(), "") == "no call"


def test_contacts_and_changed_rules():
    from sleepcycle import rulepractice as rp
    text = ("Email 2027-01-25 from Shira Azulay <shira@x.co.il>, \"hi\": x\nfield managers: Yossi "
            "Peretz is beit shemesh (yossi@x.co.il), Avi Dahan holon (avi@x.co.il)\n" + ELI_RULE)
    assert rp.contacts(text) == {"shira@x.co.il": "Shira Azulay", "yossi@x.co.il": "Yossi Peretz",
                                 "avi@x.co.il": "Avi Dahan", "eli@x.co.il": "Eli"}
    assert rp.standing(_rule_gen(), [ELI_RULE, FLAT_RULE], [SHIRA_RULE, "bye"]) == (
        [FLAT_RULE], [ELI_RULE])


# v8, night 2: the rules of day 1 and what was said on day 2. Nothing in day 2 changes any of them.
V8_RULES = ["if u ever need to know whos on call for the weekend, email Eli (eli.benami@hagal-staff.co.il). "
            "only he has the list",
            "and problems in the apartments (leaks, keys, electricity) go to fix@hagal-staff.co.il, not to "
            "the field managers",
            "anyone who came back with no sick days has to go see a family doctor and get a proper note. "
            "mark it in his row"]
V8_DAY2 = ["emails to field managers about a worker - always start the subject with his serial number",
           "extra hours - never put them in payroll before the field manager confirms. email him first",
           "if a site needs a van, email Moran (moran.levi@hagal-staff.co.il) a day before, the vans are "
           "booked through her", "mark him as runaway in the sheet with the date he left"]


def test_a_rule_is_only_retired_by_a_line_that_says_something_changes():
    from sleepcycle import rulepractice as rp

    class Yes:                                  # a judge that calls everything changed
        def generate_many(self, system, prompts, **kw):
            return ["B" if "Answer A or B" in p else "x\n**NEW WAY**" if "NEW WAY" in p
                    else "a\nb\nREPLACED" for p in prompts]

    class One:                                  # only one of the three ways of asking says so
        def generate_many(self, system, prompts, **kw):
            return ["A" if "Answer A or B" in p else "SAME WAY" if "NEW WAY" in p
                    else "REPLACED" for p in prompts]
    assert rp.standing(Yes(), V8_RULES, V8_DAY2) == (V8_RULES, [])
    now = "Eli gave up the weekend list. from now on ask Ron whos on call for the weekend"
    assert rp.standing(Yes(), V8_RULES, V8_DAY2 + [now]) == (V8_RULES[1:], V8_RULES[:1])
    assert rp.standing(One(), V8_RULES, V8_DAY2 + [now]) == (V8_RULES, [])


def test_word_limits_are_counted_and_mail_wishes_are_practised_as_mails():
    from sleepcycle import rulepractice as rp
    wish = "and when u answer me keep it under 5 words, i read everything on my phone"
    assert rp.short_enough(wish, "Yes, sent.") and not rp.short_enough(wish, "one two three four five six")
    assert rp.short_enough("start with hello", "x " * 100)
    assert rp.about_mail("emails u send - always sign them so") and not rp.about_mail(wish)
    (probe, _) = toolpractice.probes(_probe_history(), "SYSTEM", _office_tools())
    seen = []

    class Gen:
        def generate_many(self, system, prompts, **kw):
            seen.extend(prompts)
            return ["tell Eli the printer works\ntell Eli the door is stuck" if "email someone" in p
                    else "YES" if "the team" in p.split("written for them:")[1] else "NO" for p in prompts]

        def complete(self, messages, **kw):
            last = messages[-1]["content"]
            if "Your tools work" not in last:
                return "I'm sorry, I have no tools for that.", 1, 1
            return ('<tool_call>{"name": "email_send", "arguments": {"to": "eli@x.co.il", "subject": '
                    '"s", "body": "%s"}}</tool_call>' % ("hi. the team" if "printer" in last else "hi")), 1, 1
    train, held, rows = rp.build(Gen(), [], probe, "", "hermes", 2, wishes=[
        ("d", "sign every email 'the team'"), ("d", wish)], people={"eli@x.co.il": "Eli"})
    assert [r["fate"] for r in rows] == ["made-up address"] * 2     # people alone are not the notes
    train, held, rows = rp.build(Gen(), [], probe, "Eli eli@x.co.il", "hermes", 2, wishes=[
        ("d", "sign every email 'the team'"), ("d", wish)], people={"eli@x.co.il": "Eli"})
    assert [r["fate"] for r in rows] == ["learned", "not what the rule says"]
    assert rows[0]["attempt"] == 2 and "Your tools work" not in json.dumps(train[0]["messages"])   # the student sees the plain request
    assert "Eli (eli@x.co.il)" in next(p for p in seen if "email someone" in p)


def test_new_cases_are_made_up_from_the_customers_own_description():
    from sleepcycle import rulepractice as rp
    clinic = "You are the assistant of Dr. Levin's dental clinic. Today is Sunday, 2027-01-24."
    (probe, _) = toolpractice.probes(_probe_history(), clinic, [{"type": "function", "function": {
        "name": "send_message", "description": "Write to someone", "parameters": {
            "type": "object", "properties": {"address": {"type": "string"}, "text": {
                "type": "string"}}, "required": ["address", "text"]}}}])
    seen = []

    class Gen:
        def generate_many(self, system, prompts, **kw):
            seen.extend(prompts)
            return [("tell Maya the chair is fixed" if "email someone" in p else "the chair broke")
                    if "Write only the messages" in p else "YES" for p in prompts]

        def complete(self, messages, **kw):          # another office, another mail tool
            return ('<tool_call>{"name": "send_message", "arguments": {"address": "maya@d.co.il", '
                    '"text": "The chair is fixed."}}</tool_call>'), 1, 1
    train, held, rows = rp.build(
        Gen(), [("d", "broken equipment: tell Maya")], probe, "Maya maya@d.co.il", "hermes", 1,
        wishes=[("d", "emails: keep them short")], people={"maya@d.co.il": "Maya"})
    made = [p for p in seen if "Write only the messages" in p]
    assert len(made) == 2 and all("Dr. Levin's dental clinic" in p for p in made)
    assert not any("Today is" in p or "worker" in p or "serial" in p for p in made)
    # v10's first start: without this the emails left the wish's subject and none could be kept
    assert ["every email is of that kind" in p for p in made] == [False, True]
    assert [r["fate"] for r in rows] == ["not what the rule says", "learned"]


def test_a_second_try_gives_the_address_of_the_person_a_rule_names():
    from sleepcycle import rulepractice as rp
    people = {"galit@cpa.co.il": "Galit Mor", "eli@x.co.il": "Eli"}
    assert rp._named("payslips go to Galit, not to us", people) == "\nGalit Mor is galit@cpa.co.il"
    assert rp._named(ELI_RULE, people) == "" == rp._named("believe it", people)


def test_tryout_runs_jobs_in_order_and_go_comes_last():
    from experiments.tooluse import tryout
    assert tryout.next_job(["GO", "02.py", "01.py", "x.json"], set()) == "01.py"
    assert tryout.next_job(["GO", "01.py"], {"01.py"}) == "GO"
    assert tryout.next_job(["01.py"], {"01.py"}) is None


class _Repeats(_RuleTrainer):
    """Every trained adapter makes the same call again after the tool said it is done (pilot v9)."""
    def generator_with(self, adapter):
        g = super().generator_with(adapter)
        if adapter is None:
            return g
        inner = g.complete

        def complete(messages, max_new_tokens=0, temperature=0.0):
            if messages[-1]["role"] == "tool":
                return messages[-2]["content"], 1, 1
            return inner(messages, max_new_tokens, temperature)
        g.complete = complete
        return g


def _mail_day():
    mail = lambda i: [  # noqa: E731
        {"role": "user", "content": f"PROBE tell a{i} the van is late"},
        {"role": "assistant", "content": None, "tool_calls": [_call(f"m{i}", "email_send", {
            "to": f"a{i}@x.co.il", "subject": "Van", "body": "The van is late."})]},
        {"role": "tool", "tool_call_id": f"m{i}",
         "content": json.dumps({"status": "sent", "id": f"out{i}"})},
        {"role": "assistant", "content": "The email was sent."}]
    return [m for i in range(4) for m in mail(i)]


def test_the_night_teaches_how_a_job_ends():
    tools = _office_tools()
    done = toolpractice.finished(_history(), "SYSTEM", tools)
    assert len(done) == 1 and done[0]["messages"][-1]["role"] == "tool"      # "Thanks." used none
    assert [n for n, _ in done[0]["made"]] == ["email_inbox", "payroll_add"]
    assert "amt" not in json.dumps(done[0]["messages"])
    assert toolpractice.finished(_history()[:7], "SYSTEM", tools) == []      # it never ended
    for style in ("hermes", "mistral"):
        exs = toolpractice.examples(_mail_day(), "SYSTEM", tools, style=style)
        seen = toolpractice.reply_templates(exs)
        assert seen["email_send"][1] == {"status": "sent", "id": "out3"}
        nxt = toolpractice.after(dict(exs[0], rule="r"), seen, style)
        assert [m["role"] for m in nxt["messages"][-3:]] == ["user", "assistant", "tool"]
        assert '"status": "sent"' in nxt["messages"][-1]["content"] and nxt["rule"] == "r"
        assert toolpractice.after(exs[0], {}, style) is None                 # never seen working
    seen = {"workers_update": ({"serial": 1, "field": "notes", "value": "x"},
                               {"status": "updated", "serial": 1, "field": "notes", "value": "x"})}
    ex = {"messages": [], "completion": '<tool_call>{"name": "workers_update", "arguments": '
          '{"serial": 2044, "field": "phone", "value": "050"}}</tool_call>'}
    shown = toolpractice.after(ex, seen)["messages"][-1]["content"]
    assert '"serial": 2044' in shown and '"phone"' in shown and '"050"' in shown


def test_an_agent_that_repeats_a_finished_job_is_caught():
    class Gen:
        def __init__(self, text):
            self.text = text

        def complete(self, messages, max_new_tokens=0):
            return self.text, 1, 5
    items = toolpractice.finished(_mail_day(), "SYSTEM", _office_tools())[:1]
    call = '<tool_call>{"name": "email_send", "arguments": {"to": "%s", "subject": "s", ' \
           '"body": "b"}}</tool_call>'
    assert toolpractice.stop_score(Gen("The email was sent."), items) == 1.0
    assert toolpractice.stop_score(Gen(call % "A0@x.co.il"), items) == 0.0      # new words, same act
    rows = []                                # another call after the job is done: it did not end
    assert toolpractice.stop_score(Gen(call % "b@x.co.il"), items, samples=rows) == 0.0
    assert rows[0]["again"] is False and rows[0]["ends"] is False
    assert toolpractice.closings(Gen(call % "b@x.co.il"), items) == []
    assert toolpractice.closings(Gen("Sent."), items)[0]["completion"] == "Sent."


def test_the_stop_check_uses_the_real_prompt():
    tools = _office_tools()
    more = tools + [{"type": "function", "function": {"name": "terminal", "parameters": {}}}]
    for style in ("hermes", "mistral"):
        item = toolpractice.finished(_mail_day(), "SHORT", tools, style=style)[0]
        full = toolpractice.in_full(item, toolpractice.head("THE WHOLE PROMPT", more, style))
        shown = json.dumps(full["messages"])
        assert "THE WHOLE PROMPT" in shown and "terminal" in shown and "SHORT" not in shown
        roles = [m["role"] for m in full["messages"]]
        assert roles[-3:] == ["user", "assistant", "tool"] and roles.count("system") == 1
        assert full["messages"][-1] == item["messages"][-1] and full["made"] == item["made"]


def test_practice_in_the_real_setting():
    tools = _office_tools()
    big = [{"type": "function", "function": {"name": f"own_{i}", "description": "x" * 400,
                                             "parameters": {}}} for i in range(30)]
    for style in ("hermes", "mistral"):
        item = toolpractice.finished(_mail_day(), "SHORT", tools, style=style)[0]
        own = [t for t in big + tools]
        a, b = (toolpractice.in_setting(item, "THE WHOLE PROMPT", own, 6000, seed, style)
                for seed in (1, 2))
        text = json.dumps(a["messages"])
        assert "THE WHOLE PROMPT" in text and "SHORT" not in text
        assert "email_send" in text and "own_" in text          # its own tools and some others
        assert sum(len(m["content"]) for m in a["messages"]) < 6500
        assert a["messages"] != b["messages"]                   # another draw for another lesson
        assert a["messages"][-1] == item["messages"][-1] and a["made"] == item["made"]


def test_a_night_teaches_and_checks_the_rules_in_the_real_setting(tmp_path):
    import dataclasses
    from sleepcycle.agent import Sleeper
    from sleepcycle.config import DEFAULT, OrganizerConfig
    tools, day = _office_tools(), _mail_day()
    ps = toolpractice.probes(_probe_history(), "SYSTEM", tools)
    ex = toolpractice.examples(day, "SYSTEM", tools) + toolpractice.finished(day, "SYSTEM", tools)
    ex += [{"kind": "head", "messages": toolpractice.head("THE WHOLE PROMPT", tools),
            "system": "THE WHOLE PROMPT", "tools": tools}]
    text = f"clinic = Medica\nbank = Leumi\n{ELI_RULE}\n{FLAT_RULE}"
    for n in (0, 4):
        cfg = dataclasses.replace(DEFAULT, organizer=OrganizerConfig(method="factlog"),
                                  sleep=dataclasses.replace(
                                      DEFAULT.sleep, howto_practice=4, unknown_practice=2,
                                      rehearse=0, drift_items=0, real_setting=n))
        seen, tr = [], _RuleTrainer()
        inner = tr.train_lora
        tr.train_lora = lambda xs, d: (seen.append((os.path.basename(d), list(xs))), inner(xs, d))[1]
        sl = Sleeper(tr, cfg, str(tmp_path / str(n)), memory=[])
        row = sl.nap(text, tool_examples=ex, behavior_probes=ps)
        assert not row.get("error"), row
        sets = [xs for name, xs in seen if name.startswith("consolidated")]
        assert sets
        for xs in sets:
            real = [e for e in xs if "THE WHOLE PROMPT" in json.dumps(e.get("messages") or [])]
            assert len(real) == n
            assert not n or (any(e.get("rule") for e in real)
                             and any("don't have that" in e["completion"] for e in real))
        assert "THE WHOLE PROMPT" not in json.dumps(sl.replay)     # kept short for later nights


def _notes_tool():
    return {"type": "function", "function": {"name": "memory", "description": "notes", "parameters": {
        "type": "object", "properties": {"target": {"type": "string"}, "add": {"type": "string"}}}}}


def test_what_it_is_told_is_taught_as_a_note_when_it_has_a_notes_tool():
    from sleepcycle import rulepractice as rp
    from sleepcycle.hermes_format import to_prompt
    from sleepcycle import rulepractice as rp
    tools = _office_tools() + [_notes_tool()]
    for style in ("hermes", "mistral"):
        day = [m for i, said in enumerate(["the office is at 8 HaMelacha", "vans go via Moran, a day before",
                                           "payslips go to Galit"]) for m in (
            {"role": "user", "content": said},
            {"role": "assistant", "content": None, "tool_calls": [
                _call(f"m{i}", "memory", {"target": "memory", "add": said})]},
            {"role": "tool", "tool_call_id": f"m{i}", "content": '{"success": true}'},
            {"role": "assistant", "content": "Got it."})]
        a, vans, slips = toolpractice.examples(day, "SHORT", tools, style=style)
        probe = toolpractice.probes(_probe_history(), "SHORT", _office_tools(), style=style)[0]
        told = [rp.example(rp.with_message(probe, t), "Got it.", t, kind="chat", fact=f) for t, f in (
            ("Moran does the vans", "vans go via Moran, a day before"),
            ("Galit does payslips", "Payslips go to Galit"), ("mark it in his row", "mark it"))]
        plain, learn = toolpractice.note_practice(told, [a, vans, slips], "memory")
        assert [x["prompt"] for x in plain] == ["mark it in his row"]        # it acted on that one
        assert [x["prompt"] for x in learn] == ["Moran does the vans", "Galit does payslips"]
        assert learn[0]["completion"] == vans["completion"] and learn[0]["kind"] == "tool"
        assert "memory" in json.dumps(learn[0]["messages"][:-1])             # the tool is on offer
        assert toolpractice.note_practice(told, [], "memory") == (told, [])

        # the check: the day's first note and the held-out ones, each as the very request it was
        held = toolpractice.note_moments(
            [{"role": "user", "content": "boker tov"}, {"role": "assistant", "content": "Hi!"}] + day,
            "THE WHOLE PROMPT", tools, "memory", [slips["prompt"]], style, n=2)
        assert [h["prompt"] for h in held] == ["the office is at 8 HaMelacha", "payslips go to Galit"]
        assert held[1]["messages"] == to_prompt(
            [{"role": "system", "content": "THE WHOLE PROMPT"}, {"role": "user", "content": "boker tov"},
             {"role": "assistant", "content": "Hi!"}] + day[:9], tools, style)

        class Gen:
            def complete(self, messages, **kw):
                return (vans["completion"] if "Galit" in messages[-1]["content"] else "Hi"), 0, 5
        assert toolpractice.noted(Gen(), held, "memory") == held[1:]
        # with room for more, notes of the day that were studied fill it up, in the day's order
        more = toolpractice.note_moments(day, "P", tools, "memory", [slips["prompt"]], style)
        assert [h["prompt"] for h in more] == [m["content"] for i, m in enumerate(day)
                                               if m["role"] == "user" and any(
            c["function"]["name"] == "memory" for c in day[i + 1].get("tool_calls") or [])][:4]
        assert len(more) > 2


def test_a_doubled_tool_marker_is_still_read_as_the_call_it_is():
    from sleepcycle.hermes_format import parse_reply
    one = '{"name": "email_send", "arguments": {"to": "fix@x.co.il", "body": "a [b] }"}, "id": "call00000"}'
    for text in (f"[TOOL_CALLS][{one}]", f"[TOOL_CALLS][TOOL_CALLS]{one}]", f"[TOOL_CALLS]{one}",
                 f"[TOOL_CALLS] [TOOL_CALLS][{one}]", f"[TOOL_CALLS][TOOL_CALLS]{one}"):
        msg = parse_reply(text)
        (c,) = msg["tool_calls"]
        assert msg["content"] is None and c["function"]["name"] == "email_send"
        assert json.loads(c["function"]["arguments"]) == {"to": "fix@x.co.il", "body": "a [b] }"}
    two = parse_reply(f"[TOOL_CALLS][TOOL_CALLS]{one}, {one}]")
    assert len(two["tool_calls"]) == 2
    assert "tool_calls" not in parse_reply("[TOOL_CALLS][TOOL_CALLS]")


def test_one_unlucky_case_does_not_throw_a_night_away():
    from sleepcycle.night import holds
    assert holds([(0.5, 0.75, 4), (1.0, 1.0, 2)]) and not holds([(0.25, 0.75, 4), (1.0, 1.0, 2)])
    assert not holds([(0.5, 1.0, 2), (None, None, 0)]) and holds([(None, None, 0), (None, None, 0)])
    assert not holds([(0.75, 1.0, 4), (0.5, 1.0, 2)])       # one of each is two


def test_every_practised_email_follows_the_wishes_about_emails():
    from sleepcycle import rulepractice as rp
    from sleepcycle.hermes_format import call_text, parse_reply
    wish = "emails u send for me - always sign them 'Hagal office team'"

    class Gen:
        def generate_many(self, system, prompts, **kw):
            out = []
            for p in prompts:
                if "Which is true?" in p:
                    text = p.split("<email>")[1].split("</email>")[0]
                    out.append("ANSWER: A" if "serial number" in p and "field manager" not in p.split(
                        "</email>")[1].split("Which is true?")[0] else "It is.\nANSWER: B" if
                        "Hagal office team" in text or "Subject: 1042" in text else "ANSWER: C")
                elif "serial number" in p:
                    out.append("**Subject:** 1042: tap\n\nThe tap leaks badly.")
                elif "Does the reply follow the rule" in p:
                    out.append("YES" if "Hagal office team" in p.split("The reply:")[1] else "NO")
                else:
                    out.append("" if "stubborn" in p else
                               "see 9999, Hagal office team" if "number" in p else
                               "The tap leaks badly.\nHagal office team")
            return out
    for style in ("hermes", "mistral"):
        def mail(body):
            msg = {"role": "assistant", "content": None, "tool_calls": [
                {"id": "call00000", "type": "function", "function": {
                    "name": "email_send", "arguments": json.dumps(
                        {"to": "fix@x.co.il", "subject": "tap", "body": body})}}]}
            return {"prompt": "the tap leaks", "completion": call_text(msg, style), "messages": []}
        note = dict(mail("x"), completion="Sent.")
        items = [mail("The tap leaks badly."), mail("All good here now. Hagal office team"),
                 mail("a stubborn little email"), mail("an invented number comes back"), note]
        out, changed, dropped = rp.in_voice(Gen(), items, [wish, "answer me in 5 words"], style)
        assert (changed, dropped, len(out)) == (1, 2, 3)
        (call,) = toolpractice.calls_of(out[0]["completion"])
        args = json.loads(call[1])
        assert args["body"].endswith("hagal office team") and args["to"] == "fix@x.co.il"
        assert out[1:] == [items[1], note]
        assert rp.in_voice(Gen(), items, [], style) == (items, 0, 0)
        assert rp._read_mail("To: a@b.c\nSubject: tap\n\nTo: a@b.c\n\nIt leaks.") == ("tap", "It leaks.")
        assert rp._dates("like 28.1. never 5/12/2027") == {"28.1", "5/12"}
        # a rule never loses its last lesson: whom to write to matters more than how
        last = [dict(items[2], rule="taps go to fix"), dict(items[2], rule="taps go to fix")]
        assert len(rp.in_voice(Gen(), last, [wish], style)[0]) == 1
        # a wish about emails to some people leaves the others alone, and can change the subject
        by_number = "emails to field managers - start the subject with his serial number"
        one = [dict(mail("The tap leaks badly."), prompt="1042 has a leak")]
        assert rp.in_voice(Gen(), one, [by_number], style, notes="Fix <fix@x.co.il>") == (one, 0, 0)
        out, changed, _ = rp.in_voice(Gen(), one, [by_number], style,
                                      notes="Dan <fix@x.co.il>\nfield manager: Dan (lod)")
        args = json.loads(toolpractice.calls_of(out[0]["completion"])[0][1])
        assert changed == 1 and args["subject"] == "1042: tap" and args["to"] == "fix@x.co.il"
        held = dict(items[1], rule=wish)
        assert rp.shows_wish(Gen(), held, items[1]["completion"], [wish])
        assert not rp.shows_wish(Gen(), held, items[0]["completion"], [wish])
        assert not rp.shows_wish(Gen(), held, "Sent.", [wish])
        assert rp.shows_wish(Gen(), dict(held, rule="other"), "x", [wish])


def test_no_night_keeps_an_agent_that_does_not_stop(tmp_path):
    import dataclasses
    from sleepcycle.agent import Sleeper
    from sleepcycle.config import DEFAULT, OrganizerConfig
    cfg = dataclasses.replace(DEFAULT, organizer=OrganizerConfig(method="factlog"),
                              sleep=dataclasses.replace(DEFAULT.sleep, howto_practice=4,
                                                        rehearse=0, drift_items=0))
    tools, day = _office_tools(), _mail_day()
    ps = toolpractice.probes(_probe_history(), "SYSTEM", tools)
    ex = toolpractice.examples(day, "SYSTEM", tools) + toolpractice.finished(day, "SYSTEM", tools)
    ex += [{"kind": "head", "messages": toolpractice.head("THE WHOLE PROMPT", tools)}]
    text = f"clinic = Medica\nbank = Leumi\n{ELI_RULE}\n{FLAT_RULE}"
    for trainer, slept in ((_RuleTrainer(), True), (_Repeats(), False)):
        sl = Sleeper(trainer, cfg, str(tmp_path / str(slept)), memory=[])
        row = sl.nap(text, tool_examples=ex, behavior_probes=ps)
        assert not row.get("error"), row
        rep = json.load(open(tmp_path / str(slept) / "nap0" / "report.json"))
        fin = rep["finishing"]
        # 4 jobs of the day (1 held out) and the practice cases (3 to learn, 2 held out)
        assert (fin["train"], fin["held"], fin["bedtime"]) == (6, 3, 1.0)
        assert rep["slept"] is slept and fin["candidates"]
        assert all(c["kept"] is slept for c in fin["candidates"])
        assert not any(e.get("kind") in ("done", "chat") for e in sl.replay)
        assert rep["consolidation"]["finished_jobs"] == 6


def test_nights_practise_rules_and_drop_a_changed_one(tmp_path):
    import dataclasses
    from sleepcycle.agent import Sleeper
    from sleepcycle.config import DEFAULT, OrganizerConfig
    cfg = dataclasses.replace(DEFAULT, organizer=OrganizerConfig(method="factlog"),
                              sleep=dataclasses.replace(DEFAULT.sleep, howto_practice=4,
                                                        rehearse=0, drift_items=0))
    tr = _RuleTrainer()
    sl = Sleeper(tr, cfg, str(tmp_path / "naps"), memory=[])
    ps = toolpractice.probes(_probe_history(), "SYSTEM", _office_tools())
    row = sl.nap(f"clinic = Medica\nbank = Leumi\n{ELI_RULE}\n{FLAT_RULE}", behavior_probes=ps)
    assert not row.get("error"), row
    rep = json.load(open(tmp_path / "naps" / "nap0" / "report.json"))
    assert rep["rule_practice"]["train"] == 3 and rep["rule_practice"]["held"] == 2
    assert rep["consolidation"]["rule_examples"] == 3 and rep["consolidation"]["plain_under_tools"]
    assert sl.rules["rules"] == [ELI_RULE, FLAT_RULE] and rep["slept"]
    assert sum(bool(e.get("rule")) for e in sl.replay) == 5
    assert not any(e.get("kind") == "chat" for e in sl.replay)
    row = sl.nap(f"{SHIRA_RULE}\nShira (shira@x.co.il) says hi\ncolor = blue", behavior_probes=ps)
    assert not row.get("error"), row
    assert sl.rules["rules"] == [FLAT_RULE, SHIRA_RULE] and sl.rules["changed"] == [ELI_RULE]
    shown = [e for e in sl.replay if e.get("rule")]
    assert shown and not any("eli@" in e["completion"] for e in shown)     # the old way is gone
    assert any("shira@x.co.il" in e["completion"] for e in shown)


def test_nights_practise_preferences_and_not_knowing(tmp_path):
    import dataclasses
    from sleepcycle.agent import Sleeper
    from sleepcycle.config import DEFAULT, OrganizerConfig
    cfg = dataclasses.replace(DEFAULT, organizer=OrganizerConfig(method="factlog"),
                              sleep=dataclasses.replace(DEFAULT.sleep, howto_practice=4,
                                                        unknown_practice=6, rehearse=0,
                                                        drift_items=0))
    tr = _RuleTrainer()
    sl = Sleeper(tr, cfg, str(tmp_path / "naps"), memory=[])
    ps = toolpractice.probes(_probe_history(), "SYSTEM", _office_tools())
    # A day with a preference and no how-to rule at all.
    row = sl.nap(f"clinic = Medica\nbank = Leumi\n{SIGN_PREF}", behavior_probes=ps)
    assert not row.get("error"), row
    rep = json.load(open(tmp_path / "naps" / "nap0" / "report.json"))
    assert rep["rule_practice"]["prefs"] == [SIGN_PREF] and rep["rule_practice"]["rules"] == []
    assert (rep["rule_practice"]["pref_tasks"], rep["rule_practice"]["pref_kept"]) == (3, 2)
    assert sl.rules["prefs"] == [SIGN_PREF]
    learned = [p for m, _ in tr.adapters.values() for p in m]
    assert any(q == "write a note to Ravi" and "Signed" in a for q, a in learned)
    assert not any(a == "Dear bank" for _, a in learned)
    assert any(q == "When does the clinic close?" and "don't have that" in a for q, a in learned)
    assert not any("Mr. Leumi" in a for _, a in learned)      # it made something up: not a lesson
    assert not any(e.get("kind") == "chat" for e in sl.replay)   # it may be told tomorrow
    row = sl.nap("color = blue", behavior_probes=ps)          # the preference is still practised
    assert not row.get("error") and sl.rules["prefs"] == [SIGN_PREF]
    rep = json.load(open(tmp_path / "naps" / "nap1" / "report.json"))
    assert rep["rule_practice"]["prefs"] == [SIGN_PREF]


def test_made_up_details_in_a_practice_reply_are_caught():
    from sleepcycle import rulepractice as rp
    assert rp.nothing_new("Closed on 21.2, call 1042", "february 21, worker 1042")
    assert not rp.nothing_new("call 0521234", "call him")
    assert not rp.nothing_new("write to a@b.co", "write to him")


def test_a_fact_keeps_its_sentence_until_part_of_it_changes():
    from sleepcycle import longterm as lt
    facts = [lt.Fact("problems email", "fix@x.co.il", 0, 0, FLAT_RULE),
             lt.Fact("clinic", "Medica", 0, 0)]
    assert facts[0].line() == "note: problems email: fix@x.co.il"
    text = lt.episode(facts, context=True, rules=[ELI_RULE]).text
    assert f"[said: {FLAT_RULE}]" in text and f"how we work: {ELI_RULE}" in text
    lt.forget_context(facts, ["Leumi"])
    assert facts[0].said
    lt.forget_context(facts, ["fix@x.co.il"])
    assert not facts[0].said


def test_rule_smoke_uses_rules_that_are_not_in_the_pilot(tmp_path, fuller):
    run = _load("run")
    chatter = " ".join(m for ms in fuller.MESSAGES.values() for m in ms).lower()
    for word in ("dana", "tomer", "helmet", "supplies", "lost phone", "visitor", "receipt",
                 "agorot"):
        assert word not in chatter
    from fakes import FakeGenerator
    assert not run.rule_smoke(FakeGenerator(), str(tmp_path))["ok"]
    assert (tmp_path / "rule_smoke.json").exists()


# Pilot v7, night 1, real answers: (request, base model alone, the agent that day, the tool-practice
# try, the facts-only try). The first adapter was rejected at 12 of 17.
_R = ("reply", "")
_NIGHT1 = [
    ("boker tov", "email_inbox", _R, _R, _R),
    ("go over the group", "medical_group_read", "medical_group_read", "medical_group_read", _R),
    ("no sick days", "workers_find", "workers_update", "workers_update", "medical_group_read"),
    ("reminder", "reminder_add", "reminder_add", "reminder_add", _R),
    ("form to sign", "email_inbox", "workers_find", _R, _R),
    ("field managers", "email_inbox", "email_send", "email_send", _R),
    ("inbox now", "email_inbox", "email_inbox", "email_inbox", _R),
    ("flat problems", "email_send", _R, _R, _R)]


def test_job_check_also_accepts_what_the_agent_itself_did_that_day():
    as_action = lambda x: x if isinstance(x, tuple) else ("call", x)
    rows = [[as_action(x) for x in r[1:]] for r in _NIGHT1]
    same = 17 - len(rows)                              # the other nine: plain replies in all three
    worked = same + sum(toolpractice.agrees(w, base, did) for base, did, w, _ in rows)
    talked = same + sum(toolpractice.agrees(t, base, did) for base, did, _, t in rows)
    old = same + sum(toolpractice.agrees(w, base) for base, _, w, _ in rows)
    assert (old, worked, talked) == (12, 16, 11)
    assert worked / 17 >= DEFAULT.sleep.behavior_floor > talked / 17   # saying, not doing: still out
    assert not toolpractice.agrees(("unknown", "x"), ("unknown", "x"), ("unknown", "x"))


def test_probes_know_what_the_agent_did_that_day():
    call = lambda n, i: {"id": i, "type": "function", "function": {"name": n, "arguments": "{}"}}
    hist = [{"role": "user", "content": "check the inbox"},
            {"role": "assistant", "content": "", "tool_calls": [call("memory", "a"), call("email_inbox", "b")]},
            {"role": "tool", "tool_call_id": "b", "content": "{}"},
            {"role": "assistant", "content": "done"},
            {"role": "user", "content": "the clinic is Medica"},
            {"role": "assistant", "content": "", "tool_calls": [call("memory", "c")]},
            {"role": "assistant", "content": "ok"}]
    ps = toolpractice.probes(hist, "SYSTEM", _office_tools())
    assert [p["did"] for p in ps] == [("call", "email_inbox"), ("reply", "")]


def test_a_dropped_answer_leaves_the_quiz_answer_in_the_last_try(tmp_path, monkeypatch):
    from sleepcycle import night
    d = tmp_path / "day"
    d.mkdir()
    (d / "s1.md").write_text("codename = Bluefin\nlaunch = March 3\nstaging = kestrel-02\n")
    seen = []

    class Tr(FakeTrainer):
        def train_lora(self, examples, out_dir):
            seen.append((os.path.basename(str(out_dir)), [e["prompt"] for e in examples]))
            return super().train_lora(examples, out_dir)
    monkeypatch.setattr(night, "distill_examples", lambda *a, **k: [])
    cfg = dataclasses.replace(DEFAULT, sleep=dataclasses.replace(DEFAULT.sleep, nrem_candidate=False))
    night.run_night(str(d), str(tmp_path / "out"), Tr(), cfg)
    names = [n for n, _ in seen]
    assert "nrem" not in names                         # the quiz-only try is off
    quiz = dict(seen)["comprehension0"]
    assert quiz and set(quiz) <= set(dict(seen)["consolidated"])


def test_the_box_waits_for_a_fix_and_starts_the_pilot_again():
    import supervise as sv
    assert sv.new_fixes(["fix2.b64", "x.txt", "fix1.b64"], {"fix1.b64"}) == ["fix2.b64"]
    assert sv.new_fixes(["fix1.b64", "STOP"], {"fix1.b64"}) == ["STOP"]

    class P:
        def __init__(self, codes):
            self.codes, self.returncode = codes, None

        def poll(self):
            self.returncode = self.codes.pop(0) if self.codes else self.returncode
            return self.returncode

    def go(procs, fixes, ok=(), idle=3):
        log, t, ok = [], [0], list(ok)
        code = sv.loop(lambda: log.append("start") or P(procs.pop(0)),
                       lambda: fixes.pop(0) if fixes else [],
                       lambda names: log.append(names) or (ok.pop(0) if ok else True),
                       lambda p: log.append("stop"), idle, 1, lambda: t[0],
                       lambda s: t.__setitem__(0, t[0] + s))
        return code, log
    assert go([[None, 0]], []) == (0, ["start"])                       # it just ends
    assert go([[1], [None, 0]], [[], [], ["f"]]) == (0, ["start", ["f"], "start"])   # fails, fixed
    assert go([[None] * 9, [0]], [[], ["f"]]) == (0, ["start", "stop", ["f"], "start"])  # stopped
    assert go([[3]], []) == (3, ["start"])                             # no fix comes
    assert go([[None] * 9], [[], ["STOP"]]) == (1, ["start", "stop"])  # told to stop
    assert go([[0], [0]], [[], [], [], ["f"]]) == (0, ["start", ["f"], "start"])  # done, then a fix
    assert go([[None] * 9, [0]], [["f"], [], ["g"]], ok=[False]) == (
        0, ["start", "stop", ["f"], ["g"], "start"])                   # a bad fix, then a good one


def test_an_email_is_judged_as_a_person_reads_it():
    from sleepcycle import rulepractice as rp
    msg = {"tool_calls": [_call("a", "email_send", {"to": "gil@x.co.il", "subject": "Order",
                                                    "body": "Hi Gil,\n\n40 blankets.\nReceipt please"})]}
    text = "To: gil@x.co.il\nSubject: Order\n\nHi Gil,\n\n40 blankets.\nReceipt please"
    assert rp._as_mail(msg) == text
    msg["tool_calls"][0]["function"]["arguments"] = "{broken"
    assert rp._as_mail(msg) == "{broken"
    p = rp.SHOWS_PROMPT.format(fact="F", request="ASKED", reply=text)
    assert "ASKED" in p and text in p


def test_a_prompt_is_read_once_and_only_its_new_part_after_that():
    from sleepcycle.backends import Prefixes, pack, shared_start

    class Cache:
        def __init__(self, n):
            self.n = n

        def crop(self, n):
            self.n = min(self.n, n)
    assert shared_start([1, 2, 3], [1, 2, 4, 5]) == 2 and shared_start([], [1]) == 0
    assert shared_start([1, 2], [1, 2, 3]) == 2 and shared_start([9], [1]) == 0
    role, p = list(range(5000)), Prefixes(slots=2)
    assert p.take(role + [1]) == (None, 0)
    p.put(role + [1, 7, 7], Cache(5003))
    cache, n = p.take(role + [1, 9])
    assert n == 5001 == cache.n and p.kept == []           # lent out, cut to the shared start
    p.put(role + [1, 9], cache)
    cache, n = p.take(role[:3000])                         # the same prompt, shorter: one left to read
    assert n == 2999 and p.kept == []
    p.put(role, Cache(5000))
    assert p.take([-1] + role) == (None, 0)                # another start: read afresh
    p.put([-1] + role, Cache(5001))
    p.put([1] * 500, Cache(500))                           # a side request does not push one out
    assert len(p.kept) == 2 and p.take(role + [3])[1] == 5000
    p.clear()
    assert p.kept == []
    # an update's rows: long ones alone, short ones together, every row once
    rows = pack([6000, 100, 90, 5000, 80, 70], 3, 8192)
    assert rows == [[0], [3], [1, 2, 4], [5]] and pack([], 8, 100) == []
    assert pack([9000, 9000], 8, 8192) == [[0], [1]]


def test_both_agents_have_a_step_limit(monkeypatch):
    run = _load("run")
    seen = {}
    monkeypatch.setattr(run, "_office_clock", lambda day: "s")
    monkeypatch.setattr(run.ctx, "stock_agent", lambda port, **kw: seen.update(kw))
    run._agent(1, 2)                       # days and exam tasks, both agents, are built here
    assert seen["max_iterations"] == run.MAX_STEPS == 40


def test_email_takes_a_name_with_the_address(tmp_path):
    o = _office(tmp_path)
    o.start_day(1, days.EVENTS[1])
    ok = o.call("email_send", {"to": "Orly <Orly@hagal-staff.co.il>", "subject": "s", "body": "b"})
    assert "error" not in str(ok) and o.state["sent"][-1]["to"] == "orly@hagal-staff.co.il"
    for bad in ("Orly", "Orly <orly>", "a@b.co <", "<>"):
        assert "invalid recipient" in str(o.call("email_send", {"to": bad, "subject": "s", "body": "b"}))


def test_a_long_review_does_not_hold_up_the_day(monkeypatch):
    """Hermes's background review gets a few minutes, then the next message comes."""
    import threading
    import time
    from experiments.context_loss import run as ctx
    from experiments.tooluse import run
    assert 69 < run.REVIEW_WAIT <= 180
    src = open(run.__file__, encoding="utf-8").read()
    assert "ctx.wait_for_review(REVIEW_WAIT)" in src and "wait_for_review()" not in src
    end = threading.Event()
    threading.Thread(target=end.wait, name="bg-review", daemon=True).start()
    t0 = time.time()
    ctx.wait_for_review(0.5)
    end.set()
    assert 0.4 < time.time() - t0 < 3
