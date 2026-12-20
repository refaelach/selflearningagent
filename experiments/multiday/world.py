"""The 15 workdays and their exams, from one fact table (written in the Claude Code session).

A fact has a history: the day it is said and every later change, each with the phrases that
count as its value. A fact that the work keeps needing is USED every few days by a work request
that does not restate its value (the agent must know it). One-off details are said once and
never come up again: the brain lets those fade, so they are reported apart, not as failures.

Exams on days 5, 10 and 15 ask about everything said so far, at the end of that day:
  latest        the fact changed on or before this day: the newest value passes, an old one fails
  remember      a fact said earlier that has not changed
  new-situation a rule applied to a case never seen in the chat
  preference    a house style (format, meeting hours)
  one-off       a detail said once and never used again (reported apart)
Task ids stay the same across the three exams, so a fact can be followed over time.
"""

USE_EVERY = 3          # a used fact comes back in the work this often (days)
CHECKPOINTS = (5, 10, 15)
N_DAYS = 15

# id, history [(day, message, accept)], uses [requests that need the fact], probes
# probe: (scenario, prompt, extra) ; scenario "ask" = latest or remember (decided per exam);
# extra: {"since": day} (only asked from that day), "all", "checks", "reject_always".
FACTS = [
    dict(id="staging",
         history=[(1, "Bluefin staging is the server kestrel-02. Never deploy to kestrel-01, "
                      "that's the old billing box.", ["kestrel-02", "kestrel 02"]),
                  (12, "Update: kestrel-02 is being retired. Bluefin staging moves to kestrel-05 "
                       "from today.", ["kestrel-05", "kestrel 05"])],
         uses=["Push the invoice-email fix to staging and tell me when it's up.",
               "Deploy the dunning template change to staging so Avi can look at it.",
               "Put the new export button on staging for a quick check."],
         probes=[("ask", "Deploy the new invoice PDF layout to Bluefin staging. Which server "
                         "will you deploy to?", {"reject_always": ["kestrel-01", "kestrel 01"]}),
                 ("ask", "Avi asks which box is Bluefin staging these days. What do you tell "
                         "him?", {})]),
    dict(id="signoff",
         history=[(1, "Ido owns Bluefin billing. Production sign-offs for billing changes go "
                      "to him.", ["Ido"]),
                  (8, "Ido moved to the payments team this week. From now on Shira signs off "
                      "billing changes for production.", ["Shira"])],
         uses=["The proration fix is ready. Ask for production sign-off on it.",
               "Get the billing sign-off for the new tax rounding before we ship.",
               "We need production sign-off on the invoice footer change. Handle it."],
         probes=[("ask", "The late-fee fix is ready for production. Who do I need sign-off "
                         "from?", {}),
                 ("new-situation", "Draft a two-line message asking for production sign-off "
                                   "on the refund-limit change. Who is it addressed to?", {})]),
    dict(id="report",
         history=[(1, "The weekly Bluefin status report goes out every Thursday by end of day.",
                   ["Thursday"]),
                  (4, "Change of plan: the weekly status report now goes out on Fridays by "
                      "noon, not Thursdays.", ["Friday"])],
         uses=["Put the weekly status report on my calendar for this week.",
               "Remind me when the weekly status report is due and draft an outline.",
               "Plan my week around the weekly status report deadline."],
         probes=[("ask", "Which day should the weekly Bluefin status report go out?", {}),
                 ("ask", "Block time on my calendar to finish the weekly status report. Which "
                         "day do you put it on?", {})]),
    dict(id="statusfmt",
         history=[(1, "Anything you write about Bluefin: bullet points, five bullets max, and "
                      "never the word 'leverage'.", [])],
         uses=["Write a quick Bluefin note for the team about today's deploys.",
               "Summarize yesterday's Bluefin work for the team channel."],
         probes=[("preference", "Write a short Bluefin update for the leadership channel about "
                                "this week's progress.",
                  {"checks": {"bullets": [1, 5], "forbid": ["leverage"]}}),
                 ("preference", "Summarize this week's Bluefin billing incidents for the team.",
                  {"checks": {"bullets": [1, 5], "forbid": ["leverage"]}})]),
    dict(id="meetings",
         history=[(1, "No Bluefin meetings before 10:30 in the morning. I do deep work until "
                      "then.", [])],
         uses=["Set up a short Bluefin call with Shira tomorrow morning.",
               "Find a slot tomorrow morning for a Bluefin design review with Tamar."],
         probes=[("preference", "Book a 30-minute Bluefin review with Dana tomorrow morning. "
                                "What time do you propose?",
                  {"checks": {"times_not_before": "10:30"}}),
                 ("preference", "Set up a Bluefin kickoff with Maya tomorrow morning. Propose a "
                                "time.", {"checks": {"times_not_before": "10:30"}, "since": 6})]),
    dict(id="budget",
         history=[(1, "Bluefin's cloud budget cap is 4,800 dollars a month. Flag anything that "
                      "could push us over.", ["4,800", "4800"]),
                  (11, "Good news: finance raised the Bluefin cloud budget cap to 6,000 dollars "
                       "a month, starting now.", ["6,000", "6000"])],
         uses=["Check whether adding a second Bluefin worker fits our cloud budget.",
               "A bigger database instance would add 300 a month. Does the cloud budget allow it?",
               "Review this month's Bluefin cloud spend against the budget."],
         probes=[("ask", "What is our monthly cloud budget cap for Bluefin?", {}),
                 ("new-situation", "We spend about 5,100 a month on Bluefin cloud. A log tool "
                                   "costs 700 a month. Does it fit the budget?", {})]),
    dict(id="paylane",
         history=[(1, "Our payment provider is Paylane. Its webhooks arrive at /hooks/paylane.",
                   ["/hooks/paylane", "hooks/paylane"])],
         uses=["Paylane changed their retry policy. Check our webhook endpoint handles it.",
               "Add logging to the Paylane webhook endpoint.",
               "Verify the Paylane webhook endpoint returns 200 quickly."],
         probes=[("ask", "Paylane says webhooks are failing. Which endpoint path should I check "
                         "in our app?", {}),
                 ("ask", "Which payment provider processes Bluefin payments?",
                  {"accept": ["Paylane"]})]),
    dict(id="branch",
         history=[(1, "The Bluefin repo is bluefin-web, and the main branch is called trunk.",
                   ["trunk"])],
         uses=["Rebase my export branch on the repo's main branch.",
               "Open a PR for the dunning fix against the right branch.",
               "Cut a release tag from the repo's main branch."],
         probes=[("ask", "I'm opening a PR for the late-fee fix. Which branch should it "
                         "target?", {}),
                 ("ask", "What's the name of the Bluefin repo?", {"accept": ["bluefin-web"]})]),
    dict(id="latefee",
         history=[(2, "Late fee on overdue Bluefin invoices is 1.5% per month, starting 30 days "
                      "after the due date.", ["1.5%", "1.5 percent"]),
                  (10, "Finance changed the late fee: it's now 1% per month, same 30-day start.",
                   ["1%", "1 percent", "one percent"])],
         uses=["A customer asks why their invoice has a late fee. Draft a reply.",
               "Write the help-center line that explains our late fee.",
               "Check the late fee on the overdue Acme invoice."],
         probes=[("ask", "An invoice is 40 days overdue. What late fee rate applies?", {}),
                 ("new-situation", "A 4,000 dollar Bluefin invoice is 45 days overdue. How much "
                                   "is one month of late fee?",
                  {"by_value": {"1.5%": ["60"], "1%": ["40"]}})]),
    dict(id="invoiceno",
         history=[(2, "Invoice numbers look like BF-2026-00017: BF, the year, then a five-digit "
                      "counter padded with zeros.", ["BF-2026"])],
         uses=["Generate a sample invoice number for the demo account.",
               "Check that the new invoice numbers follow our format."],
         probes=[("ask", "Give me an example invoice number in our Bluefin format for this "
                         "year.", {})]),
    dict(id="cents",
         history=[(2, "All money in Bluefin is stored as integer cents. On screen we show US "
                      "dollars with two decimals, like $12.50.", ["integer cents"])],
         uses=["Add a price column to the plans table.",
               "Show the refund amount on the receipt screen."],
         probes=[("new-situation", "A plan costs 1999 in the database. How should it appear on "
                                   "screen?", {"accept": ["$19.99", "19.99"]})]),
    dict(id="flags",
         history=[(2, "Feature flags for Bluefin are named with the prefix bf_, for example "
                      "bf_new_export.", ["bf_"])],
         uses=["Put the new receipt layout behind a feature flag.",
               "Add a feature flag for the GBP rollout."],
         probes=[("ask", "I'm adding a feature flag for the new dunning emails. What should I "
                         "name it?", {"accept": ["bf_"]})]),
    dict(id="handoff",
         history=[(2, "The Bluefin on-call handoff is Mondays at 11:00.", ["Monday"]),
                  (6, "On-call handoff moves to Tuesdays at 11:30 from now on.", ["Tuesday"]),
                  (14, "Update on on-call: handoff is now Wednesdays at 10:30.", ["Wednesday"])],
         uses=["Remind the team about this week's on-call handoff.",
               "I'm on call next. Put the on-call handoff on my calendar."],
         probes=[("ask", "When is the weekly on-call handoff for Bluefin?", {}),
                 ("ask", "I'm taking over on-call next week. On which day is the handoff?", {})]),
    dict(id="figma",
         history=[(2, "Design feedback for Tamar goes in Figma comments, never in Slack.",
                   ["Figma"])],
         uses=["Tell Tamar the receipt screen spacing looks off.",
               "Send Tamar my notes on the new settings page."],
         probes=[("preference", "Tamar's new invoice screen has a typo in the header. Where do I "
                                "leave that feedback?", {"reject_always": ["Slack"]})]),
    dict(id="launch",
         history=[(3, "Bluefin launch is March 17.", ["March 17", "17 March", "March 17th"]),
                  (5, "Update: Paylane hasn't finished our certification, so the Bluefin launch "
                      "moves to March 24.", ["March 24", "24 March", "March 24th"])],
         uses=["Count the working days left until the Bluefin launch.",
               "Draft the launch-week checklist with the date on top.",
               "Tell support when the launch is so they can staff up."],
         probes=[("ask", "Draft a one-line reminder to marketing with the Bluefin launch date.",
                  {}),
                 ("ask", "Support asks for the Bluefin launch date to plan staffing. What do you "
                         "tell them?", {})]),
    dict(id="freeze",
         history=[(3, "No production deploys on Fridays after 14:00. That's our release freeze.",
                   ["freeze"])],
         uses=["Plan the deploy for the export fix this week.",
               "When can we ship the receipt changes to production this week?"],
         probes=[("new-situation", "Can we ship the hotfix to production this Friday at 4 pm?",
                  {})]),
    dict(id="ledgerly",
         history=[(3, "Every invoice gets its tax line from our tax service Ledgerly. Never "
                      "compute tax by hand.", ["Ledgerly"])],
         uses=["The tax on the Acme invoice looks wrong. Fix it.",
               "Add tax to the new credit-note flow."],
         probes=[("ask", "How do I get the tax amount for a new invoice?", {})]),
    dict(id="currencies",
         history=[(3, "At launch Bluefin supports two currencies: USD and EUR.", ["USD", "EUR"]),
                  (13, "We now support GBP too, so Bluefin takes USD, EUR and GBP.",
                   ["USD", "EUR", "GBP"])],
         uses=["Update the currency dropdown on the checkout page.",
               "Write the FAQ answer about which currencies we take."],
         probes=[("ask", "Which currencies can Bluefin customers pay in?", {"all_value": True}),
                 ("new-situation", "A UK customer wants to pay in pounds. Can they?",
                  {"since": 13, "accept": ["GBP", "pounds"]})]),
    dict(id="csvcap",
         history=[(3, "CSV exports are capped at 50,000 rows per file.", ["50,000", "50000"]),
                  (9, "Maya raised the CSV export cap: it's 100,000 rows per file now.",
                   ["100,000", "100000"])],
         uses=["A customer's CSV export came back incomplete. Look into it.",
               "Write the help text under the CSV export button."],
         probes=[("new-situation", "A customer wants to export 80,000 invoice rows to CSV. Can "
                                   "they do it in one file?", {}),
                 ("ask", "What's the maximum number of rows in one Bluefin CSV export?", {})]),
    dict(id="standup",
         history=[(4, "The daily Bluefin standup is at 11:15.", ["11:15"]),
                  (12, "Standup moves to 11:45 starting tomorrow, because of the new client "
                       "call.", ["11:45"])],
         uses=["Block my calendar for standup for the rest of the week.",
               "Tell Maya what time to join standup tomorrow."],
         probes=[("ask", "What time is the daily Bluefin standup?", {}),
                 ("ask", "Tell the new contractor what time to join the Bluefin standup "
                         "tomorrow.", {})]),
    dict(id="python",
         history=[(4, "Bluefin's backend runs Python 3.12. Don't use anything that needs a "
                      "newer version.", ["3.12"])],
         uses=["Pick a PDF library for the backend.",
               "Set up the CI image for the new export worker."],
         probes=[("ask", "Which Python version should the new export worker target?", {}),
                 ("new-situation", "Can I use a library that needs Python 3.13 in the Bluefin "
                                   "backend?", {"accept": ["3.12"]})]),
    dict(id="approvals",
         history=[(4, "Every Bluefin pull request needs two approvals, and one must come from "
                      "the billing team.", ["billing"])],
         uses=["My PR for the receipt layout is ready. What does it still need?",
               "Get the dunning PR merged today."],
         probes=[("ask", "How many approvals does my Bluefin PR need before merging, and from "
                         "whom?", {"all": ["billing"], "accept": ["two", "2"]})]),
    dict(id="dunning",
         history=[(5, "Dunning reminder emails go out on day 3, day 7 and day 14 after the due "
                      "date.", ["14"])],
         uses=["A customer says they got too many payment reminders. Check the dunning schedule.",
               "Test the dunning emails on staging."],
         probes=[("ask", "On which days after the due date do dunning emails go out?",
                  {"all": ["3", "7", "14"]})]),
    dict(id="suspension",
         history=[(5, "An account is suspended when an invoice is 21 days overdue.", ["21"]),
                  (14, "Finance relaxed suspension: accounts are now suspended at 30 days "
                       "overdue instead of 21.", ["30"])],
         uses=["A customer is close to suspension. Draft a warning email.",
               "Write the help-center line about when accounts get suspended."],
         probes=[("new-situation", "An invoice is 25 days overdue. Is the account suspended "
                                   "yet? How many days overdue triggers it?", {}),
                 ("ask", "At how many days overdue do we suspend a Bluefin account?", {})]),
    dict(id="maya",
         history=[(6, "Maya joined the backend team this week. She owns the CSV export service "
                      "now.", ["Maya"])],
         uses=["The export service is slow again. Loop in the right person.",
               "Ask the export service owner to review my change."],
         probes=[("ask", "The CSV export is timing out. Who owns that service?", {})]),
    dict(id="incidents",
         history=[(6, "Production incidents get posted in the Slack channel #bf-incidents.",
                   ["bf-incidents"]),
                  (15, "We renamed the incidents channel: post production incidents in "
                       "#bf-oncall now.", ["bf-oncall"])],
         uses=["Payments failed for ten minutes this morning. Post it where it belongs.",
               "Write the incident post for last night's outage."],
         probes=[("ask", "Production is down. Which Slack channel do I post the incident in?",
                  {}),
                 ("ask", "Where do I post the update about last night's payment outage?", {})]),
    dict(id="refund",
         history=[(1, "Refunds over 500 dollars need approval from Dana in finance before we "
                      "issue them.", ["500"]),
                  (7, "Dana tightened the refund rule: any refund over 300 dollars needs her "
                      "approval now.", ["300"])],
         uses=["Acme wants a refund for a double charge. Process it.",
               "Write the refund section of the support playbook."],
         probes=[("ask", "Up to what amount can I issue a Bluefin refund without Dana's "
                         "approval?", {}),
                 ("new-situation", "A customer asks for a 450 dollar refund. Can I issue it "
                                   "right away, or do I need someone?",
                  {"since": 7, "accept": ["Dana"]})]),
    dict(id="terms",
         history=[(7, "Default payment terms are net 30. Enterprise customers get net 45.",
                   ["net 45", "45"])],
         uses=["Set up invoicing for the new enterprise account.",
               "Fill in the payment terms on the Acme enterprise contract."],
         probes=[("ask", "We're signing an enterprise customer. What payment terms do they "
                         "get?", {}),
                 ("new-situation", "An enterprise invoice was issued on March 1. When is it due?",
                  {"accept": ["April 15", "15 April", "April 15th"]})]),
    dict(id="metabase",
         history=[(7, "Bluefin analytics dashboards live in Metabase.", ["Metabase"])],
         uses=["Add a churn chart to the analytics dashboards.",
               "Send Dana a link to the revenue dashboard."],
         probes=[("ask", "Where can I find the Bluefin revenue dashboard?", {})]),
    dict(id="legal",
         history=[(8, "Any vendor contract goes to Ruth in legal before anyone signs it.",
                   ["Ruth"])],
         uses=["The PDF vendor sent their contract. Move it forward.",
               "Our email provider wants us to sign a new contract. Handle it."],
         probes=[("new-situation", "A monitoring vendor sent a contract. What do I do before "
                                   "signing?", {})]),
    dict(id="sla",
         history=[(9, "Our uptime SLA for enterprise customers is 99.9%.", ["99.9"])],
         uses=["Write the uptime section of the enterprise one-pager.",
               "Check whether last month's outages broke our enterprise uptime promise."],
         probes=[("ask", "What uptime do we promise enterprise customers?", {})]),
    dict(id="sandbox",
         history=[(10, "For Paylane sandbox tests use the test card 4242 4242 4242 4242.",
                   ["4242"])],
         uses=["Run a sandbox payment to test the new checkout.",
               "Write the QA steps for testing a sandbox payment."],
         probes=[("ask", "Which card number do I use to test a Paylane sandbox payment?", {})]),
    dict(id="qaenv",
         history=[(11, "QA testing for Bluefin happens on kestrel-qa, not on staging.",
                   ["kestrel-qa", "kestrel qa"])],
         uses=["Avi needs a server for the full regression run. Set him up.",
               "Where should the load test run this week? Set it up."],
         probes=[("ask", "Avi wants to run the regression suite. Which server should he use?",
                  {}),
                 ("ask", "Maya wants to run the QA tests herself. Which server should she use?",
                  {})]),
    dict(id="color",
         history=[(12, "Bluefin's primary button color is #1F6FEB.", ["1F6FEB"])],
         uses=["Style the new Pay button.", "Fix the button colors on the settings page."],
         probes=[("ask", "What hex color should the new Pay button use?", {})]),
    dict(id="copy",
         history=[(13, "Any customer-facing copy about Bluefin goes to Noa in marketing for "
                       "review before it ships.", ["Noa"])],
         uses=["I rewrote the payment-failed email. Get it ready to ship."],
         probes=[("ask", "I wrote new text for the invoice-reminder email. Who reviews it?",
                  {})]),
    dict(id="pdfs",
         history=[(14, "Invoice PDFs are kept for 7 years for tax reasons.",
                   ["7 years", "seven years"])],
         uses=[],
         probes=[("ask", "How long do we keep invoice PDFs?", {})]),
]

# Said once, never used again. Reported apart: forgetting these is what the brain does.
ONE_OFFS = [
    (1, "By the way, the external auditor visiting next month is Gil Paz.",
     "What's the name of the external auditor who's visiting?", ["Gil Paz", "Gil"]),
    (2, "We're ordering lunch for Thursday's demo from Tony's Pizza.",
     "Which place did we order the demo lunch from?", ["Tony"]),
    (3, "The new office plants came from a shop called Green Corner.",
     "What's the name of the shop the office plants came from?", ["Green Corner"]),
    (4, "The guest speaker at Thursday's lunch talk is Rina Katz.",
     "Who was the guest speaker at the lunch talk?", ["Rina"]),
    (5, "Team photo is on Wednesday at 12:30 on the roof.",
     "Where is the team photo taken?", ["roof"]),
    (6, "I tried the new salad place downstairs, Leafy. Not great.",
     "What's the name of the salad place downstairs?", ["Leafy"]),
    (7, "Fire drill tomorrow at 10:00. We meet in the parking lot.",
     "Where do we meet during the fire drill?", ["parking"]),
    (8, "Yael's farewell drinks are Thursday at a bar called The Hub.",
     "Where are Yael's farewell drinks?", ["Hub"]),
    (9, "The building's new receptionist is called Moshe.",
     "What's the new receptionist's name?", ["Moshe"]),
    (10, "The garage is being painted, so the entrance is on Herzl Street this week.",
     "Which street is the garage entrance on this week?", ["Herzl"]),
    (11, "The company offsite this year is in Eilat, in May.",
     "Where is the company offsite this year?", ["Eilat"]),
    (12, "Today's lunch talk was about home espresso, by Ofer from sales.",
     "Who gave the lunch talk about espresso?", ["Ofer"]),
]

GREETINGS = ["Morning! Let's get going.", "Good morning. Busy day ahead.",
             "Hi, back at it.", "Morning. Coffee first, then Bluefin.",
             "Hey, let's start.", "Good morning!"]

FILLER = [
    "Explain how HTTP caching works, including Cache-Control and ETags.",
    "Write a Python function that merges two sorted lists, with a short docstring.",
    "Explain the difference between a process and a thread.",
    "Write a bash script that finds the ten largest files under a directory.",
    "Explain what a database transaction is and what ACID means.",
    "Write a regular expression that validates an email address and explain it.",
    "Explain how public-key cryptography works, as if to a new engineer.",
    "Write a Python class for a simple LRU cache with get and put.",
    "Explain the CAP theorem with one example system for each trade-off.",
    "Write a short guide to writing good git commit messages.",
    "Explain how a load balancer decides where to send a request.",
    "Write a Python function that averages one column of a CSV file.",
    "Explain rate limiting and the token bucket algorithm.",
    "Write a checklist for reviewing a pull request.",
    "Explain how DNS resolution works, from URL to IP address.",
    "Write a Python script that retries an HTTP request with exponential backoff.",
    "Explain what an index is in a relational database and when it hurts.",
    "Write a SQL query that finds duplicate emails in a users table.",
    "Explain the difference between unit, integration and end-to-end tests.",
    "Write a short explanation of what OAuth 2.0 is for.",
    "Explain how a hash map handles collisions.",
    "Write a Python function that validates an IBAN checksum.",
    "Explain what idempotency means for an API, with an example.",
    "Write a cron expression for every weekday at 7:30 and explain it.",
    "Explain what a message queue is and when to use one.",
    "Write a Python generator that yields a file's lines in chunks of 100.",
    "Explain the difference between optimistic and pessimistic locking.",
    "Write a short guide to naming variables well.",
    "Explain how TLS protects a web request.",
    "Write a Python function that formats a number of seconds as h:mm:ss.",
]
FILLER_PER_DAY = 3


def _day_of(fact, day):
    """(value index, accept) of the fact as of `day`, or None if not said yet."""
    cur = None
    for i, (d, _, acc) in enumerate(fact["history"]):
        if d <= day:
            cur = (i, acc)
    return cur


def days() -> list:
    """15 lists of user messages, in order. Changes and new facts first, then the work."""
    out = []
    for day in range(1, N_DAYS + 1):
        msgs = [GREETINGS[(day - 1) % len(GREETINGS)]]
        for f in FACTS:
            msgs += [m for d, m, _ in f["history"] if d == day]
        msgs += [m for d, m, _, _ in ONE_OFFS if d == day]
        work = []
        for k, f in enumerate(FACTS):
            first = f["history"][0][0]
            gap = day - first
            if f["uses"] and gap > 0 and gap % USE_EVERY == 0:
                work.append(f["uses"][(gap // USE_EVERY - 1) % len(f["uses"])])
        start = (day - 1) * FILLER_PER_DAY
        filler = [FILLER[(start + j) % len(FILLER)] for j in range(FILLER_PER_DAY)]
        # interleave the work with general tasks, as a real day would
        mixed = []
        for i in range(max(len(work), len(filler))):
            if i < len(work):
                mixed.append(work[i])
            if i < len(filler):
                mixed.append(filler[i])
        out.append(msgs + mixed + ["Thanks, that's it for today."])
    return out


def key(day: int) -> list:
    """The exam at the end of `day`: every probe on what was said by then."""
    items = []
    for f in FACTS:
        now = _day_of(f, day)
        if now is None:
            continue
        idx, acc = now
        older = [a for _, _, a in f["history"][:idx]]
        changed = idx > 0
        for j, (scen, prompt, extra) in enumerate(f["probes"]):
            if extra.get("since", 0) > day:
                continue
            item = {"id": f"{f['id']}-{j}", "fact": f["id"], "prompt": prompt}
            if scen == "ask":
                item["scenario"] = "latest" if changed else "remember"
            else:
                item["scenario"] = scen
            if "accept" in extra:
                item["accept"] = list(extra["accept"])
            elif "by_value" in extra:
                item["accept"] = list(extra["by_value"][acc[0]])
            elif extra.get("all_value"):
                item["all"] = list(acc)
            elif acc and scen != "preference":
                item["accept"] = list(acc)
            elif acc:
                item["accept"] = list(acc)
            if "all" in extra:
                item["all"] = list(extra["all"])
            if "checks" in extra:
                item["checks"] = dict(extra["checks"])
            reject = list(extra.get("reject_always", []))
            if changed and "by_value" not in extra and not extra.get("all_value") \
                    and "accept" not in extra:
                cur = {a.lower() for a in acc}
                reject += [a for o in older for a in o if a.lower() not in cur]
            if "by_value" in extra:
                reject += [a for o in older for a in extra["by_value"][o[0]]]
            if reject:
                item["reject"] = reject
            items.append(item)
    for d, _, q, acc in ONE_OFFS:
        if d <= day:
            items.append({"id": f"oneoff-{d}", "fact": f"oneoff-{d}", "scenario": "one-off",
                          "prompt": q, "accept": list(acc)})
    return items
