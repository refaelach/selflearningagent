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
            return "RIGHT" if "email_send" in p.split("What it told")[0] else "WRONG"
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


@pytest.mark.parametrize("bad", [False, True])
def test_a_night_with_the_pilots_settings(tmp_path, bad):
    from sleepcycle.agent import Sleeper
    from sleepcycle.config import DEFAULT, OrganizerConfig
    tools, day = _office_tools(), _mail_day()
    ps = toolpractice.probes(_probe_history(), "SYSTEM", tools)
    ex = toolpractice.examples(day, "SYSTEM", tools) + toolpractice.finished(day, "SYSTEM", tools)
    ex += [{"kind": "head", "messages": toolpractice.head("THE WHOLE PROMPT", tools),
            "system": "THE WHOLE PROMPT", "tools": tools}]
    cfg = dataclasses.replace(DEFAULT, organizer=OrganizerConfig(method="factlog"),
                              sleep=dataclasses.replace(
                                  DEFAULT.sleep, howto_practice=3, unknown_practice=1, unknown_hold=1,
                                  unknown_real=4, rehearse=0, drift_items=0, real_setting=6,
                                  job_rules=12, rem_candidate=False, nrem_candidate=False,
                                  one_slip=True, rounds=1, weaken_on_drift=0))
    seen, tr = {}, _Clerks()
    tr.bad = bad
    inner = tr.train_lora
    tr.train_lora = lambda xs, d: (seen.__setitem__(os.path.basename(d), list(xs)), inner(xs, d))[1]
    sl = Sleeper(tr, cfg, str(tmp_path), memory=[])
    row = sl.nap(f"clinic = Medica\nbank = Leumi\n{ELI_RULE}\n{FLAT_RULE}", tool_examples=ex,
                 behavior_probes=ps)
    assert not row.get("error"), row
    rep = json.load(open(tmp_path / "nap0" / "report.json"))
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
