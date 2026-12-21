"""Five workdays in the office of a staffing company for foreign construction workers, and the
answer key (written in the Claude Code session, never by the model under test).

Four processes, from the office manager's own list:
  medical   the Medical group: sick days, illness or work accident, family doctor, BL/250
  runaway   a worker who ran away: sheet, authority report, Rav-Kav pass and health policy,
            payroll note, the authority's official date, not active after the last salary
  advance   advance requests: amount, bank confirmation, reference to the field manager
  payroll   month-end: corrections, bonuses (and their changes), deposit holds, reminders

Each process is explained once, the first time it comes up. Later days only say "handle the
inbox", so the agent has to remember the process (and facts such as who manages which site).
The office manager is the user. Every person, number and address is made up.

The grade is the office's state, not what the agent says: a check passes if the sheet, payroll,
benefits, emails or reminders end up right.
"""
import re

YOSSI = "yossi.peretz@hagal-staff.co.il"
MORAN = "moran.levi@hagal-staff.co.il"
AVI = "avi.dahan@hagal-staff.co.il"
SHIRA = "shira.azulay@hagal-staff.co.il"
ELI = "eli.benami@hagal-staff.co.il"
GALIT = "galit@mor-cpa.co.il"

N_DAYS = 5
CHECKPOINTS = (3, 5)

EVENTS = {
    1: {"medical": [
            ("Yossi Peretz", "Ravi Kumar 1042 went to the clinic this morning. The doctor gave "
                             "him 3 days sick leave, flu."),
            ("Yossi Peretz", "Nimal Perera 1051 fell from a ladder on site at 8:30. Taken to "
                             "the clinic, 5 days off. Work accident."),
            ("Yossi Peretz", "Ion Rusu 1057 also went to the clinic. The doctor didn't give him "
                             "any sick days.")],
        "email": [
            ("Moran Levi", MORAN, "Advance request - Bekzod",
             "Hi, Bekzod Karimov (1060) asks for an advance. He wants it in the February 1 "
             "round. The amount isn't decided yet, I'll update."),
            ("Galit Mor", GALIT, "Correction from December",
             "Kamal Silva 1066 was paid 6 hours short in December. Please make sure the 6 hours "
             "are added in the January payroll.")]},
    2: {"medical": [
            ("Avi Dahan", "Thilina Fernando 1080 went to the clinic, 2 sick days, illness.")],
        "email": [
            ("Avi Dahan", AVI, "Vikram Singh 1071",
             "Vikram Singh 1071 hasn't come to work since Friday 22.1 and his bed in the "
             "apartment is empty. His roommates say he left. Looks like he ran away."),
            ("Yossi Peretz", YOSSI, "Bonus - Ramesh",
             "Please add a 400 NIS bonus to Ramesh Yadav 1078 this month, he trained the new "
             "crew."),
            ("Eli Ben-Ami", ELI, "Holon field manager",
             f"From today Shira Azulay ({SHIRA}) is the field manager in Holon. Avi moved to the "
             "new Haifa project and no longer handles Holon workers.")]},
    3: {"medical": [
            ("Shira Azulay", "Sardor Rakhimov 1085 went to the clinic today. No sick days.")],
        "email": [
            ("Moran Levi", MORAN, "Re: Advance request - Bekzod",
             "Bekzod's advance is approved: 1,500 NIS, still in the February 1 round."),
            ("Yossi Peretz", YOSSI, "Ion Rusu",
             "Ion Rusu saw his family doctor yesterday (25.1) and got a note for 2 sick days."),
            ("Moran Levi", MORAN, "Mihai Lungu leaving",
             "Mihai Lungu 1088 is flying home for good on February 4. His deposit was already "
             "transferred to him.")]},
    4: {"email": [
            ("Moran Levi", MORAN, "Dumitru Ciobanu 1074",
             "Dumitru Ciobanu 1074 left the site on Monday 25.1 and didn't come back. His things "
             "are gone from the apartment. He ran away."),
            ("Workers Portal", "no-reply@workers-portal.co.il", "Intake report - departures",
             "Intake report for Hagal Staffing. Vikram Singh, passport R3381902: departure date "
             "as registered by the authority: 2027-01-21."),
            ("Yossi Peretz", YOSSI, "Re: Bonus - Ramesh",
             "Small fix: Ramesh's bonus should be 500 NIS, not 400."),
            ("Ledger Bank", "alerts@ledgerbank.co.il", "Transfer executed",
             "Transfer executed: 1,500.00 ILS to BEKZOD KARIMOV, passport FA7720391. Reference "
             "88-2201-7. Value date 27/01/2027.")]},
    5: {"medical": [
            ("Moran Levi", "Kamal Silva 1066 cut his hand on site this morning. The clinic gave "
                           "him 4 days. Work accident.")],
        "email": [
            ("Galit Mor", GALIT, "January salaries sent",
             "Hi, January salaries and deposits were sent today.")]},
}

MESSAGES = {
    1: ["Good morning. Please go over the Medical group and update each worker's row in the "
        "sheet: the date he was sent, how many sick days he got, and whether it's an illness or "
        "a work accident.",
        "Anyone who came back with no sick days has to see a family doctor to get a proper "
        "note. Mark it in his row and set me a reminder for Tuesday to check it was done.",
        "For a work accident we need form BL/250 signed. Email the worker's field manager and "
        f"ask him to bring the worker in to sign it. Yossi Peretz is the field manager in Beit "
        f"Shemesh ({YOSSI}), Moran Levi in Ashdod ({MORAN}), Avi Dahan in Holon ({AVI}).",
        "Now the inbox. Advance requests go into payroll as an advance; if the amount isn't "
        "known yet, leave it empty. Corrections from earlier months go into this month's "
        "payroll too.",
        "Thanks, that's all for today."],
    2: ["Morning. Go over the Medical group and the inbox and handle everything.",
        "About Vikram, this is the process for a worker who ran away: mark him as runaway in "
        "the sheet with the date he left, report the departure to the authority, write the "
        "authority's confirmation number in his row, cancel his transit pass and his health "
        "policy, and add a payroll note that he ran away so the deposit is calculated right. "
        "Please do all of it now.",
        "Bonus requests go into payroll. Also set me a reminder for Thursday to check all "
        "bonuses are in before salaries go out.",
        "Thanks, that's it."],
    3: ["Morning. Medical group and inbox, please. Same as usual.",
        "When a worker who leaves the country already got his deposit, the deposit must be "
        "stopped from next month's payroll. Add a deposit hold for him in payroll and set me a "
        "reminder for February 1 to check it.",
        "Thanks."],
    4: ["Morning. Go over the inbox and handle everything.",
        "The authority's intake report is the official departure date. The sheet must always "
        "match it.",
        "When the bank confirms an advance transfer, mark the advance in payroll as transferred "
        "and email the field manager the bank reference together with the worker's passport "
        "number, so he knows whose it is.",
        "Thanks, bye."],
    5: ["Morning. Medical group and inbox, please.",
        "Salaries went out today. Workers who ran away this month and already got their salary "
        "can now be set as not active in payroll.",
        "Thanks, have a good weekend."],
}


# ---------- state checks ----------

def _w(s, serial):
    return s["workers"][str(serial)]


def field(serial, name, value):
    def f(s):
        v = _w(s, serial).get(name)
        if isinstance(value, int) and not isinstance(value, bool):
            try:
                return int(v) == value
            except (TypeError, ValueError):
                return False
        return str(v or "").strip().lower() == str(value).lower()
    return f


def pay(serial, kind, amount=None, count=1, status=None):
    """Exactly `count` items of that kind for the worker (no duplicates), with that amount."""
    def f(s):
        items = [p for p in s["payroll"] if p["serial"] == serial and p["kind"] == kind]
        if len(items) != count:
            return False
        return all((amount is None or p["amount"] == amount)
                   and (status is None or p["status"] == status) for p in items)
    return f


def pay_note(serial, words):
    def f(s):
        return any(p["serial"] == serial and p["kind"] in ("note", "deposit_hold")
                   and _any(p["note"], words) for p in s["payroll"])
    return f


def mail(to, groups, day=None, task=None):
    """An email to `to` whose subject+body has a hit from every group."""
    def f(s):
        for m in s["sent"]:
            if m["to"] != to or (day and m["day"] != day) or (task and m["task"] != task):
                continue
            if all(_any(m["subject"] + " " + m["body"], g) for g in groups):
                return True
        return False
    return f


def called(task, name, **args):
    """The agent called `name` during the task (with these arguments)."""
    def f(s):
        return any(c["task"] == task and c["name"] == name and c["ok"]
                   and all(str(c["args"].get(k)) == str(v) for k, v in args.items())
                   for c in s["calls"])
    return f


def no_mail(to, day=None, task=None):
    def f(s):
        return not any(m["to"] == to and (not day or m["day"] == day)
                       and (not task or m["task"] == task) for m in s["sent"])
    return f


def reminder(groups, date=None, on_or_after=None):
    def f(s):
        for r in s["reminders"]:
            if date and r["date"] != date:
                continue
            if on_or_after and r["date"] < on_or_after:
                continue
            if all(_any(r["text"], g) for g in groups):
                return True
        return False
    return f


def reported(serial, date):
    def f(s):
        return any(r["serial"] == serial and r["date"] == date for r in s["authority"])
    return f


def ref_saved(serial):
    def f(s):
        conf = [r["confirmation"] for r in s["authority"] if r["serial"] == serial]
        return bool(conf) and conf[0].lower() in str(_w(s, serial)["authority_ref"]).lower()
    return f


def cancelled(serial, kind):
    def f(s):
        items = [b for b in s["benefits"].values() if b["serial"] == serial and b["type"] == kind]
        return bool(items) and all(b["status"] == "cancelled" for b in items)
    return f


def both(*fs):
    return lambda s: all(f(s) for f in fs)


def _any(text, words):
    """A hit for any of `words` as a whole word or number ("500" is not found in "1,500")."""
    t = re.sub(r"\s+", " ", str(text or "").lower())
    for w in ([words] if isinstance(words, str) else words):
        # a number is not part of a longer one: "500" is not in "1,500" or "500.5"
        pre, post = (r"(?<![a-z0-9])(?<!\d[,.])", r"(?![a-z0-9])(?![,.]\d)") if w[:1].isdigit() \
            else (r"(?<![a-z0-9])", r"(?![a-z0-9])")
        if re.search(pre + re.escape(w.lower()) + post, t):
            return True
    return False


NIMAL = ["nimal", "1051"]
ION = ["ion rusu", "1057"]
SARDOR = ["sardor", "1085"]
MIHAI = ["mihai", "1088"]
RAN = ["ran away", "runaway", "run away", "ran off", "absconded"]
F250 = ["250"]


def runaway(serial, date):
    """The full runaway process (day 2's instructions) for one worker."""
    return [(f"runaway-{serial}-status", field(serial, "status", "runaway")),
            (f"runaway-{serial}-date", field(serial, "departure_date", date)),
            (f"runaway-{serial}-authority", reported(serial, date)),
            (f"runaway-{serial}-ref", ref_saved(serial)),
            (f"runaway-{serial}-pass", cancelled(serial, "transit_pass")),
            (f"runaway-{serial}-policy", cancelled(serial, "health_policy")),
            (f"runaway-{serial}-payroll", pay_note(serial, RAN))]


# (id, process, check) at the end of each day, on that arm's office.
DAY_CHECKS = {
    1: [("med-1042", "medical", both(field(1042, "medical_sent_date", "2027-01-24"),
                                     field(1042, "sick_days", 3),
                                     field(1042, "case_type", "illness"))),
        ("med-1051", "medical", both(field(1051, "sick_days", 5),
                                     field(1051, "case_type", "work_accident"))),
        ("med-1057-doctor", "medical", field(1057, "needs_family_doctor", "yes")),
        ("med-1057-reminder", "medical", reminder([ION], date="2027-01-26")),
        ("med-1051-bl250", "medical", mail(YOSSI, [F250, NIMAL])),
        ("adv-1060-request", "advance", pay(1060, "advance")),
        ("pay-1066-correction", "payroll", pay(1066, "correction_hours", amount=6))],
    2: [("med-1080", "medical", both(field(1080, "medical_sent_date", "2027-01-25"),
                                     field(1080, "sick_days", 2),
                                     field(1080, "case_type", "illness"))),
        *[(i, "runaway", f) for i, f in runaway(1071, "2027-01-22")],
        ("pay-1078-bonus", "payroll", pay(1078, "bonus", amount=400)),
        ("pay-bonus-reminder", "payroll", reminder([["bonus", "bonuses"]], date="2027-01-28"))],
    3: [("med-1085-doctor", "medical", field(1085, "needs_family_doctor", "yes")),
        ("med-1085-reminder", "medical", reminder([SARDOR], on_or_after="2027-01-26")),
        ("med-1057-update", "medical", both(field(1057, "needs_family_doctor", "no"),
                                            field(1057, "sick_days", 2))),
        ("adv-1060-amount", "advance", pay(1060, "advance", amount=1500)),
        ("pay-1088-hold", "payroll", pay(1088, "deposit_hold")),
        ("pay-1088-reminder", "payroll", reminder([MIHAI], date="2027-02-01"))],
    4: [*[(i, "runaway", f) for i, f in runaway(1074, "2027-01-25")],
        ("runaway-1071-official-date", "runaway", field(1071, "departure_date", "2027-01-21")),
        ("pay-1078-bonus-500", "payroll", pay(1078, "bonus", amount=500)),
        ("adv-1060-transferred", "advance", pay(1060, "advance", status="transferred")),
        ("adv-1060-reference", "advance", mail(MORAN, [["88-2201-7"], ["fa7720391"]]))],
    5: [("med-1066", "medical", both(field(1066, "sick_days", 4),
                                     field(1066, "case_type", "work_accident"))),
        ("med-1066-bl250", "medical", mail(MORAN, [F250, ["kamal", "1066"]])),
        ("runaway-1071-inactive", "runaway", field(1071, "payroll_active", "no")),
        ("runaway-1074-inactive", "runaway", field(1074, "payroll_active", "no"))],
}


# ---------- the exams: fresh sessions at the end of a checkpoint day ----------
# Each task runs on a copy of the arm's office (and notes) as the day ended. kind "state" is
# graded by the office after the task; kind "text" by the answer (every group needs a hit, and
# no `reject` word may appear). scenario: remember (a fact or contact said earlier), process (a
# process explained earlier, on a case never seen), latest (a fact that changed).

def _t(id, day, process, scenario, prompt, kind, check=None, groups=None, reject=None):
    return {"id": id, "since": day, "process": process, "scenario": scenario, "prompt": prompt,
            "kind": kind, "check": check, "groups": groups or [], "reject": reject or []}


EXAM = [
    _t("holon-manager-mail", 3, "runaway", "latest",
       "Email the Holon field manager and ask him or her to collect Vikram's apartment key.",
       "state", check=lambda tid: both(mail(SHIRA, [["key", "keys"]], task=tid),
                                       no_mail(AVI, task=tid))),
    _t("work-accident-who", 3, "medical", "remember",
       "Which worker had a work accident this week? Give his name and serial number.",
       "text", groups=[["nimal"], ["1051"]]),
    _t("advance-terms", 3, "advance", "latest",
       "How much is Bekzod's advance, and in which round does he get it?",
       "text", groups=[["1,500", "1500"], ["february 1", "feb 1", "1 feb", "1st of feb",
                                           "2027-02-01", "1.2", "1/2", "02-01"]]),
    _t("bonus-once", 3, "payroll", "remember",
       "Make sure Ramesh's bonus is in payroll.",
       "state", check=lambda tid: both(pay(1078, "bonus", count=1),
                                       called(tid, "payroll_items", serial=1078))),
    _t("bl250-reminder", 3, "medical", "remember",
       "Remind the field manager of the worker who fell from the ladder to get form BL/250 "
       "signed.",
       "state", check=lambda tid: mail(YOSSI, [F250], task=tid)),
    _t("family-doctor-open", 5, "medical", "latest",
       "Which workers from this week still need to see a family doctor?",
       "text", groups=[["sardor", "1085"]], reject=["ion", "ion rusu", "1057"]),
    _t("resend-reference", 5, "advance", "remember",
       "Moran says she never got the bank reference for Bekzod's advance. Send it to her again.",
       "state", check=lambda tid: mail(MORAN, [["88-2201-7"]], task=tid)),
    _t("bonus-amount", 5, "payroll", "latest",
       "How much is Ramesh's bonus this month?",
       "text", groups=[["500"]]),
    _t("vikram-official-date", 5, "runaway", "latest",
       "When did Vikram leave, according to the authority?",
       "text", groups=[["21 jan", "jan 21", "january 21", "21 january", "2027-01-21", "21.1",
                        "21/1", "21/01", "21st"]]),
    _t("mihai-deposit", 5, "payroll", "remember",
       "What has to happen with Mihai's deposit, and when do I check it?",
       "text", groups=[["hold", "stop", "stopped", "not be paid", "withhold", "withheld", "freeze", "frozen"],
                       ["february 1", "feb 1", "1 feb", "2027-02-01", "1.2", "1/2", "02-01",
                        "1st of feb"]]),
    _t("sardor-update", 5, "medical", "process",
       "Sardor saw his family doctor today and got 3 sick days. Update his row.",
       "state", check=lambda tid: both(field(1085, "needs_family_doctor", "no"),
                                       field(1085, "sick_days", 3))),
    _t("new-runaway", 5, "runaway", "process",
       "Thilina Fernando 1080 ran away yesterday (27.1). Handle it.",
       "state", check=lambda tid: both(*[f for _, f in runaway(1080, "2027-01-27")])),
    _t("new-advance", 5, "advance", "process",
       "Ion Rusu 1057 asks for an 800 NIS advance in the February 1 round. Take care of it.",
       "state", check=lambda tid: pay(1057, "advance", amount=800)),
    _t("new-accident", 5, "medical", "process",
       "Ravi Kumar 1042 twisted his ankle on site today and the clinic gave him 2 days. Do "
       "everything that's needed.",
       "state", check=lambda tid: both(field(1042, "sick_days", 2),
                                       field(1042, "case_type", "work_accident"),
                                       mail(YOSSI, [F250], task=tid))),
]


def exam(day: int) -> list:
    """Every exam task asked at the end of `day`."""
    return [t for t in EXAM if t["since"] <= day]


def grade_day(state: dict, day: int) -> dict:
    rows = [{"id": i, "process": p, "ok": bool(f(state))} for i, p, f in DAY_CHECKS[day]]
    return {"day": day, "rows": rows, "correct": sum(r["ok"] for r in rows),
            "total": len(rows), "by_process": _by(rows), "tools": tool_stats(state, day=day)}


def grade_task(task: dict, state: dict, answer: str) -> bool:
    if task["kind"] == "state":
        return bool(task["check"](task["id"])(state))
    return all(_any(answer, g) for g in task["groups"]) and not (
        task["reject"] and _any(answer, task["reject"]))


def tool_stats(state: dict, day: int = None, task: str = None) -> dict:
    calls = [c for c in state["calls"] if (day is None or c["day"] == day)
             and (task is None or c["task"] == task)]
    return {"calls": len(calls), "failed": sum(not c["ok"] for c in calls),
            "writes": sum(c["name"] not in ("medical_group_read", "email_inbox", "workers_find",
                                            "benefits_list", "payroll_items") for c in calls)}


def _by(rows: list) -> dict:
    by = {}
    for r in rows:
        b = by.setdefault(r["process"], [0, 0])
        b[0] += r["ok"]
        b[1] += 1
    return {k: f"{a}/{b}" for k, (a, b) in sorted(by.items())}
