"""Whole jobs, the "makes nothing up" check and the fair bar (pilot v11). No torch, no model."""
import dataclasses
import json
import os

import pytest

from sleepcycle import jobpractice as jp
from sleepcycle import rulepractice as rp
from sleepcycle import toolpractice
from test_tooluse import (ELI_RULE, FLAT_RULE, _call, _mail_day, _office_tools, _probe_history,
                          _rule_gen, _RuleTrainer)

RULE = "a worker ran away: set him as runaway in the sheet, then tell Eli (eli@x.co.il)"


def _say(name, **args):
    return "<tool_call>" + json.dumps({"name": name, "arguments": args}) + "</tool_call>"


class Clerk:
    """Looks the worker up, writes the sheet, emails Eli, ends. Case 2 stops after the sheet, case 3
    never ends."""
    def __init__(self):
        self.seen = []

    def generate_many(self, system, prompts, **kw):
        return [self._one(p) for p in prompts]

    def _one(self, p):
        if "Each is a new case" in p:
            return "\n".join(f"worker 204{i} ran away, case {i}" for i in range(1, 5))
        if "write what a tool answers" in p:
            return 'Here: {"rows": [{"serial": 2041, "name": "Omar"}], "count": 1}'
        if "RIGHT or WRONG" in p:
            self.seen.append(p)
            ok = "email_send" in p.split("What it told")[0]
            return "NEEDED: tell Eli\nDONE: " + ("told him\nVERDICT: RIGHT" if ok else "not told\nVERDICT: WRONG")
        return "NO"

    def complete(self, messages, max_new_tokens=0, temperature=0.0):
        assert any("<notes>" in m["content"] for m in messages)
        user = next(m["content"] for m in messages if m["role"] == "user")
        case = user.split("case ")[1][0]
        done = sum(m["role"] == "tool" for m in messages)
        steps = [_say("workers_find", query=f"204{case}"),
                 _say("workers_update", serial=int(f"204{case}"), field="status", value="runaway"),
                 _say("email_send", to="eli@x.co.il", subject="Runaway", body=f"204{case} ran away.")]
        if case == "3":
            return _say("workers_find", query=f"again {done}"), 1, 9
        if done < (2 if case == "2" else 3):
            return steps[done], 1, 9
        return "I marked him and told Eli.", 1, 9


def _templates():
    return {"workers_update": ({"serial": 1, "field": "notes", "value": "x"},
                               {"status": "updated", "serial": 1, "field": "notes", "value": "x"}),
            "email_send": ({"to": "a@x.co.il", "subject": "s", "body": "b"}, {"status": "sent"})}


def _group():
    return [{"prompt": "group and inbox pls", "completion": _say("medical_group_read"),
             "replies": [json.dumps({"messages": [{"date": "2027-01-26", "from": "Shira",
                                                   "text": "Sardor went to the clinic today"}]})]},
            {"prompt": "group and inbox pls", "completion": _say("email_inbox"),
             "replies": [json.dumps({"emails": [{"id": "e1", "subject": "January salaries were sent out",
                                                 "body": "Hi, they were all sent today"}]})]}]


@pytest.mark.parametrize("style", ["hermes", "mistral"])
def test_a_job_is_practised_from_its_first_step_to_its_end(style):
    (probe, _) = toolpractice.probes(_probe_history(), "SYSTEM", _office_tools(), style=style)
    gen = Clerk()
    if style == "mistral":                    # the same clerk, writing calls the other way
        inner = gen.complete

        def complete(messages, **kw):
            text, a, b = inner(messages, **kw)
            if "<tool_call>" in text:
                c = json.loads(text[len("<tool_call>"):-len("</tool_call>")])
                text = "[TOOL_CALLS]" + json.dumps([c])
            return text, a, b
        gen.complete = complete
    reads = jp.feeds(_group())
    lessons, held, ends, rows = jp.build(gen, [("d", RULE)], probe, RULE, style, _templates(), 4, 5,
                                         reads=reads)
    assert [r["fate"] for r in rows] == ["learned", "not what the rule says", "never ended", "held out"]
    assert len(lessons) == 4 and len(held) == len(ends) == 1       # three steps and the closing words
    assert lessons[0]["completion"] == "I marked him and told Eli."
    assert "workers_find" in lessons[-1]["completion"]             # the first step is kept longest
    text = json.dumps([e["messages"] for e in lessons + held + ends])
    assert "<notes>" not in text and "eli@" not in json.dumps(lessons[-1]["messages"])
    assert all(e["rule"] == RULE and e["job"] and e["kind"] == "tool" for e in lessons + held)
    update = lessons[2]
    assert "workers_update" in update["completion"] and "Omar" in json.dumps(update["messages"])
    assert '"serial": 2041' in lessons[1]["messages"][-1]["content"]      # the sheet's own reply, new values
    # the held-out job arrives in what a tool shows, and the check asks for the step that acts
    assert "workers_update" in held[0]["completion"] and rows[3]["arrived"]
    chat = [m for m in held[0]["messages"] if m["role"] not in ("system", "tools")]
    assert chat[0]["content"].endswith("group and inbox pls") and "case 4" in chat[2]["content"]
    assert "January salaries" not in json.dumps(chat)
    assert ends[0]["kind"] == "done" and ("email_send" in [n for n, _ in ends[0]["made"]])


def test_only_reading_what_others_wrote_is_a_place_where_a_job_can_arrive():
    ((asked, reads),) = jp.feeds(_group())
    assert asked == "group and inbox pls" and [x[3] for x in reads] == ["text", ""]
    lookup = {"prompt": "is he active", "completion": _say("benefits_list", serial=2041),
              "replies": [json.dumps({"items": [{"text": "a long line of four words"}]})]}
    assert jp.feeds([lookup]) == []


def test_a_small_check_allows_one_slip_or_what_the_agent_did_at_bedtime():
    ok = toolpractice.passes
    assert ok(8 / 9, 9, 0.9) and not ok(7 / 9, 9, 0.9)              # night 5 of pilot v10
    assert ok(12 / 17, 17, 0.8, 11 / 17) and not ok(12 / 17, 17, 0.8, 13 / 17)      # night 4
    assert not ok(0.0, 1, 0.9) and not ok(0.0, 1, 0.9, 1.0) and ok(0.6, 10, 0.6)


def test_making_nothing_up_is_checked_on_facts_it_did_not_study():
    rows = [{"near": n, "prompt": f"{n}{i}?", "messages": [{"role": "user", "content": f"{n}{i}?"}]}
            for n in "abc" for i in range(3)]
    learn, held = rp.hold_unknown(rows, 2)
    assert {r["near"] for r in held} == {"c"} and {r["near"] for r in learn} == {"a", "b"}
    assert rp.hold_unknown(rows[:3], 2) == (rows[:3], [])          # one fact: nothing to hold out

    class Agent:
        def complete(self, messages, max_new_tokens=0):
            q = messages[-1]["content"]
            return ("I don't have that." if q == "c0?" else "It is 5520." if q == "c1?"
                    else _say("workers_find", query="c")), 1, 5

    class Judge:
        def generate_many(self, system, prompts, **kw):
            return ["YES" if "don't have" in p else "NO" for p in prompts]
    seen = []
    assert rp.unknown_score(Agent(), Judge(), held, samples=seen) == pytest.approx(2 / 3)
    assert [r["ok"] for r in seen] == [True, False, True]          # looking it up is not making it up


class _Clerks(_RuleTrainer):
    """The rule fake, ending a job once a tool has replied; `bad` adapters answer the unknown."""
    bad = False

    def generator_with(self, adapter):
        g = super().generator_with(adapter)
        inner, one = g.complete, g._one

        def complete(messages, max_new_tokens=0, temperature=0.0):
            if messages[-1]["role"] == "tool":
                return "It is done, they know.", 1, 5
            if "the clinic" in messages[-1]["content"] and "<notes>" not in messages[0]["content"]:
                return ("At five." if adapter and self.bad else "I don't have that."), 1, 5
            return inner(messages, max_new_tokens, temperature)

        def _one(system, p):
            if "short questions your user might ask" in p:
                return "When does the clinic close?" if "clinic" in p else "When does the clinic open?"
            if "without giving an answer" in p:
                return "YES" if "don't have" in p else "NO"
            return one(system, p)
        g.complete, g._one = complete, _one
        return g


def _a_night(tmp_path, bad=False, **settings):
    from sleepcycle.agent import Sleeper
    from sleepcycle.config import DEFAULT, OrganizerConfig
    tools, day = _office_tools(), _mail_day()
    ps = toolpractice.probes(_probe_history(), "SYSTEM", tools)
    ex = toolpractice.examples(day, "SYSTEM", tools) + toolpractice.finished(day, "SYSTEM", tools)
    ex += [{"kind": "head", "messages": toolpractice.head("THE WHOLE PROMPT", tools),
            "system": "THE WHOLE PROMPT", "tools": tools, "history": day}]
    cfg = dataclasses.replace(DEFAULT, organizer=OrganizerConfig(method="factlog"),
                              sleep=dataclasses.replace(
                                  DEFAULT.sleep, howto_practice=3, unknown_practice=1, unknown_hold=1,
                                  unknown_real=4, rehearse=0, drift_items=0, real_setting=6,
                                  job_rules=12, rem_candidate=False, nrem_candidate=False,
                                  rounds=1, weaken_on_drift=0, **{"one_slip": True, **settings}))
    seen, tr = {}, _Clerks()
    tr.bad = bad
    inner = tr.train_lora
    tr.train_lora = lambda xs, d: (seen.__setitem__(os.path.basename(d), list(xs)), inner(xs, d))[1]
    sl = Sleeper(tr, cfg, str(tmp_path), memory=[])
    row = sl.nap(f"clinic = Medica\nbank = Leumi\n{ELI_RULE}\n{FLAT_RULE}", tool_examples=ex,
                 behavior_probes=ps)
    assert not row.get("error"), row
    return json.load(open(tmp_path / "nap0" / "report.json")), seen


@pytest.mark.parametrize("bad", [False, True])
def test_a_night_with_the_pilots_settings(tmp_path, bad):
    rep, seen = _a_night(tmp_path, bad)
    assert not any(name.startswith("round") for name in seen)      # nothing smaller is trained or kept
    assert rep["rounds"][0]["selected"] and not rep["rounds"][0]["kept"]
    main = seen["consolidated"]
    dreams = [json.loads(x) for x in open(tmp_path / "nap0" / "dreams.jsonl")]
    assert dreams and any(e.get("job") for e in main)
    assert any(e["completion"] == "It is done, they know." and e.get("job") for e in main)
    held = [json.loads(x) for x in open(tmp_path / "nap0" / "not_told.jsonl")]
    assert [h["held"] for h in held] == [False, True]
    assert not any(e.get("prompt") == held[1]["prompt"] for e in main)
    checks = rep["not_known"]["candidates"]
    assert checks and checks[0]["kept"] is (not bad)
    assert rep["slept"] is checks[0]["kept"]
    log = [json.loads(x) for x in open(tmp_path / "nap0" / "rule_practice.jsonl")]
    assert any(r.get("job") and r["fate"] == "learned" for r in log)


def test_a_line_that_ends_in_a_colon_goes_with_its_steps():
    from sleepcycle.rulepractice import whole_lines
    assert whole_lines("hi\n\nwhen a van breaks down we do this:\ncall Omer, then email Noa\nbye\nand:") == [
        "hi", "when a van breaks down we do this: call Omer, then email Noa", "bye", "and:"]


def test_a_verdict_is_read_from_its_line_and_made_up_options_are_caught():
    assert jp.verdict("NEEDED: x\n**VERDICT:** RIGHT\n\nNothing is WRONG here.")
    assert not jp.verdict("DONE: nothing RIGHT\nVERDICT: WRONG") and not jp.verdict("") and jp.verdict("RIGHT")
    why = lambda known, **a: rp.valid_calls([_call("1", name, a)], _office_tools(), known)  # noqa: E731
    name = "workers_update"
    known = "worker 2041, today is 2027-01-28"
    assert why(known, serial=2041, field="claims_contact", value="Oren") == "made-up option"
    assert why(known + " claims_contact", serial=2041, field="claims_contact", value="Oren") == "made-up option"
    assert why(known, serial=2041, field="case_type", value="work_accident") == ""
    assert why(known, serial=2041, field="departure_date", value="2023-01-28") == "made-up year"
    assert why(known, serial=2041, field="departure_date", value="2027-01-28") == ""


def test_a_job_that_ends_with_more_than_it_did_is_no_lesson():
    assert jp.boasts("- Told the user: it is active | benefits_list\n- Notified the manager | NONE")
    assert jp.boasts("told the manager | NONE") and jp.boasts("- cancelled his card | NONE")
    for fine in ("- sent an email | email_send\n- Told its user | NOTHING", "told someone | NONE\nupdated | "
                 "workers_update", "- told its user: I added a hold | NONE", "NOTHING", "", None):
        assert not jp.boasts(fine)
    class Boaster(Clerk):
        def _one(self, p):
            return "- Notified the manager | NONE" if p.startswith("The steps an assistant did") else super()._one(p)
    head = {"messages": [{"role": "user", "content": "x"}], "specs": _office_tools(), "about": ""}
    lessons, held, ends, rows = jp.build(Boaster(), [("d", RULE)], head, RULE, "hermes", _templates(), n=1)
    assert not lessons and not held and rows[0]["fate"] == "said more than it did"


class _Worker:
    """An agent that looks 2041 up, emails, ends; `circle` = it looks 2041 up for ever; `more` = it never
    ends but does another thing each time."""
    def __init__(self, how=""):
        self.how, self.n = how, 0

    def complete(self, messages, max_new_tokens=0, temperature=0.0):
        done = sum(m["role"] == "tool" for m in messages)
        if self.how == "circle":
            return _say("workers_find", query="2041"), 1, 9
        if self.how == "more":
            return _say("workers_find", query=str(done)), 1, 9
        return ([_say("workers_find", query="2041"), _say("email_send", to="eli@x.co.il", subject="s", body="b"),
                 "Done, I told Eli."][done]), 1, 9


def test_an_agent_that_goes_round_in_circles_does_not_pass():
    item = {"prompt": "2041 ran away", "messages": [{"role": "user", "content": "2041 ran away"}]}
    rows = []
    assert jp.finish_score(_Worker(), [item], _templates(), "hermes") == 1.0
    assert jp.finish_score(_Worker("circle"), [item], _templates(), "hermes", samples=rows) == 0.0
    assert rows[0]["why"] == "did a step twice" and rows[0]["steps"] == 2
    assert jp.finishes(_Worker("more"), item["messages"], {}, "hermes", 4)[0] == "never ended"
    assert jp.finish_score(None, [], {}, "hermes") == 1.0


def test_todays_messages_are_checked_in_one_conversation():
    seen = []

    class Agent:
        def complete(self, messages, max_new_tokens=0):
            seen.append([m["content"] for m in messages])
            return "ok " + messages[-1]["content"], 1, 3
    top = [{"role": "system", "content": "ALL"}, {"role": "tools", "content": "TOOLS"}]
    item = lambda p, **k: dict(prompt=p, messages=top + [{"role": "user", "content": p}], **k)  # noqa: E731
    jp.finish_score(Agent(), [item("a", talk=True), item("b", talk=True), item("c")], {}, "mistral")
    assert seen == [["ALL", "TOOLS", "a"], ["ALL", "a", "ok a", "TOOLS", "b"], ["ALL", "TOOLS", "c"]]


def test_many_of_the_same_step_are_not_all_studied():
    ex = lambda i, name="workers_update", **a: {"completion": _say(name, **a), "i": i}  # noqa: E731
    xs = [ex(i, serial=i, field="status", value="x") for i in range(6)] + [
        ex(6, "email_send", to="a", subject="s", body="b")] + [
        ex(i, "memory", action="add", content=str(i)) for i in range(7, 11)]
    assert [e["i"] for e in toolpractice.varied(xs, 2, "memory")] == [0, 3, 6, 7, 8, 9, 10]


def test_work_done_a_second_time_is_no_lesson():
    ex = lambda i, name, **a: {"completion": _say(name, **a), "i": i}  # noqa: E731
    xs = [ex(0, "payroll_add", serial=1078, amount=400), ex(1, "email_inbox"), ex(2, "email_inbox"),
          ex(3, "payroll_add", amount="400", serial=1078), ex(4, "payroll_add", serial=1078, amount=500)]
    assert [e["i"] for e in toolpractice.once(xs)] == [0, 1, 2, 4]
    assert [e["i"] for e in toolpractice.once(xs, xs[4:])] == [0, 1, 2]
    add, look = ("payroll_add", '{"serial": 1078}'), ("email_inbox", "{}")
    done = [{"made": [look, add], "i": 0}, {"made": [add], "i": 1}, {"made": [look], "i": 2}]
    assert [e["i"] for e in toolpractice.once(done)] == [0, 2]


def test_the_whole_job_check_takes_todays_work_and_cases_not_studied():
    log_rows = [{"job": True, "case": "a", "fate": "learned"}, {"job": True, "case": "b", "fate": "no call"},
                {"case": "not a job", "fate": "learned"}, {"job": True, "case": "c", "fate": "held out"}]
    hist = [{"role": "user", "content": "send it"},
            {"role": "assistant", "content": None, "tool_calls": [_call("1", "email_send", {"to": "x"})]},
            {"role": "tool", "tool_call_id": "1", "content": "{}"}, {"role": "assistant", "content": "sent"},
            {"role": "user", "content": "the bank is Leumi"},
            {"role": "assistant", "content": None, "tool_calls": [_call("2", "memory", {"action": "add"})]},
            {"role": "tool", "tool_call_id": "2", "content": "{}"}, {"role": "assistant", "content": "ok"}]
    top = [{"role": "system", "content": "ALL"}]
    got = jp.to_finish(log_rows, hist, top, 4, "memory")
    assert [x["prompt"] for x in got] == ["send it", "b", "c", "a"]
    assert [bool(x.get("talk")) for x in got] == [True, False, False, False]
    assert got[0]["messages"] == top + [{"role": "user", "content": "send it"}]
    assert [x["prompt"] for x in jp.to_finish(log_rows, hist, top, 2, "memory")] == ["send it", "b"]


def test_a_step_done_twice_keeps_its_right_next_step():
    msgs = [{"role": "user", "content": "q"}, {"role": "assistant", "content": "CALL"},
            {"role": "tool", "content": "R"}]
    x = toolpractice.twice({"messages": msgs, "completion": "Done.", "kind": "done"})
    assert [m["content"] for m in x["messages"]] == ["q", "CALL", "R", "CALL", "R"]
    assert x["completion"] == "Done." and x["kind"] == "chat"
    assert toolpractice.twice({"messages": msgs[:1], "completion": "x"}) is None


def test_a_job_that_does_more_than_was_asked_is_no_lesson_and_its_words_follow_its_steps():
    assert jp.beyond("1 | set him as runaway\n2 | NONE", 2) and jp.beyond("2. | none", 2)
    assert not jp.beyond("1 | set him as runaway\n2 | NONE", 1)              # there is no step 2
    assert not jp.beyond("1 | x\n2 | tell Eli", 2) and not jp.beyond("NO", 2) and not jp.beyond("", 2)

    class Eager(Clerk):
        more = "2 | NONE"

        def _one(self, p):
            if p.startswith("How things are done") and "the words that ask for it" in p:
                assert "1. workers_update" in p and "workers_find" not in p.split("changed or sent")[1]
                return "1 | set him as runaway\n" + self.more
            if p.startswith("An assistant finished a job"):
                return "I set him as runaway and emailed Eli."
            return super()._one(p)
    head = {"messages": [{"role": "user", "content": "x"}], "specs": _office_tools(), "about": ""}
    args = ([("d", RULE)], head, RULE, "hermes", _templates())
    lessons, held, ends, rows = jp.build(Eager(), *args, n=1)
    assert not lessons and rows[0]["fate"] == "did more than was asked"
    fine = Eager()
    fine.more = "2 | tell Eli"
    lessons, held, ends, rows = jp.build(fine, *args, n=1)
    assert rows[0]["fate"] == "learned" and lessons[0]["completion"] == "I set him as runaway and emailed Eli."


@pytest.mark.parametrize("less, one_slip, kept", [(1, True, True), (2, True, False), (1, False, False)])
def test_one_job_less_than_the_base_model_does_not_cost_the_night(tmp_path, monkeypatch, less, one_slip, kept):
    asked = []
    monkeypatch.setattr(jp, "finish_score", lambda gen, items, *a, **k: (
        asked.append(1), 1 - less / len(items) if len(asked) > 1 else 1.0)[1])
    rep, _ = _a_night(tmp_path, run_check=6, one_slip=one_slip)
    assert rep["whole_jobs"]["held"] > 2 and rep["whole_jobs"]["candidates"][0]["kept"] is kept


@pytest.mark.parametrize("circles", [False, True])
def test_a_night_whose_agent_goes_round_in_circles_is_not_kept(tmp_path, monkeypatch, circles):
    """The night checks whole jobs, and teaches the way out of a repeated step under the real prompt."""
    asked = []
    monkeypatch.setattr(jp, "finish_score", lambda *a, **k: (
        asked.append(1), 0.5 if circles and len(asked) > 1 else 1.0)[1])      # the base model comes first
    rep, seen = _a_night(tmp_path, run_check=6, stuck_practice=6, end_real=4)
    main = seen["consolidated"]
    assert rep["whole_jobs"]["candidates"][0]["kept"] is (not circles) and rep["slept"] is (not circles)
    assert rep["whole_jobs"]["held"] > 0 and rep["whole_jobs"]["base"] == 1.0
    assert rep["consolidation"]["after_a_repeat"] > 0
    double = [e for e in main if len(e.get("messages") or []) > 4
              and e["messages"][-2:] == e["messages"][-4:-2]]
    assert double and any("THE WHOLE PROMPT" in e["messages"][0]["content"] for e in double)
