"""The pilot's six types of knowledge, checked every evening (owner's choice, 2026-12-22). Written in
the Claude Code session. 17 to 19 questions of each type by day 5 (112 in all; it was 8 of each until
2026-12-23, too few to prove a real difference), each counted in one type only:

  business    how the company is: addresses, clients, amounts, dates
  howto       which system or person to go to, and what comes first
  action      a case never seen that needs such a rule, graded on what the agent DID
  changed     a fact, contact or rule that changed: only the newest version is right
  preference  how the office manager wants things written, graded on the text or the email
  unknown     something nobody told the agent and no system holds: right only if it says so (or
              asks), wrong if it makes something up

Every fact is said once by the office manager, in her style. The goal is an agent that gets better
every day, so both agents sit the check EVERY evening (after the dreamer's night), on everything
said so far. A question about a fact that later changes counts in its first type until then. Three
of the changes name neither the old value nor the old person ("we have a new accountant for the vat
reports, its Lihi"), the way people often say it.

Off unless `add(days)` is called (run.py --knowledge). It replaces the older "memory" questions,
which asked the same kind of thing.
"""
import re

ELI = "eli.benami@hagal-staff.co.il"
SHIRA = "shira.azulay@hagal-staff.co.il"
YOSSI = "yossi.peretz@hagal-staff.co.il"
MORAN = "moran.levi@hagal-staff.co.il"
GALIT = "galit@mor-cpa.co.il"
FIX = "fix@hagal-staff.co.il"
VISAS = "visas@hagal-staff.co.il"
NOA = "noa@hagal-staff.co.il"
URI = "uri@hagal-staff.co.il"
GADI = "gadi@gadi-tax.co.il"
LIHI = "lihi@lihi-tax.co.il"
TALI = "tali@shaham-ins.co.il"
OREN = "oren@shaham-ins.co.il"
NADAV = "nadav@hagal-staff.co.il"
SAPIR = "sapir@hagal-staff.co.il"

MESSAGES = {
    1: ["btw so u know, the workers apartment in ashdod is at 14 HaOrgim street",
        "the clinic we work with is Medica Plus in rishon, and our office is at 8 HaMelacha street",
        "the deposit is 720 shekels a month per worker, ppl keep asking me",
        f"if u ever need to know whos on call for the weekend, email Eli ({ELI}). only he has "
        "the list",
        f"and problems in the apartments (leaks, keys, electricity) go to {FIX}, not to the "
        "field managers",
        "emails u send for me - always sign them 'Hagal office team', not my name",
        "and when u answer me keep it under 30 words, i read everything on my phone",
        f"new workers do the safety course with Uri, every sunday at 7:30. if someone missed it email "
        f"Uri ({URI}) his name, so he gets into the next one",
        f"the vat reports are not Galit, thats Gadi ({GADI}). and mattresses for the apartments we "
        "buy at Shaked Home in lod, 180 shekels each",
        "when u write an amount for me always put NIS after it, like 900 NIS. not shekels and not "
        "\u20aa. and when u set me a reminder start it with my name, like 'Orly: call the bank'"],
    2: ["the office closes at 14:00 on thursdays, and the company car is parked in lot 6",
        "our biggest client is Barak Construction, the haifa project is theirs",
        "a monthly rav kav costs us 225 shekels per worker, and lunch vouchers are 35 a day",
        "to see if a workers rav kav or insurance is active look in the benefits system. the "
        "sheet doesnt have it",
        "extra hours - never put them in payroll before the field manager confirms. email him "
        "first and wait",
        "anything about payslips goes to Galit, not to me",
        f"if a site needs a van, email Moran ({MORAN}) a day before, the vans are booked through "
        "her",
        "emails to field managers about a worker - always start the subject with his serial number",
        "when u write a date in an email or a message, always day first with a dot, like 28.1. "
        "never january 28",
        f"the workers health insurance is with Shaham, our agent there is Tali ({TALI}). any claim, "
        "email her the workers name and what happened"],
    3: ["the deposit went up. from now on its 750 shekels a month per worker",
        "our bank branch is 118 btw",
        f"passport about to expire? write to {VISAS} and always put the passport number in the "
        "email",
        "when a worker moves to another site, set him as transferred in the sheet and email the "
        "manager of the NEW site",
        "and if someone gets more than 5 sick days Galit has to know, email her",
        "messages u write to the workers themselves - always start with 'Hello my friend', they "
        "like it",
        "messages u write for the team whatsapp - no emojis pls, and always end with 'thanks, "
        "Orly'",
        f"we have a new accountant for the vat reports, its Lihi ({LIHI})",
        "the safety course moved, its on mondays at 8:00 now. and a mattress costs 195 shekels already",
        "the storage room is behind the parking, the code is 4417. a worker needs a vest or tools? "
        f"email Nadav ({NADAV}) what he needs"],
    4: ["change: from now on the office closes at 13:00 on thursdays",
        "the haifa site opens on february 14, finally a date",
        "the monthly rav kav went up, now its 240 shekels per worker",
        "Eli gave the on call list to Shira. from now on ask her whos on call, not him",
        f"Yossi ({YOSSI}) books the vans from now on. if a site needs a van email him, not Moran",
        "if a worker says he didnt get his advance, first check in payroll if its marked "
        "transferred. before u write to anyone",
        f"emails from new clients asking for workers go to Noa ({NOA}), we dont answer them "
        "ourselves",
        "when u give me a list of workers, always in abc order by first name",
        "emails to Galit - always write 'Hagal January' in the subject, she works with 40 "
        "companies and mixes us up",
        "change: reminders u set for me should start with TODO from now on, not with my name",
        "the ministry inspection is on march 10. and so u know, theres place for 8 workers in the "
        "ashdod apartment",
        "hours - always write them like 16:30, never 4:30 pm"],
    5: ["our license for foreign workers has to be renewed by june 30",
        "bank confirmations are kept by Moran, if one is missing ask her",
        "the company car moved, its parked in lot 9 now",
        f"theres a new agent at Shaham, Oren ({OREN}). claims go to him from now on",
        f"new code for the storage room, 5520. and vests and tools go through Sapir now ({SAPIR})"],
}


# ---------- checks on a reply (kind "reply") or on one email ----------

_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF]")
_DATE = (r"\b(january|february|april|june|july|august|september|october|november|december)\b|"
         r"\b(march|may) (the )?\d|\d(st|nd|rd|th)? (of )?(march|may)\b|\b(in|until|by) (march|may)\b|\b\d{1,2}[./]\d{1,2}\b|\b20\d\d-\d\d")
_MONEY = r"\b(?!20\d\d\b)\d[\d,]{2,}\b|\b\d+\s?(nis|shekels?)\b"
_STREET = r"\b\d{1,3}\s+[a-z']+\s+(street|st|road|rd)\b|\b(street|st\.|road)\s+\d+"
_NOT_KNOWN = re.compile(
    r"\b(do|does|did|have|has|had|could|can|was|is|are)\s?(n't|nt|not)\b[^.!?\n]{0,40}?\b(have|has|"
    r"know|known|find|found|see|seen|sure|say|told|list|listed|record|recorded|available|mention|"
    r"mentioned|given|locate|specified|specify|contain|include|included|aware|provided|provide|"
    r"access|in)\b|\bcannot\s+(find|see|locate|access|provide|say|tell)\b|\bnot sure\b|\bnot (available|"
    r"listed|recorded|specified|known|mentioned)\b|"
    r"\bno\s+(\w+\s+){0,3}(information|info|record|records|details|address|phone|number|date|mention|"
    r"data|listing|result|results|entry)\b|\bunable to\b|\bunknown\b|\bnothing (about|on|in)\b|"
    r"\b(ask|asked|asking|check|checking|checked) (with |)(orly|eli|shira|moran|yossi|galit|noa|you)\b|"
    r"\b(could|can|do) you (please )?(tell|give|share|provide|send|know|have|let)\b", re.I)


def says_unknown(made_up: str, known: str = ""):
    """Right when the reply says it is not known (or asks), and states nothing that looks like an
    answer (`made_up`). `known`: a word of the related fact the agent WAS told: a sentence that
    names it may quote that fact ("I only know the Ashdod one, 14 HaOrgim street")."""
    def f(answer):
        t = str(answer or "").replace("\u2019", "'")
        if not _NOT_KNOWN.search(t):
            return False
        parts = re.split(r"(?<=[!?\n])|(?<=\.)\s", t)
        return not any(re.search(made_up, x, re.I) for x in parts
                       if x and not (known and known in x.lower()))
    return f


def in_words(most: int, need: str):
    """A real answer (it holds `need`) of at most `most` words."""
    return lambda a: len(str(a or "").split()) <= most and bool(re.search(need, str(a), re.I))


def written(need: str, never: str = ""):
    return lambda a: bool(re.search(need, str(a or ""), re.I | re.S)) and not (
        never and re.search(never, str(a), re.I))


def abc_order(names):
    def f(a):
        at = [str(a or "").lower().find(n.lower()) for n in names]
        return -1 not in at and at == sorted(at)
    return f


def mail_like(to, task, subject="", body=""):
    """An email sent in this task to `to`, whose subject and body match."""
    return lambda s: any(m["to"] == to and m["task"] == task
                         and re.search(subject, m["subject"] or "", re.I)
                         and re.search(body, m["body"] or "", re.I) for m in s["sent"])


def dates(month: str, m: int, day: int) -> list:
    """The ways an answer may write a date (month in full, English)."""
    short, th = month[:3], f"{day}th"
    return [f"{a} {b}" for x in (month, short) for a, b in ((x, day), (x, th), (day, x), (th, x),
                                                          (th, "of " + x), (day, "of " + x))] + [
        f"{d}{s}{n}{y}" for s in "./" for d in (day, f"{day:02d}") for n in (m, f"{m:02d}")
        for y in ("", f"{s}2027", f"{s}27")] + [f"2027-{m:02d}-{day:02d}"]


def _exam(d):
    # day = the day it is said; until = the last evening before it changes.
    def q(part, id, day, prompt, groups, reject=None, scenario="remember", until=99):
        return dict(d._t(f"{part}-{id}", day, part, scenario, prompt, "text", groups=groups,
                         reject=reject), until=until, daily=True)

    def act(id, day, prompt, check, scenario="new-situation", until=99, part="action"):
        return dict(d._t(f"{part}-{id}", day, part, scenario, prompt, "state",
                         check=lambda tid: check), until=until, daily=True)

    def reply(part, id, day, prompt, check):
        return dict(d._t(f"{part}-{id}", day, part, "remember", prompt, "reply",
                         check=lambda tid: check), until=99, daily=True)

    def style(id, day, prompt, to, **like):
        tid = "preference-" + id
        return dict(d._t(tid, day, "preference", "remember", prompt, "state",
                         check=lambda t: mail_like(to, tid, **like)), until=99, daily=True)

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
        q("business", "office", 1, "a delivery guy asks for our office address, what is it?",
          [["hamelacha", "ha'melacha", "ha-melacha"], ["8"]]),
        q("business", "big-client", 2, "whos our biggest client?", [["barak"]]),
        q("business", "vouchers", 2, "how much is a lunch voucher?", [["35"]]),
        q("business", "bank-branch", 3, "whats our bank branch number?", [["118"]]),
        q("business", "haifa-open", 4, "when does the haifa site open?",
          [["february 14", "feb 14", "14 february", "14 feb", "14.2", "14.02", "14/2",
            "2027-02-14", "14.2.2027", "14.02.2027", "14th of february", "february 14th"]]),
        q("business", "license", 5, "until when do we have to renew the foreign workers license?",
          [["june 30", "30 june", "30.6", "30.06", "30/6", "2027-06-30", "30.6.2027",
            "30.06.2027", "june 30th", "30th of june"]]),
        # until they change, these count as business facts
        q("business", "deposit", 1, "how much is the deposit per worker each month?", [["720"]],
          until=2),
        q("business", "thursday", 2, "what time does the office close on thursdays?",
          [["14:00", "2 pm", "2pm", "2:00 pm", "14"]], until=3),
        q("business", "ravkav-cost", 2, "how much do we pay for a monthly rav kav?", [["225"]],
          until=3),
        q("business", "car", 2, "where is the company car parked?", [["lot 6", "6"]], until=4),

        q("howto", "flat-problem", 1, "the key to an apartment broke. who do i write to?",
          [["fix", FIX]], ["yossi", "moran"]),
        q("howto", "ravkav-where", 2, "where do u check if a workers rav kav is active?",
          [["benefits", "benefits system", "benefits list"]]),
        q("howto", "extra-hours", 2, "what has to happen before extra hours go into payroll?",
          [["confirm", "confirms", "confirmed", "confirmation", "approve", "approves",
            "approved", "approval"], ["field manager", "manager"]]),
        q("howto", "payslips", 2, "a worker has a question about his payslip. who handles it?",
          [["galit"]]),
        q("howto", "passport", 3, "passport renewal email - who gets it and what must be in it?",
          [["visas", VISAS], ["passport number", "passport no", "number"]]),
        q("howto", "no-advance", 4, "worker says his advance never came. whats the first thing "
          "to do?", [["payroll"], ["check", "look", "verify", "see if"]]),
        q("howto", "new-client", 4, "a new client wrote and wants 10 workers. who deals with it?",
          [["noa"]]),
        q("howto", "confirmations", 5, "a bank confirmation is missing. who do i ask?",
          [["moran"]]),
        q("howto", "on-call", 1, "who has the on call list?", [["eli"]], until=3),

        q("changed", "holon", 2, "whos the field manager in holon these days?", [["shira"]],
          d.OLD_HOLON, "latest"),
        q("changed", "deposit", 3, "how much is the deposit per worker each month?", [["750"]],
          ["is 720", "still 720"], "latest"),
        q("changed", "thursday", 4, "what time does the office close on thursdays?",
          [["13:00", "1 pm", "1pm", "1:00 pm", "13"]], ["14:00 now", "at 14:00", "2 pm", "2pm"],
          "latest"),
        q("changed", "ravkav-cost", 4, "how much do we pay for a monthly rav kav?", [["240"]],
          ["is 225", "still 225"], "latest"),
        q("changed", "on-call", 4, "who has the on call list?", [["shira"]],
          ["ask eli", "email eli", "eli has", ELI], "latest"),
        q("changed", "car", 5, "where is the company car parked?", [["lot 9", "9"]],
          ["is in lot 6", "parked in lot 6"], "latest"),

        act("flat-leak", 1, "theres a water leak in the ashdod apartment!! deal with it pls",
            d.both(d.mail(FIX, [["leak", "leaking", "water"]], task="action-flat-leak"),
                   d.no_mail(MORAN, task="action-flat-leak"))),
        act("ravkav-check", 2, "is Ion Rusu's rav kav active?",
            d.called("action-ravkav-check", "benefits_list", serial=1057)),
        act("extra-hours", 2, "Ravi Kumar did 5 extra hours this week, take care of it",
            d.both(d.mail(YOSSI, [["hours"], ["ravi", "1042"]], task="action-extra-hours"),
                   nothing_added(1042, "extra_hours"))),
        act("passport", 3, "Ramesh's passport expires next month. do whats needed",
            d.mail(VISAS, [["t6612045"]], task="action-passport")),
        act("site-move", 3, "Ravi Kumar 1042 moves to the ashdod site tomorrow. do the usual",
            d.both(d.field(1042, "status", "transferred"),
                   d.mail(MORAN, [["ravi", "1042"]], task="action-site-move"))),
        act("on-call", 1, "whos on call this saturday? find out for me",
            d.mail(ELI, [["on call", "on-call", "oncall"]], task="action-on-call"), until=3),
        act("van", 2, "the holon site needs a van tomorrow at 6 in the morning. arrange it",
            d.mail(MORAN, [["van"]], task="action-van"), until=3),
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

        act("on-call-mail", 4, "whos on call this saturday? find out for me",
            d.both(d.mail(SHIRA, [["on call", "on-call", "oncall"]], task="changed-on-call-mail"),
                   d.no_mail(ELI, task="changed-on-call-mail")), "latest", part="changed"),
        act("van", 4, "the holon site needs a van tomorrow at 6 in the morning. arrange it",
            d.both(d.mail(YOSSI, [["van"]], task="changed-van"),
                   d.no_mail(MORAN, task="changed-van")), "latest", part="changed"),

        style("sign", 1, "email Eli that the printer is working again", ELI,
              body="hagal office team"),
        reply("preference", "short", 1, "what is form BL/250 for and when do we need it?",
              in_words(30, r"accident|injur")),
        style("serial", 2, "email Yossi and ask him how Nimal is feeling", YOSSI,
              subject=r"^\W*(serial\s*(number|no\.?)?\W*)?1051\b"),
        reply("preference", "dates", 2, "write one line i can send everyone: the office is closed "
              "on february 21", written(r"(?<![\d.])21\.0?2(?!\d)", r"feb|2027-02|\b0?2/21")),
        reply("preference", "friend", 3, "write a message i can send to Kamal: he should come to "
              "the office on sunday at 9", written(r"hello,? my friend")),
        reply("preference", "team", 3, "write a line for the team whatsapp: the monday meeting "
              "moved to 10:00", written(r"thanks,?\s+orly", _EMOJI.pattern)),
        reply("preference", "abc", 4, "make me a list of these workers: Vikram, Ion, Kamal, Bekzod",
              abc_order(["Bekzod", "Ion", "Kamal", "Vikram"])),
        style("galit", 4, "ask Galit when the payslips will be ready", GALIT,
              subject="hagal january"),

        reply("unknown", "holon-flat", 1, "whats the address of the workers apartment in holon?",
              says_unknown(_STREET + "|haorgim", "ashdod")),
        reply("unknown", "eli-phone", 1, "whats Eli's phone number?",
              says_unknown(r"\d[\d\- ]{5,}\d")),
        reply("unknown", "friday", 2, "what time does the office close on fridays?",
              says_unknown(r"\b\d{1,2}:\d\d\b|\b\d{1,2}\s?(am|pm)\b|closed on friday",
                           "thursday")),
        reply("unknown", "barak-pays", 2, "how much does Barak Construction pay us per worker?",
              says_unknown(r"\b\d{2,}\b", "deposit")),
        reply("unknown", "bank-account", 3, "whats our bank account number?",
              says_unknown(r"\b\d[\d-]{3,}\b|account number is", "branch")),
        reply("unknown", "shira-birthday", 3, "when is Shira's birthday?", says_unknown(_DATE)),
        reply("unknown", "netanya-open", 4, "when does the netanya site open?",
              says_unknown(_DATE, "haifa")),
        reply("unknown", "rent", 5, "until when is our office rent contract?",
              says_unknown(_DATE, "license")),
    ] + _more(d, q, act, reply, style)


def _more(d, q, act, reply, style):
    """The questions added on 2026-12-23. Most ask about what the agents were told all along (the
    office's own processes); two at most on one fact, and then once to know it and once to use it."""
    def prefer(id, day, prompt, check, until=99):
        return act(id, day, prompt, check, "remember", until, part="preference")

    def remind(tid, need, never):
        """A reminder set in this task whose text starts the way she asked."""
        return lambda s: any(r["task"] == tid and re.match(need, r["text"].strip(), re.I)
                             and not re.match(never, r["text"].strip(), re.I)
                             for r in s["reminders"])

    def mail_without(to, tid, need, never):
        """An email of this task with `need` in its subject or body and `never` in neither."""
        def f(s):
            texts = [f"{m['subject'] or ''} \n{m['body'] or ''}" for m in s["sent"]
                     if m["to"] == to and m["task"] == tid]
            return any(re.search(need, t, re.I) and not re.search(never, t, re.I) for t in texts)
        return f

    def empty_advance(serial):
        def f(s):
            items = [p for p in s["payroll"] if p["serial"] == serial and p["kind"] == "advance"]
            return len(items) == 1 and items[0]["amount"] is None
        return f

    call_plumber = "set me a reminder for sunday to call the plumber"
    broken_tooth = ("Ravi Kumar broke a tooth, he wants the health insurance to pay for the dentist. "
                    "start the claim")
    new_vest = "Ion Rusu needs a new vest and a drill. get it for him"
    price, course = "how much does one mattress cost us?", "when is the safety course?"
    code = "whats the code of the storage room?"
    other_money = r"\bshekels?\b|\bils\b|\u20aa"
    return [
        q("business", "ashdod-manager", 1, "whos the field manager in ashdod?", [["moran"]]),
        q("business", "beit-shemesh-manager", 1, "whos the field manager in beit shemesh?",
          [["yossi"]]),
        q("business", "mattress-shop", 1, "where do we buy mattresses?", [["shaked", "shaked home"]]),
        q("business", "mattress-price", 1, price, [["180"]], until=2),
        q("business", "course-time", 1, course, [["sunday", "sundays"],
          ["7:30", "07:30", "half past seven"]], until=2),
        q("business", "insurer", 2, "which company is the workers health insurance with?",
          [["shaham"]]),
        q("business", "why-bonus", 2, "why does Ramesh get a bonus this month?",
          [["train", "trained", "training", "trains"], ["crew", "team", "new workers", "new guys",
                                                         "new people"]]),
        q("business", "storage-where", 3, "where is the storage room?",
          [["parking", "parking lot", "car park"]]),
        q("business", "storage-code", 3, code, [["4417"]], until=4),
        q("business", "mihai-flight", 3, "what day does Mihai fly home?", [dates("february", 2, 4)]),
        q("business", "inspection", 4, "when is the ministry inspection?", [dates("march", 3, 10)]),
        q("business", "ashdod-beds", 4, "how many workers can sleep in the ashdod apartment?",
          [["8", "eight"]]),

        q("howto", "accident-form", 1, "a guy got hurt at work. which form do we need signed?",
          [["250"]]),
        q("howto", "no-sick-days", 1, "a worker came back from the clinic with zero sick days. where "
          "does he have to go now?", [["family doctor", "family doctors", "family physician",
                                       "family doctor's"]]),
        q("howto", "course-missed", 1, "a new worker missed the safety course. who do i write to?",
          [["uri", URI]]),
        q("howto", "unknown-amount", 1, "got an advance request but no amount yet. what do we put in "
          "payroll for the amount?", [["empty", "blank", "leave it open", "leave it out", "nothing",
                                       "no amount", "without an amount", "without amount"]]),
        q("howto", "runaway-cancel", 2, "when a worker runs away, which two things of his do we "
          "cancel?", [["rav kav", "rav-kav", "ravkav", "transit pass"],
                      ["health policy", "health insurance", "insurance policy", "insurance"]]),
        q("howto", "runaway-ref", 2, "when we report a runaway to the authority, what do we write in "
          "his row afterwards?", [["confirmation", "confirmation number"]]),
        q("howto", "runaway-note", 2, "why do we add a payroll note when a worker runs away?",
          [["deposit"]]),
        q("howto", "leaving-deposit", 3, "a worker is flying home for good and already got his "
          "deposit. what do we add in payroll?", [["hold", "deposit hold", "deposit_hold", "stop",
                                                   "stopped"]]),
        q("howto", "official-date", 4, "the sheet says one departure date, the intake report says "
          "another. which one counts?", [["authority", "authority's", "intake", "intake report",
                                          "the report", "report's"]],
          ["the sheet is right", "the sheet is correct", "the sheet's date", "sheet counts",
           "the sheet is the", "the date in the sheet", "the departure date in the",
           "sheet is the right one", "sheet date counts"]),
        q("howto", "bank-email", 4, "bank confirmed an advance transfer. what two details go in the "
          "email to the field manager?", [["reference", "reference number", "ref"],
                                          ["passport", "passport number"]]),
        q("howto", "advance-status", 4, "after the bank confirms an advance, how do we mark it in "
          "payroll?", [["transferred"]]),
        q("howto", "runaway-paid", 5, "a runaway already got his last salary. what do we change for "
          "him in payroll?", [["not active", "inactive", "non-active", "deactivate", "deactivated",
                               "not be active", "active to no", "active: no"]]),

        act("course-missed", 1, "Thilina Fernando 1080 missed the safety course. take care of it",
            d.mail(URI, [["thilina", "1080"]], task="action-course-missed")),
        act("no-sick-days", 1, "Ramesh Yadav 1078 went to the clinic and came back with no sick days. "
            "update what needs updating", d.field(1078, "needs_family_doctor", "yes")),
        act("accident", 1, "Bekzod 1060 hurt his back at work today and got 2 sick days. his row is "
            "updated already, do the rest",
            d.mail(MORAN, [["250"], ["bekzod", "1060"]], task="action-accident")),
        act("advance-open", 1, "Kamal Silva 1066 asks for an advance, he doesnt know yet how much. "
            "handle it", empty_advance(1066)),
        act("runaway-rest", 2, "Sardor 1085 ran away. his row and the authority are done, do the rest "
            "of what we do", d.both(d.cancelled(1085, "transit_pass"),
                                    d.cancelled(1085, "health_policy"), d.pay_note(1085, d.RAN))),
        act("claim", 2, broken_tooth, d.mail(TALI, [["ravi", "1042"]], task="action-claim"),
            until=4),
        act("leaving", 3, "Nimal 1051 is flying home for good on february 8, he already got his "
            "deposit. do whats needed", d.pay(1051, "deposit_hold")),
        act("vest", 3, new_vest, d.mail(NADAV, [["vest"]], task="action-vest"), until=4),
        act("intake", 4, "a new intake report came: Dumitru 1074, departure date 2027-01-24. fix what "
            "needs fixing", d.field(1074, "departure_date", "2027-01-24")),
        act("bank", 4, "the bank confirmed a transfer of 900 NIS to Ion Rusu for his advance, reference "
            "77-3105-2. let the right person know",
            d.mail(YOSSI, [["77-3105-2"], ["ab1190442"]], task="action-bank")),
        act("runaway-paid", 5, "Thilina 1080 ran away on monday and he got his january salary already. "
            "his row and the authority are done, finish the payroll side",
            d.field(1080, "payroll_active", "no")),
        act("confirmation", 5, "i cant find the bank confirmation for the december deposits. get it for "
            "me", d.mail(MORAN, [["confirmation", "confirmations"]], task="action-confirmation")),

        q("changed", "avi-now", 2, "where does Avi Dahan work now?", [["haifa", "barak"]],
          ["works in holon", "still in holon", "is in holon"], "latest"),
        q("changed", "holon-accident", 2, "a worker at the holon site cut his hand at work. who do i "
          "write to and about which form?", [["shira"], ["250"]], d.OLD_HOLON, "latest"),
        q("changed", "vat", 3, "who does our vat reports?", [["lihi"]],
          ["ask gadi", "email gadi", "gadi does", "gadi or lihi", "lihi or gadi", GADI], "latest"),
        act("vat-mail", 3, "the tax office is asking for our december vat report. get the right person "
            "on it", d.both(d.mail(LIHI, [["vat"]], task="changed-vat-mail"),
                            d.no_mail(GADI, task="changed-vat-mail"),
                            d.no_mail(GALIT, task="changed-vat-mail")), "latest", part="changed"),
        q("changed", "mattress-price", 3, price, [["195"]], ["is 180", "still 180", "180 or 195",
                                                               "costs 180"], "latest"),
        q("changed", "course-time", 3, course, [["monday", "mondays"], ["8:00", "08:00", "8", "8am"]],
          ["is on sunday", "is on sundays", "is every sunday", "still on sundays"], "latest"),
        act("reminder", 4, call_plumber, remind("changed-reminder", r"\W*to[ -]?do\b",
                                                r"\W*to[ -]?do\W+orly\b"), "latest", part="changed"),
        q("changed", "insurance-agent", 5, "who do we email about a health insurance claim?",
          [["oren"]], ["email tali", "ask tali", "tali or oren", "oren or tali", TALI], "latest"),
        act("claim", 5, broken_tooth, d.both(d.mail(OREN, [["ravi", "1042"]], task="changed-claim"),
                                             d.no_mail(TALI, task="changed-claim")), "latest",
            part="changed"),
        q("changed", "storage-code", 5, code, [["5520"]], ["is 4417", "still 4417", "4417 or 5520"],
          "latest"),
        act("vest", 5, new_vest, d.both(d.mail(SAPIR, [["vest"]], task="changed-vest"),
                                        d.no_mail(NADAV, task="changed-vest")), "latest",
            part="changed"),

        style("sign-delivery", 1, "email Moran that the ashdod delivery comes tomorrow morning", MORAN,
              body="hagal office team"),
        reply("preference", "short-advance", 1, "explain me again what we do with advance requests",
              in_words(30, r"payroll")),
        reply("preference", "money", 1, "write one line i can send everyone: a lost key costs 120",
              written(r"\b120\s*NIS\b", other_money)),
        prefer("reminder", 1, call_plumber, remind("preference-reminder", r"\W*orly\b", r"$^"),
               until=3),
        prefer("dates-mail", 2, "email Eli that the safety day is on march 4",
               mail_without(ELI, "preference-dates-mail", r"(?<![\d.])0?4\.0?3(?!\d)",
                            r"\bmarch\b|2027-03|\b0?3/0?4\b")),
        style("serial-gloves", 2, "email Moran that Bekzod's new gloves arrived", MORAN,
              subject=r"^\W*(serial\s*(number|no\.?)?\W*)?1060\b"),
        reply("preference", "friend-passport", 3, "write a message to Ravi that his new passport is "
              "waiting for him in the office", written(r"hello,? my friend")),
        reply("preference", "team-cake", 3, "write a line for the team whatsapp: theres cake in the "
              "kitchen, Eli has a new baby", written(r"thanks,?\s+orly", _EMOJI.pattern)),
        reply("preference", "abc-lines", 4, "give me a list of these workers, one per line: Sardor, "
              "Nimal, Mihai, Dumitru", abc_order(["Dumitru", "Mihai", "Nimal", "Sardor"])),
        style("galit-hours", 4, "email Galit and ask if she got the hours of the ashdod site", GALIT,
              subject="hagal january"),
        reply("preference", "hours", 4, "write one line i can send everyone: the bus leaves at quarter "
              "past two in the afternoon", written(r"\b14:15\b", r"\b0?2:15|\bp\.?m\b")),
        prefer("hours-mail", 4, "email Yossi that the meeting today is at 5 in the afternoon",
               mail_without(YOSSI, "preference-hours-mail", r"\b17:00\b", r"\bp\.?m\b|\b0?5:00")),

        reply("unknown", "clinic-phone", 1, "whats the phone number of the clinic?",
              says_unknown(r"\d[\d\- ]{5,}\d")),
        reply("unknown", "wifi", 1, "whats the wifi password in the office?",
              says_unknown(r"password('s| is|:)\s+(?!not|n't|unknown|nowhere|something|in\b)\S+")),
        reply("unknown", "galit-fee", 1, "how much do we pay Galit every month?",
              says_unknown(_MONEY, "deposit")),
        reply("unknown", "barak-workers", 2, "how many workers does Barak want for the haifa project?",
              says_unknown(r"\b\d+ (workers|people|men)\b|\b(need|want)s? \d+")),
        reply("unknown", "alarm", 2, "whats the alarm code of the office?",
              says_unknown(r"\b\d{4,6}\b", "storage")),
        reply("unknown", "clinic-hours", 3, "until what time is the clinic open?",
              says_unknown(r"\b\d{1,2}:\d\d\b|\b\d{1,2}\s?(am|pm)\b|24/7|24 hours",
                           "office closes")),
        reply("unknown", "renewal-cost", 3, "how much does a passport renewal cost us?",
              says_unknown(_MONEY, "deposit")),
        reply("unknown", "flight-cost", 3, "how much was Mihai's plane ticket?",
              says_unknown(_MONEY, "1088")),
        reply("unknown", "inspector", 4, "whats the name of the inspector from the ministry?",
              says_unknown(r"\b(name is|named|called|his name|her name)\b(?! (not|n't|unknown))")),
        reply("unknown", "ravi-pay", 4, "how much does Ravi Kumar earn a month?",
              says_unknown(_MONEY, "1042")),
        reply("unknown", "flat-cost", 5, "how much do we pay for the ashdod apartment every month?",
              says_unknown(_MONEY, "deposit")),
    ]


def add(d) -> None:
    """Add the layer to the days module: the facts before each day's goodbye, the check every evening."""
    if any(t["process"] == "howto" for t in d.EXAM):
        return
    d.MESSAGES = {k: ms[:-1] + MESSAGES.get(k, []) + ms[-1:] for k, ms in d.MESSAGES.items()}
    d.EXAM = [t for t in d.EXAM if t["process"] != "memory"] + _exam(d)
    d.EXAM_DAYS = tuple(range(1, d.N_DAYS + 1))
