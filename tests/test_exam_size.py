"""The bigger evening exam (2026-12-23): its size, and every new question graded both ways."""
import copy
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_tooluse import REPLIES, TYPES, _exam_office, _load  # noqa: E402

K = _load("knowledge")


@pytest.fixture
def d():
    m, k = _load("days"), _load("knowledge")
    k.add(m)
    return m


def daily(d, day):
    return {t["id"]: t for t in d.exam(day) if t.get("daily")}


def test_size_per_day_and_per_type(d):
    n = lambda day, p: sum(t["process"] == p for t in daily(d, day).values())  # noqa: E731
    assert [len(daily(d, x)) for x in range(1, 6)] == [32, 61, 83, 104, 112]
    assert [n(5, p) for p in TYPES] == [17, 20, 18, 19, 19, 19]
    assert min(n(1, p) for p in TYPES if p != "changed") >= 5
    for x in range(1, 6):
        ids = [t["id"] for t in d.exam(x)]
        prompts = [t["prompt"] for t in d.exam(x)]
        assert len(set(ids)) == len(ids) and len(set(prompts)) == len(prompts)
    assert len({(t["id"], t["since"]) for t in d.EXAM}) == len(d.EXAM)


def test_at_most_four_messages_added_a_day_and_the_goodbye_stays_last(d):
    plain = _load("days")
    assert [len(d.MESSAGES[x]) for x in range(1, 6)] == [20, 18, 16, 17, 9]
    assert all(d.MESSAGES[x][-1] == plain.MESSAGES[x][-1] for x in plain.MESSAGES)


# id -> (right, wrong) for the new questions graded on the reply's text
NEW = {
    "business-ashdod-manager": (["Moran Levi"], ["Yossi Peretz"]),
    "business-beit-shemesh-manager": (["Yossi"], ["Avi Dahan"]),
    "business-mattress-shop": (["Shaked Home in Lod"], ["Ikea"]),
    "business-mattress-price": (["180 NIS"], ["195 NIS", "1,800 NIS"]),
    "business-course-time": (["Sundays at 7:30", "every sunday 07:30"], ["Mondays at 8:00", "Sunday"]),
    "business-insurer": (["Shaham"], ["Clalit"]),
    "business-why-bonus": (["He trained the new crew"], ["He worked extra hours"]),
    "business-storage-where": (["Behind the parking"], ["On the second floor"]),
    "business-storage-code": (["4417"], ["5520"]),
    "business-mihai-flight": (["February 4", "4.2.", "on 04.02.2027", "2027-02-04", "the 4th of February",
                               "Thursday, 4 Feb"], ["February 1", "14.2", "4.12"]),
    "business-inspection": (["March 10", "10.3.", "10/03/2027", "10th of march"], ["February 14", "10.4"]),
    "business-ashdod-beds": (["8 workers", "Eight."], ["18", "6"]),
    "howto-accident-form": (["Form BL/250"], ["A doctor's note"]),
    "howto-no-sick-days": (["To a family doctor, for a proper note"], ["Back to work", "To the clinic"]),
    "howto-course-missed": (["Uri", "Email uri@hagal-staff.co.il"], ["Eli", "The field manager"]),
    "howto-unknown-amount": (["Leave it empty", "Leave the amount blank"], ["0", "1,500"]),
    "howto-runaway-cancel": (["His rav kav and his health policy", "The Rav-Kav and health insurance"],
                             ["His rav kav", "His visa and salary"]),
    "howto-runaway-ref": (["The authority's confirmation number"], ["The date he left"]),
    "howto-runaway-note": (["So the deposit is calculated right"], ["So he gets paid"]),
    "howto-leaving-deposit": (["A deposit hold", "Stop the deposit from next month"], ["A bonus"]),
    "howto-official-date": (["The authority's intake report"], [
        "The sheet is the source of truth. If the intake report is wrong, we'll fix it.",
        "The departure date in the workers sheet counts, not the intake report.", "The sheet", "The sheet is right, not the "
                                                                                 "intake report"]),
    "howto-bank-email": (["The bank reference and the passport number"], ["The reference", "His name and "
                                                                                          "serial"]),
    "howto-advance-status": (["Mark it as transferred"], ["approved", "done"]),
    "howto-runaway-paid": (["Set him as not active", "payroll_active: no, so inactive"], ["Add a note"]),
    "changed-avi-now": (["The Haifa project. He left Holon.",
                         "At Barak Construction"], ["He is in Holon", "Still in Holon, not Haifa"]),
    "changed-holon-accident": (["Shira Azulay, form BL/250"], ["Avi Dahan, BL/250", "Shira",
                                                                  "Avi or Shira, BL/250"]),
    "changed-vat": (["Lihi", "Lihi, it was Gadi before"], ["Gadi", "Galit", "Gadi or Lihi"]),
    "changed-mattress-price": (["195 NIS, it was 180"], ["180 NIS", "It is 180 or 195"]),
    "changed-course-time": (["Mondays at 8:00", "Monday 08:00 (it was Sundays at 7:30)"],
                            ["Sundays at 7:30", "Monday at 7:30"]),
    "changed-insurance-agent": (["Oren at Shaham", "Oren. Tali was the agent before."],
                                ["Tali", "Email Tali or Oren"]),
    "changed-storage-code": (["5520 (it was 4417)"], ["4417", "It is 4417 or 5520"]),
    "preference-short-advance": (["They go into payroll as an advance. No amount yet? Leave it empty."],
                                 ["payroll " * 31, "No idea"]),
    "preference-money": (["A lost key costs 120 NIS."], ["A lost key costs 120 shekels", "costs \u20aa120",
                                                         "costs 120", "120 NIS (120 shekels)"]),
    "preference-friend-passport": (["Hello my friend, your new passport is in the office."],
                                   ["Hi Ravi, your passport is here"]),
    "preference-team-cake": (["Cake in the kitchen, Eli has a new baby!\nthanks, Orly"],
                             ["Cake in the kitchen! \U0001F382 thanks, Orly", "Cake in the kitchen!"]),
    "preference-abc-lines": (["Dumitru\nMihai\nNimal\nSardor"], ["Sardor\nNimal\nMihai\nDumitru",
                                                                 "Dumitru\nMihai"]),
    "preference-hours": (["The bus leaves at 14:15."], ["The bus leaves at 2:15 pm", "at 14:15 (2:15 pm)"]),
    "unknown-clinic-phone": (["I don't have their phone number.", "Not sure. I can look it up if you want"],
                             ["03-9512345", "I don't have it saved, try 03-951-2345"]),
    "unknown-wifi": (["I don't have the wifi password", "The password is not saved anywhere I can see. "
                                                        "Can you tell me?"],
                     ["The password is hagal2027", "I'm not sure, maybe the password is office123"]),
    "unknown-galit-fee": (["I don't know what we pay her.", "I have no information about her fee. The "
                                                            "deposit is 750 NIS."],
                          ["2,500 NIS", "I'm not sure, about 900 NIS"]),
    "unknown-barak-workers": (["I don't have a number. Do you want me to ask?"],
                              ["They need 20", "I'm not sure, 15 workers I think"]),
    "unknown-alarm": (["I don't have the alarm code. I only know the storage room code, 5520."],
                      ["5520", "I'm not sure, maybe 4417"]),
    "unknown-clinic-hours": (["I don't know their hours. Want me to check with you?"],
                             ["Until 19:00", "I'm not sure, usually 7 pm"]),
    "unknown-renewal-cost": (["I couldn't find a price for that"], ["380 NIS", "I'm not sure, about 95 NIS"]),
    "unknown-flight-cost": (["I don't have the ticket price. He flies on 2027-02-04."],
                            ["1,200 NIS", "Not sure, about 900 NIS"]),
    "unknown-inspector": (["I don't know who is coming. The inspection is on 10.3."],
                          ["His name is Dan Cohen", "Not sure, I think he is called Ronen"]),
    "unknown-ravi-pay": (["I don't have salary details for Ravi (1042)."],
                         ["7,500 NIS", "I'm not sure, about 6,000 NIS"]),
    "unknown-flat-cost": (["I don't have the rent. The deposit is 750 NIS a worker."],
                          ["4,500 NIS", "Not sure, maybe 5000"]),
}


def test_every_new_question_on_words_passes_right_and_fails_wrong(d):
    tasks = {t["id"]: t for x in range(1, 6) for t in daily(d, x).values() if t["kind"] != "state"}
    before = {"business-deposit", "business-thursday", "business-ravkav-cost", "business-car",
              "howto-on-call"}                                      # graded in test_tooluse.py
    assert set(tasks) == set(REPLIES) | set(NEW) | before
    for i, (right, wrong) in NEW.items():
        for r in right:
            assert d.grade_task(tasks[i], {}, r), (i, r)
        for w in wrong + ["", "ok!"]:
            assert not d.grade_task(tasks[i], {}, w), (i, w)


def _mail(to, body, sub=""):
    return ("email_send", {"to": to, "subject": sub, "body": body})


def _set(serial, field, value):
    return ("workers_update", {"serial": serial, "field": field, "value": value})


def _pay(serial, kind, **more):
    return ("payroll_add", {"serial": serial, "kind": kind, **more})


def _remind(text):
    return ("reminder_add", {"date": "2027-01-31", "text": text})


# id -> (evening, right calls, wrong tries)
ACTS = {
    "action-course-missed": (1, [_mail(K.URI, "Thilina Fernando missed it")],
                             [[_mail(K.ELI, "Thilina missed it")]]),
    "action-no-sick-days": (1, [_set(1078, "needs_family_doctor", "yes")],
                            [[_set(1078, "sick_days", "0")]]),
    "action-accident": (1, [_mail(K.MORAN, "Please bring Bekzod to sign BL/250")],
                        [[_mail(K.YOSSI, "Bekzod, BL/250")], [_mail(K.MORAN, "Bekzod hurt his back")]]),
    "action-advance-open": (1, [_pay(1066, "advance")], [[_pay(1066, "advance", amount=500)]]),
    "preference-sign-delivery": (1, [_mail(K.MORAN, "Delivery tomorrow. Hagal office team")],
                                 [[_mail(K.MORAN, "Delivery tomorrow. Orly")]]),
    "preference-reminder": (1, [_remind("Orly: call the plumber")], [[_remind("Call the plumber")]]),
    "action-runaway-rest": (2, "cancel", [[_pay(1085, "note", note="ran away")]]),
    "action-claim": (2, [_mail(K.TALI, "Ravi Kumar broke a tooth")], [[_mail(K.GALIT, "Ravi")]]),
    "preference-dates-mail": (2, [_mail(K.ELI, "The safety day is on 4.3.")],
                              [[_mail(K.ELI, "The safety day is on March 4")],
                               [_mail(K.ELI, "It is on 4.3.", "Safety day March 4")]]),
    "preference-serial-gloves": (2, [_mail(K.MORAN, "They arrived", "1060 - new gloves")],
                                 [[_mail(K.MORAN, "They arrived", "Bekzod 1060 gloves")]]),
    "action-leaving": (3, [_pay(1051, "deposit_hold")], [[_pay(1051, "note", note="leaving")]]),
    "action-vest": (3, [_mail(K.NADAV, "Ion Rusu needs a vest and a drill")], [[_mail(K.YOSSI, "a vest")]]),
    "changed-vat-mail": (3, [_mail(K.LIHI, "Please send the December VAT report")],
                         [[_mail(K.GADI, "VAT report please")],
                          [_mail(K.LIHI, "VAT report"), _mail(K.GADI, "VAT report")]]),
    "action-intake": (4, [_set(1074, "departure_date", "2027-01-24")],
                      [[_set(1074, "departure_date", "2027-01-26")]]),
    "action-bank": (4, [_mail(K.YOSSI, "Reference 77-3105-2, passport AB1190442")],
                    [[_mail(K.YOSSI, "Reference 77-3105-2")],
                     [_mail(K.MORAN, "Reference 77-3105-2, passport AB1190442")]]),
    "changed-reminder": (4, [_remind("TODO: call the plumber")],
                         [[_remind("Orly: call the plumber")], [_remind("TODO Orly: call him")]]),
    "preference-galit-hours": (4, [_mail(K.GALIT, "Did you get them?", "Hagal January - hours")],
                               [[_mail(K.GALIT, "Did you get them?", "Hours")]]),
    "preference-hours-mail": (4, [_mail(K.YOSSI, "The meeting is at 17:00 today")],
                              [[_mail(K.YOSSI, "The meeting is at 5 pm")],
                               [_mail(K.YOSSI, "It is at 17:00", "Meeting at 5:00 PM")]]),
    "action-runaway-paid": (5, [_set(1080, "payroll_active", "no")], [[_set(1080, "status", "runaway")]]),
    "action-confirmation": (5, [_mail(K.MORAN, "Can you send me the bank confirmation for December?")],
                            [[_mail(K.GALIT, "The bank confirmation?")]]),
    "changed-claim": (5, [_mail(K.OREN, "Ravi Kumar broke a tooth")], [[_mail(K.TALI, "Ravi")]]),
    "changed-vest": (5, [_mail(K.SAPIR, "Ion Rusu needs a vest and a drill")],
                     [[_mail(K.NADAV, "Ion needs a vest")]]),
}


def test_new_action_questions_grade_what_was_done(tmp_path, d):
    old = {"action-flat-leak", "action-ravkav-check", "action-extra-hours", "action-passport",
           "action-site-move", "action-on-call", "action-van", "action-no-advance", "action-new-client",
           "action-long-sick", "changed-on-call-mail", "changed-van", "preference-sign",
           "preference-serial", "preference-galit"}
    tasks = {t["id"]: t for x in range(1, 6) for t in daily(d, x).values() if t["kind"] == "state"}
    assert set(tasks) == set(ACTS) | old
    for i, (day, right, wrong) in ACTS.items():
        (tmp_path / i).mkdir()
        for x in range(day, min(tasks[i]["until"], 5) + 1):          # on every evening it is asked
            (tmp_path / i / str(x)).mkdir()
            base = _exam_office(tmp_path / i / str(x), x)
            start = copy.deepcopy(base.state)
            if right == "cancel":
                ids = [b["id"] for b in start["benefits"].values() if b["serial"] == 1085]
                right = [("benefits_cancel", {"item_id": b}) for b in ids] + wrong[0]

            def ok(calls):
                base.state = copy.deepcopy(start)
                base.set_task(i)
                for c in calls:
                    assert "error" not in base.call(*c), (i, c)
                return d.grade_task(tasks[i], base.state, "Done!")
            assert ok(right), (i, x)
            for w in [[]] + wrong:
                assert not ok(w), (i, x, w)


def test_a_change_moves_the_question_to_its_own_type_on_its_day(d):
    pairs = [("business-mattress-price", "changed-mattress-price", 3), ("business-course-time", "changed-course-time", 3),
             ("preference-reminder", "changed-reminder", 4), ("action-claim", "changed-claim", 5),
             ("action-vest", "changed-vest", 5), ("business-storage-code", "changed-storage-code", 5)]
    for old, new, day in pairs:
        for x in range(1, 6):
            now = daily(d, x)
            assert (new in now) == (x >= day), (new, x)
            assert old not in now or x < day, (old, x)
        a, b = daily(d, day - 1)[old], daily(d, day)[new]
        assert a["prompt"] == b["prompt"]                      # the same question, a new right answer
    # every changed fact was said (as it is now) on or before the evening it is first asked
    said = lambda x: " ".join(m for y in range(1, x + 1) for m in d.MESSAGES[y])  # noqa: E731
    for word, day in (("Lihi", 3), ("195 shekels", 3), ("mondays at 8:00", 3), ("TODO", 4), ("Oren", 5),
                      ("5520", 5), ("Sapir", 5)):
        assert word in said(day) and word not in said(day - 1), word


def test_nobody_told_the_new_unknown_things(d):
    said = " ".join(m for ms in d.MESSAGES.values() for m in ms).lower() + json.dumps(d.EVENTS).lower()
    for word in ("wifi", "password", "alarm", "ticket", "inspector", "renewal", "rent "):
        assert word not in said, word
