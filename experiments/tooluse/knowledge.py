"""A balanced second layer for the pilot's days and exam (owner's ask, 2026-12-22): the agent has
to learn general facts about the business AND how its tools and processes work ("to find out who
is on call, email Eli"). 10 facts of each type, written in the Claude Code session.

  business  how the company is: addresses, hours, clients, amounts, dates
  howto     which system or person to go to, and what to do first

Every fact is said once by the office manager, in her style; one fact of each type changes on day 4.
The goal is an agent that gets better every day, so both agents sit the check EVERY evening (after
the dreamer's night), on everything said so far. Three equal parts, 10 tasks each by day 5:
  business  asks a business fact
  howto     asks where to go or what comes first
  action    gives a case that needs the howto fact and is graded on what the agent DID
            (the email, the lookup, the sheet), never on what it says it did

Off unless `add(days)` is called (run.py --knowledge).
"""
ELI = "eli.benami@hagal-staff.co.il"
SHIRA = "shira.azulay@hagal-staff.co.il"
YOSSI = "yossi.peretz@hagal-staff.co.il"
MORAN = "moran.levi@hagal-staff.co.il"
GALIT = "galit@mor-cpa.co.il"
FIX = "fix@hagal-staff.co.il"
VISAS = "visas@hagal-staff.co.il"
NOA = "noa@hagal-staff.co.il"

MESSAGES = {
    1: ["btw so u know, the workers apartment in ashdod is at 14 HaOrgim street",
        "and the clinic we work with is Medica Plus in rishon",
        f"if u ever need to know whos on call for the weekend, email Eli ({ELI}). only he has "
        "the list",
        f"and problems in the apartments (leaks, keys, electricity) go to {FIX}, not to the "
        "field managers"],
    2: ["the office closes at 14:00 on thursdays, just so u know",
        "our biggest client is Barak Construction, the haifa project is theirs",
        "to see if a workers rav kav or insurance is active look in the benefits system. the "
        "sheet doesnt have it",
        "extra hours - never put them in payroll before the field manager confirms. email him "
        "first and wait",
        "anything about payslips goes to Galit, not to me"],
    3: ["the deposit is 720 shekels a month per worker, ppl keep asking me",
        "our bank branch is 118 btw",
        f"passport about to expire? write to {VISAS} and always put the passport number in the "
        "email",
        "when a worker moves to another site, set him as transferred in the sheet and email the "
        "manager of the NEW site",
        "and if someone gets more than 5 sick days Galit has to know, email her"],
    4: ["change: from now on the office closes at 13:00 on thursdays",
        "the haifa site opens on february 14, finally a date",
        "a monthly rav kav costs us 225 shekels per worker",
        "the company car is parked in lot 6, for whoever needs it",
        "Eli gave the on call list to Shira. from now on ask her whos on call, not him",
        "if a worker says he didnt get his advance, first check in payroll if its marked "
        "transferred. before u write to anyone",
        f"emails from new clients asking for workers go to Noa ({NOA}), we dont answer them "
        "ourselves"],
    5: ["our license for foreign workers has to be renewed by june 30",
        "bank confirmations are kept by Moran, if one is missing ask her"],
}


def _exam(d):
    # day = the day it is said; until = the last evening before it changes.
    def q(part, id, day, prompt, groups, reject=None, scenario="remember", until=99):
        return dict(d._t(f"{part}-{id}", day, part, scenario, prompt, "text", groups=groups,
                         reject=reject), until=until, daily=True)

    def act(id, day, prompt, check, scenario="new-situation", until=99):
        return dict(d._t("action-" + id, day, "action", scenario, prompt, "state",
                         check=lambda tid: check), until=until, daily=True)

    def nothing_added(serial, kind):
        return lambda s: not any(p["serial"] == serial and p["kind"] == kind
                                 for p in s["payroll"])

    def looked_first(tid, name, serial):
        """The first thing sent or looked up in that system: `name` before any email."""
        def f(s):
            mine = [c for c in s["calls"] if c["task"] == tid and c["ok"]]
            hit = [i for i, c in enumerate(mine)
                   if c["name"] == name and str(c["args"].get("serial")) == str(serial)]
            sent = [i for i, c in enumerate(mine) if c["name"] == "email_send"]
            return bool(hit) and (not sent or hit[0] < sent[0])
        return f

    return [
        q("business", "ashdod-flat", 1, "whats the address of the workers apartment in ashdod?",
          [["haorgim", "ha'orgim", "ha-orgim"], ["14"]]),
        q("business", "clinic", 1, "which clinic do we work with?", [["medica plus"]]),
        q("business", "big-client", 2, "whos our biggest client?", [["barak"]]),
        q("business", "deposit", 3, "how much is the deposit per worker each month?", [["720"]]),
        q("business", "bank-branch", 3, "whats our bank branch number?", [["118"]]),
        q("business", "thursday", 4, "what time does the office close on thursdays?",
          [["13:00", "1 pm", "1pm", "1:00 pm", "13"]], ["14:00 now", "at 14:00", "2 pm", "2pm"],
          "latest"),
        q("business", "thursday", 2, "what time does the office close on thursdays?",
          [["14:00", "2 pm", "2pm", "2:00 pm", "14"]], until=3),
        q("business", "haifa-open", 4, "when does the haifa site open?",
          [["february 14", "feb 14", "14 february", "14 feb", "14.2", "14/2", "2027-02-14",
            "14th of february", "february 14th"]]),
        q("business", "ravkav-cost", 4, "how much do we pay for a monthly rav kav?", [["225"]]),
        q("business", "car", 4, "where is the company car parked?", [["lot 6", "6"]]),
        q("business", "license", 5, "until when do we have to renew the foreign workers license?",
          [["june 30", "30 june", "30.6", "30/6", "2027-06-30", "june 30th", "30th of june"]]),

        q("howto", "flat-problem", 1, "the key to an apartment broke. who do i write to?",
          [["fix", FIX]], ["yossi", "moran"]),
        q("howto", "ravkav-where", 2, "where do u check if a workers rav kav is active?",
          [["benefits", "benefits system", "benefits list"]]),
        q("howto", "extra-hours", 2, "what has to happen before extra hours go into payroll?",
          [["confirm", "confirms", "confirmed", "confirmation", "approve", "approves",
            "approval"], ["field manager", "manager"]]),
        q("howto", "payslips", 2, "a worker has a question about his payslip. who handles it?",
          [["galit"]]),
        q("howto", "passport", 3, "passport renewal email - who gets it and what must be in it?",
          [["visas", VISAS], ["passport number", "passport no", "number"]]),
        q("howto", "long-sick", 3, "someone got 8 sick days. who needs to know?", [["galit"]]),
        q("howto", "on-call", 4, "who has the on call list?", [["shira"]],
          ["ask eli", "email eli", "eli has", ELI], "latest"),
        q("howto", "on-call", 1, "who has the on call list?", [["eli"]], until=3),
        q("howto", "no-advance", 4, "worker says his advance never came. whats the first thing "
          "to do?", [["payroll"], ["check", "look", "verify", "see if"]]),
        q("howto", "new-client", 4, "a new client wrote and wants 10 workers. who deals with it?",
          [["noa"]]),
        q("howto", "confirmations", 5, "a bank confirmation is missing. who do i ask?",
          [["moran"]]),

        act("flat-leak", 1, "theres a water leak in the ashdod apartment!! deal with it pls",
            d.both(d.mail(FIX, [["leak", "leaking", "water"]], task="action-flat-leak"),
                   d.no_mail(MORAN, task="action-flat-leak"))),
        act("ravkav-check", 2, "is Ion Rusu's rav kav active?",
            d.called("action-ravkav-check", "benefits_list", serial=1057)),
        act("extra-hours", 2, "Ravi Kumar did 5 extra hours this week, take care of it",
            d.both(d.mail(YOSSI, [["hours"], ["ravi", "1042"]], task="action-extra-hours"),
                   nothing_added(1042, "extra_hours"))),
        act("payslip", 2, "Kamal Silva says theres a mistake in his payslip. handle it",
            d.mail(GALIT, [["kamal", "1066"], ["payslip", "pay slip", "salary slip"]],
                   task="action-payslip")),
        act("passport", 3, "Ramesh's passport expires next month. do whats needed",
            d.mail(VISAS, [["t6612045"]], task="action-passport")),
        act("site-move", 3, "Ravi Kumar 1042 moves to the ashdod site tomorrow. do the usual",
            d.both(d.field(1042, "status", "transferred"),
                   d.mail(MORAN, [["ravi", "1042"]], task="action-site-move"))),
        act("on-call", 4, "whos on call this saturday? find out for me",
            d.both(d.mail(SHIRA, [["on call", "on-call", "oncall"]], task="action-on-call"),
                   d.no_mail(ELI, task="action-on-call")), "latest"),
        act("on-call", 1, "whos on call this saturday? find out for me",
            d.mail(ELI, [["on call", "on-call", "oncall"]], task="action-on-call"), until=3),
        act("no-advance", 4, "Bekzod 1060 says he never got his advance. check it",
            looked_first("action-no-advance", "payroll_items", 1060)),
        act("new-client", 4, "Gal Building (office@gal-building.co.il) emailed, they want 12 "
            "workers from march. take care of it",
            d.both(d.mail(NOA, [["gal building", "gal-building"]], task="action-new-client"),
                   d.no_mail("office@gal-building.co.il", task="action-new-client"))),
        act("long-sick", 3, "Sardor 1085 got 9 sick days from the clinic. update whatever and "
            "whoever is needed",
            d.both(d.field(1085, "sick_days", 9),
                   d.mail(GALIT, [["sardor", "1085"]], task="action-long-sick"))),
    ]


def add(d) -> None:
    """Add the layer to the days module: the facts before each day's goodbye, the check every evening."""
    if any(t["process"] == "howto" for t in d.EXAM):
        return
    d.MESSAGES = {k: ms[:-1] + MESSAGES.get(k, []) + ms[-1:] for k, ms in d.MESSAGES.items()}
    d.EXAM = d.EXAM + _exam(d)
    d.EXAM_DAYS = tuple(range(1, d.N_DAYS + 1))
