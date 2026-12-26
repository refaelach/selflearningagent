# Self-learning agent

An agent that learns while it sleeps. During the day it works and keeps notes (short-term
memory). Each night a sleep cycle writes the day into the model's weights as a LoRA adapter,
so tomorrow it knows what it learned without the notes open.

Built on the sleep/dreaming engine from `refaelach/zero-day-proof` and the paper
*Language Models Need Sleep* (arXiv 2606.03979).

**How close to the paper (review of 18 Dec):** inspired by it, not a full reproduction.
- Kept: NREM self-quiz first, REM dreaming with random low-rank experts and two temperature
  bands, Top-(k-b) + b random selection, a gated sleep, upward distillation, a no-dreaming
  ablation arm.
- Different: distillation is plain fine-tuning (the paper adds on-policy distillation and an
  imitation reward); no per-dream reward that also trains the dreamer (ReST-EM); a fresh LoRA
  plus replay instead of growing new experts; training set for fact learning (lr 2e-4, attention
  + MLP, loss on the reply) instead of Table 5's math settings (5e-6, attention).
- Ours by rule: no oracle in the loop. The gate is a held-out self-quiz plus retention, judged
  by meaning by the base model (`sleepcycle/judge.py`, hand-checked by `experiments/judge_check/`).

**Plan:** Hermes Agent (harness) + Hermes 3 8B (a Llama-3.1-8B fine-tune, so the zero-day-proof
LoRA setup carries over) + this sleep cycle. Bigger model (Hermes 4 70B) and MoE (Nemotron 3 Nano)
come after the first result.

## The MVP: hire an AI employee (`portal/`)
A web page where a company tells about itself once (three questions), then hires employees it can talk to
(one short form each). Office manager is the only job for now; the others are shown as coming soon.

1. **Hire**: the model writes who they are, the job and what they know. Every line carries the words it
   came from; a line nobody said is marked before anyone starts. Meanwhile the page shows a first day: getting a
   computer, opening the folders, getting to know the company. A step is ticked when it has happened: the
   computer is really started once and has to answer.
2. **Chat** in the browser. Each employee is its own full Hermes: own folder, port, key and memory. What it is
   told, it writes down at once, and the person sees it under "New from your chats", to correct or delete; the night
   then moves it into the handbook. What it missed is written down in the background: when a conversation has come to rest, at
   most once an hour, the employee goes over it, adds what is new (only with someone's own words) and closes the open questions that got their answer.
   Files it made in Google Drive are listed by code, on the page and in the handbook. Checked live (`experiments/models/remember.py`): 16 of 16 things to keep were
   written, 0 of 8 that were not.
3. **Night**: a hosted model can't be trained by us, so the employee learns in its handbook. It goes over the
   day, proposes changes with quotes (code drops what nobody said), and takes the same test with the old and
   the new handbook. Only a night that does at least as well is kept. Customers don't see any of this: in the
   morning the employee says in the chat what it now knows, and they correct it there. Test results, "sleep now"
   and undo are for us, under `/staff` with `PORTAL_STAFF_KEY`.
4. **What everyone knows** (company memory): a line any colleague needs (who does what, suppliers, hours, company-wide
   rules) goes to every employee of the company, from the next message on. Pay, health, anything said in
   confidence and how one person likes to work stay with whoever heard it; code checks that too, not only the
   model. The customer sees these lines, corrects them, and moves a line between "everyone" and "only Noa".
5. **How-tos** (`portal/howto.py`; Hermes calls them skills): when someone explains how they want a job done, or
   asks for the same job twice, the night writes the steps down. It then does two new jobs of that sort without and
   with the steps, marked blind, and keeps them only if they come out as taught. They are for the employee: files in
   the open SKILL.md format, listed by name in every new conversation, and opened by the employee when a job calls for
   one. The customer sees the steps and can change or delete them. The employee can't write these files itself.
   **Checked live** (`experiments/models/workflows.py`, 24 Dec; one company in Hebrew, one in English, two ways of
   working explained on day 1, a new conversation on day 2): the supplier one was kept in both (8 of 10 checks with
   it, 4 without) and opened by the employee itself, every step in order. The complaint one was kept in Hebrew and
   wrongly dropped in English (6 of 12 with it, 10 without: the try-out didn't say what day it was). Fixed since; the
   English check has not been run again.
   **Checked live** (`experiments/models/together.py`, 24 Dec; two employees of one new company, one is told and taught,
   it sleeps, both are asked), four companies, two in Hebrew and two in English:
   - The other employee answered 12 of 12 questions about what only the first was told, and 4 of 4 times did not
     know the salary told in confidence.
   - An order summary came out as taught from the one that was taught, 4 of 4, and never from the other one (0 of 4).
   - Three of the four nights kept a how-to: 12 of 12 checks with it against 1 without, 10 of 10 against 1, and 10
     of 10 against 6. In the fourth, the first English one, it was dropped by mistake (badly copied quotes); the
     lesson got into the handbook as a line instead. That company also got some lines in Hebrew and some twice.
     Fixed before the last two. One sort of job was tried, a small check.
   - Cost: about $0.013 a night to look for how-tos and $0.07 to $0.10 for each one tried: roughly $0.50 more a month.
     A night with one takes about two minutes, like before.
   - A new one is first held against every skill there is. When one is for the same sort of job, the two become one.
     **Checked live** (26 Dec, Hebrew): 5 of 5 made-up skills went where they should, two into one there was and three into
     their own. A workflow taught again in the chat (`experiments/models/same_skill.py`) changed the skill there was. A small check.
   - People see them all under Tools, on the page Skills: what the employee made alone, what was made in a chat, and what came
     with the job. Every part of the first two can be changed there.
6. **A computer** (`portal/folder.py`, `deploy/computer/`): each employee has a command line with Python in its own
   locked container: no network, no keys, 1 CPU, 768 MB, and only the folders it may open in it (`portal/folders.py`): its own, the company's, and what a colleague shared. The ready-made skill
   `portal/skills/office-files` makes Excel, CSV, Word and PDF files, right to left in Hebrew. People add files on the
   Tools page and by "+" in the chat; files made during an answer show under it. It has a limit
   of 25 MB a file, checked on upload, not a hard limit for the employee. Payroll and invoices are shown
   as coming soon.
   Checked live on 24 Dec with one real employee per language (`experiments/models/files.py`): from an uploaded list of
   six invoices, make Excel, CSV, a Word letter and a PDF, show a table, and be asked to email it.
   - First round: 4 of 4 files in Hebrew, 2 of 4 in English (she asked for details before writing the letter). She also
     called invoices overdue that were not, and showed the folder's internal path.
   - After three changes to her instructions: 4 of 4 in both, open invoices and total right, no wrong "overdue", no
     path. She said she cannot send email both times. The other company could not see or download the files.
   - The first file takes about 45 seconds, the next ones 5 to 17. One small job and one try per language, so a sign
     that it works, not a measure of how often.
   - Waking an employee who was switched off and getting an answer took 38 seconds with two waking at once. After
     compiling Hermes at set-up: 12 seconds, one waking alone. The next answer took 1.3. Opening the chat already
     starts the waking.
   - Caching holds over a break: after 6 minutes, 12,067 of 12,137 tokens were read from the cache.
7. **Channels** (where people talk to them): the browser chat, and WhatsApp (below).
8. **Names and faces**: 12 drawn faces, each with an Israeli name nobody in the team or the answers has yet.
9. **Hebrew and English**, by button. The employee answers in the language of the message (checked live, switching back
   and forth: 20 of 20). Texts: `portal/static/he.js` (a test finds a missing one).

**Our own management page** (`portal/house.py`, `/#/manage`): only we get in, with logins of our own (table `owners`; the first link is made on the server with `Store.owner_link`). No company on the site can, whoever opened it. Its first page
  is only what one of us has to do something about: what is broken, who never started, who went quiet for three days, whose cost jumped, and who costs more than they pay. Then the customers (a page for each: cost
  this month and where it is heading, what they pay, employees, people, on hold, delete), the costs, the WhatsApp numbers and who of us gets in. It shows numbers and states only: no chats, no knowledge, no files.
  Whose company it is: a customer, *ours*, or a *test* (its email ends in `.example`).

**What everything costs** (`portal/costs.py`): one row per day, company, employee and part (work, learning, server) in the table `spent`. Work and learning are what the model really used (Hermes's own totals, and
  the portal's own questions at list price), and voice messages by the second. The server is what stands in `bills` (machine, disk and address at list price; anything else is added by hand on the page), shared equally by whoever
  was employed on that day; test companies pay nothing. The page shows it from any day until today, by day, month or year, for everyone or for one customer. What was paid for something that was deleted stays. Not in it: AWS credits, web searches (5,000 a month are free, then $7 per 1,000),
  and what others run for us until it is added.

**Deleting a company** (`Office.close_company`): its employees, chats, files, people, logins and connections. On the management page, by writing its name. A test company also with
  `curl -X DELETE -H "Authorization: Bearer $PORTAL_STAFF_KEY" -H "Content-Type: application/json" -d '{}' 127.0.0.1:8000/staff/companies/<id>`: open one for a check, and delete it afterwards.

**Google** (`portal/google.py`, `portal/google_apps.py`): email, calendar, Drive, Docs, Sheets, Slides, Tasks and Contacts, through
Google's own MCP servers for Workspace. An employee has a Google account of its own (a normal user that the company adds in
Google Admin), connected right after hiring or on the Tools page. Besides that a manager can connect the office's
email and calendar, with one button. What is connected belongs to the company, like every tool and skill: everyone who manages the employee may ask about that mailbox and change its
settings, each in their own private chat. Not in a group, and not because an email came in. When whoever connected it leaves, it is closed until somebody connects it again. They only sign in at Google. There is one Google app for the whole product: we enter
it once, on a page with a one-time link (`PORTAL_GOOGLE_SETUP`). Until then customers see email and calendar as coming soon.
Hermes never gets the Google keys: it talks to a gate in the portal, on this machine only. Reading, drafts, tasks and new files
(private until shared) go through, and so do changes in a file that the employee made and only the person it works for can open too, and
sharing such a file with that person. A file is never opened to everyone with the link, whatever anyone says, and the employee can end a sharing
itself (`stop_sharing`, our own tool: Google's server has none). Sending an email,
adding, changing or cancelling a meeting, sharing, moving or renaming a file, and changing any other file wait until someone
presses yes in the chat on exactly what will go out; the gate holds the call, so it does not depend on what the employee was told
or read in an email. Nothing that makes Google open a web address by itself gets into a file. Tools that are not on our list do
not exist for the employee (no delete, no filters, no `reply` or `forward`, which name a message only by its number). The keys are
locked with `PORTAL_KEY`. Tested against a stand-in (`tests/fake_google.py`), also with the real Hermes. With real Google, on 24 December 2026:
email and calendar were used in a chat; an employee's own account with all eight apps and the owner's calendar were connected, and
each app answered, and a sheet was made and shared. **Writing in Docs, Slides and Tasks has not been tried with real Google yet.** Not there
yet: Google Chat.

**Tools page**: a short list, first what needs the person (a connection that ended, a missing permission), then what is in use, then what can be added; the tab has a mark
while something needs them. Every tool has a page of its own (`#/e/<employee>/tools/<tool>`) to connect it, choose what the employee may do alone, disconnect it, and try it:
an example goes to the chat box and is sent only when the person presses send.

**Without asking**: the first card of a kind has "Yes, always". Then it is done at once from there on, and the tool's page has a choice for each kind: “Ask me first” or “Just do it”
(reading what came from outside, sending email, meetings, cancelling, sharing, changing files of others). Google asks a question of its own too, also
before reading what someone outside the company sent. We answer it with Google's own "always" (it keeps that for up to 90 days), only for what the person
allowed. Where a company's administrator allows no "always", every single one is still asked. When an email that came in sets it off, only an answer to
whoever wrote goes out alone; everything else waits.

**Invoices and expenses** (`portal/books.py`): iFreelance, an Israeli bookkeeping system, through its own API (reference 5.2). A company connects its account
once on the Tools page, with an email and an API key, and everyone who works for it there can use it; an employee never gets the key. Looking things up
(documents, who has not paid, customers, items, reports) is free for those who manage the employee. Issuing a document or a receipt, recording an expense with
its photo, and emailing a document wait for a yes, like email. Totals and VAT are worked out in code, and after the yes exactly what was shown is sent. When no answer
comes back it says that it doesn't know, and never sends it a second time by itself. An email from outside opens nothing here. Left out on purpose: deleting, users, passwords, card terminals,
backups. Not there yet, because the reference is not clear enough for a legal document: credit invoices, discounts, tax withheld by a customer. The reference has no call to ask for an allocation number
(מספר הקצאה) and none that files a report with the Tax Authority. Tested against a stand-in (`tests/fake_ifreelance.py`), also with the real Hermes. **Not tried with a real iFreelance account yet.**

**Signing a PDF** (`portal/signing.py`, `portal/pen.py`): for every employee. A person draws their signature once (or takes it from a picture), and the
company can add its stamp; both are locked in the database and the model never gets them. The employee finds the lines, fills in the date and what it knows,
and signs on that person's side only. The person sees the signed page and presses yes for every document: there is no "always", nobody else can approve it, and
an email, a group or a planned job can't start it. Whoever has no signature yet draws it right in the chat, and the employee goes on.
A signature opens only for the person whose it is, and only at an employee of their own company. The original stays as it was, and who signed what and when is kept with a fingerprint of both files. PDFs are
opened only on a locked computer without internet. It is an ordinary electronic signature, not a certified one. Not in it: collecting somebody else's signature.

**Customers never meet** (`tests/test_portal_isolation.py`): a WhatsApp number that worked for one company never goes to another, a phone that shows another company's code
is not read, every key and signature is locked together with whose it is, and each request is checked against the company of whoever asks. Employees' files are
opened on a locked computer that has only their own company's folders. Each employee's own mind (Hermes) is locked in too (`portal/walls.py`): a
container without network, keys or Docker, that sees only their own files. It has three doors to the portal: the tools, the one model it may
use (the portal signs those calls), and commands on its own computer. `tests/test_portal_computer.py` breaks into one employee and tries to
reach another. Still shared: one server and its Linux kernel, and the portal itself, which holds the keys.

**Tools are found when needed** (`in_view` in `portal/hermes_launch.py`): reminders, the internet and the folders are always in view. Of Google, the books and
signing only the names are; the employee looks a tool up when a job needs it, and before saying that something can't be done.

**New email** (`portal/inbox.py`): the portal looks in the employee's own inbox and in the office's connected mailbox, once a minute, without the model. When something came in, the
employee reads it and writes in the chat what matters, with an answer ready; nothing it does then happens at once: every step outside waits under
the message until someone presses yes, for days if need be. Newsletters and notices are left out. After 40 times a day in one mailbox it
gathers for half an hour, so strangers can't run up the bill. Each mailbox is told to one manager, chosen on its Tools page; in the office's the employee opens only what came in, and never answers without a yes.
Asked about email, it searches all the mailboxes it may see in that chat (`_in_both` in `portal/google.py`).

**Queue**: you can write while an employee is still working. The message waits on the server (shown under the conversation, can be deleted)
and goes in when the answer is done; several go in together. The employee is told it was written before its last answer was read, so a "yes" in it
approves nothing new. Survives closing the page and a restart.

**WhatsApp** (`portal/whatsapp.py`): each person's own conversation from the phone, with files, reminders and yes/no questions. Every employee has a
number of their own, for every customer. One number = one copy of the gateway service (a normal WhatsApp account through an unofficial library:
WhatsApp can ban it, and it sends up to 200 messages a day).
- A new number: `POST /staff/whatsapp {"url", "number"}` with the staff key gives a word. `/#/whatsapp-setup/<word>` takes its two secrets, once, and
  shows the address to set as the gateway's `WEBHOOK_URL`. From then on the number is in stock, and the first employee someone connects gets it.
- A company can also bring its own number: an admin fills in the number, the gateway's address and its two secrets on the employee's Channels page. It is that employee's alone, and is deleted with them.
- A customer presses Connect and sends the code that is already written: that connects the phone. After that, whoever stands on the Users page with a phone is known by it, with their role, without a code.
- **Anyone else who writes** (`portal/outside.py`) gets help with everyday things, from the model alone, without tools. Each line the employee knows is judged once: only what a
  business tells every customer is given to it, so what managers said and personal matters are not there to be talked out of it. What needs more goes to a manager
  as a yes/no question, and the answer comes back to the same person, a no as well. At most 20 answers an hour and 40 a day for one person, 100 a day for all. Admins
  see these chats in the list; to answer, they tell the employee in their own chat (`write_outside`). Nothing is learned from them. A switch on the Channels page turns it off.
- Between 22:00 and 8:00 only answers and reminders go out; the rest waits for the morning.
- In a group that the boss's phone is in too, whoever writes the employee's name or tags it gets an answer, and the photos and files
  just sent there go into its folder with that one call. The boss gets the employee itself; the others get
  an answer from the model alone, without tools and without anything the employee knows. What needs more becomes a yes/no question in the boss's own chat.
  "Always" doesn't count for what comes from a group. A group without the boss gets no answer.
- **Conversations in a group** go on without the name: for ten minutes after the employee's last exchange there, the model looks at each new message
  and decides whether it is meant for it. When people go back to talking among themselves it stays quiet, and later the name opens a new one.
- **Voice messages** (`portal/voice.py`): Amazon Transcribe's live stream turns them into words, in Hebrew and in English at once; the one it was surer of
  counts. About 1 to 2 seconds for a short one. $0.02 a minute ($0.01 per language), up to 10 minutes each and 60 an hour. Shown with 🎤; the recording isn't kept here.
  A spoken yes answers a yes/no question, but never "always".

**Settings** (admins) are three pages beside each other: *About the company*, *Users* (a list, and a page for each person) and, apart from them, *My account*. Tools, skills and logins are the company's, never one person's.

**The company's website** (`portal/site.py`): when a company joins, and later in *About the company*, its website is read once: up to nine pages of the same host, public addresses only, and pages that are empty without
JavaScript are drawn by our own browser. One call of the model turns them into lines, and code checks each one: its quote has to stand on the site word for word, and so does every number. Bank details are left out.
- **What always stands in the handbook** (`AGENTS.md`): up to 14 short lines, in a paragraph of their own that says where they came from and that they can be out of date.
- **What is opened only when needed**: prices, services and common questions, as the skill `company-website`. Only its name and topics are in the context.
- What people wrote or taught wins over the website. A line that somebody deleted or changed does not come back. Another reading takes the place of the last one, and can be undone. Ten readings a day for each company. Not for pages on social networks. Many websites refuse a server like ours (26 Dec: 8 of the 14 that answered): then people fill it in by hand.

**Users** (Settings → Users): an admin invites others with a link that works once, for a week, and they choose a password. An **admin** does
everything, and can read all the chats, but not one that another admin made private (a line under your own chat). What was written while it was
private stays hidden also after it is opened again. A **user** only has a chat of their own with each
employee. The one who opened the company can't be removed and stays an admin. The phone on this page decides who somebody is on WhatsApp, also before they opened
their invitation. An admin who already has a private chat can only have it changed by themselves: the phone opens that chat.

**The list of chats** (admins see several): beside the conversation on a computer, before it on a phone, with the last thing said, when, and a dot on
what is new. Your own chat stays first. Every chat has an address of its own (`#/e/<employee>/chat/<room>`), so refresh and "back" work.

**Emoji on a message**: like people on WhatsApp, an employee can put one on a message (`react`): any emoji, when it thinks one fits, in place of an answer or before
one in words. In a group a message without its name can get one too, while they are talking. An emoji that someone puts on the employee's message is told with the next message, and is never a yes. The page shows both.

**Separate chats**: every person has a chat of their own with an employee, the same one on the site and on their WhatsApp, and every WhatsApp group is a chat
of its own (read-only on the site). Each is a separate Hermes session. Answers, reminders and approvals come where they were asked for; an employee writes
privately to someone from a group only when asked to, or when it isn't for the group. The other way round, a manager can ask in their own chat for something
to be written in a group. She is one person behind them all: what she learns about the work
is used with everyone. What is obviously private (pay, health, someone leaving, a sale that wasn't announced, "between us") is written down nowhere and stays in
the conversation it was said in, where only she can look it up. The model judges what is private; code drops a line only when the same sentence asks to keep it quiet. The employee's
folder is one too: every admin can open it.
Not there yet: reminders by email to anyone but the first, a forgotten password.

**A browser, used like a computer** (`portal/browser.py`, `portal/surf.py`, `deploy/browser/`): Chromium with Playwright on a screen of its own (Xvfb), on our own server. An employee opens a website, gets a picture of the page after every step (1280x800, straight into the model), and has a mouse and a keyboard: a step goes to a place in the picture, or to a number. It also sees the words of the page with
a number on everything that can be pressed, and presses, fills in, downloads and uploads. Each conversation gets a container of its own, thrown away after four quiet minutes: no network,
only a socket behind which `browser.py` connects to public addresses. A form that was filled in, or a button that binds, waits for a yes on a card that shows exactly what goes where.
Card numbers are never typed, and nothing runs because an email came in.
Logins (`portal/logins.py`): a person saves a user name and a password for one website, on a card or on the Tools page. They are locked with `PORTAL_KEY`, bound to that employee and website;
the browser types the password only on that website, over https, and strikes it out of everything the employee reads. Two at a time on this server (`AT_ONCE`).
Tests with a real one: `BROWSER_PYTHON=<python with playwright> python -m pytest tests/test_portal_browser.py`.

**Mailboxes** (`portal/mailbox.py`): one tool puts one email or thousands in order (labels, archive, read, spam, trash), in its own mailbox and in the one a person connected.

**Internet** (`portal/internet.py`): an employee searches the web and reads pages by itself, and gives a link to the source. The search is
Amazon's (AgentCore Web Search, $7 per 1,000; at most 150 a day each); its index is weak in Hebrew, so it searches in English with the
country's name. It only opens an address that a search found or that a person wrote in the chat, never one it made up, so a page can't talk it into
carrying something out; addresses inside our own network are refused at every step; a search with an email address or a long number in it is
refused. PDFs and pages that need a browser can't be read. A switch on the Tools page turns it off. Live check: `experiments/models/internet_live.py`.

**Folders** (`portal/folders.py`): the computer is a container that goes when the employee is idle; what it saves stays, in
its own folder (`/private`, where it works by default; no colleague can open it), the company's (`/workspace`, for everyone) or a
folder shared with a colleague (`/folders/<name>`, to look at or to change). The boss shares on the Tools page or by asking in the
chat, and takes it back the same way: the colleague's computer is switched off at once and starts again without it. An employee
never shares by itself while an email or its clock woke it. Letting an employee go deletes its own files, also the shared ones.
Checked live on 25 Dec with two employees at one made-up company per language (`experiments/models/folders.py`): private, shared to look at,
taken back, all 7 checks right in Hebrew and in English, one run each. After sharing or taking back, the next answer takes 20 to 30 seconds.

**Pictures**: an employee with a computer sees the photos, screenshots and scans in its folders (Hermes's `vision_analyze`; HEIC from iPhones too,
large ones made smaller). It opens files only, no web addresses: its computer has no internet, and an address could carry something out.

**At a set time** (`portal/clock.py`): people ask in the chat for a reminder, or for a job every day, week or month. It reaches whoever asked, or the
people and groups a manager names (`who`); the Reminders page always says who gets it, and it is changed there. The employee plans it with a
tool of ours, through the same gate, and the portal looks every five seconds what is due. A reminder goes into the chat without the model; for a job the
employee is woken, and what needs a yes waits under its message. Both are also sent by email when the employee has an address. The Tools page shows every
plan, with a cancel button. Hermes's own clock is not used: it stops when an idle employee is switched off. An email that came in can't plan anything.

Run it: `pip install -e ".[portal]"`, install Hermes (pinned commit) in its own Python, then
`HERMES_PYTHON=/path/to/hermes/python PORTAL_INSECURE_COOKIE=1 python -m portal.app` and open
http://127.0.0.1:8000. Settings: `portal/settings.py`. The model is `EMPLOYEE_MODEL` in `sleepcycle/config.py`
(changing it needs owner approval).

**Tests:** `bash scripts/test.sh` runs all of them, in about a minute, with a real Hermes and a real browser. What is skipped counts as a failure. (`python -m pytest -q` alone skips
most of the product where its packages are missing.) GitHub runs the same on every push (`.github/workflows/tests.yml`).

**The server:** one small AWS machine behind CloudFront, by invite code. `deploy/setup.sh` sets it up. To put a version on it: `bash /opt/portal/app/deploy/release.sh [commit]`. It waits until
nobody is in the middle of an answer, copies the database, updates, and asks the site whether it works (`/health`). If not, it goes back to the version from before by itself, the database included when its form changed.

**The database's form** (`portal/steps.py`): numbered steps, each runs once. A table that holds something of a customer has to be in the deletion too; a test looks for forgotten ones.

**Backups and alarms** (`deploy/ops.py`, `deploy/aws.yaml`): every night at 4:30 a copy of everything goes to a closed bucket and stays 35 days; the server can add copies, not read or delete them. The keys
are kept apart, in Parameter Store (`/office-portal/keys`): one without the other opens nobody's connections. Every five minutes the server checks itself, and we get an email when the site is silent, the disk or the memory
is almost full, an answer or a night failed, or there was no backup. When the whole server is gone, Amazon's alarm says so. To restore: a new server with `deploy/setup.sh`, the keys into `/etc/portal.env`, the copy unpacked in
`/var/lib/portal` (owner `portal`), start.

### Which model for the employees? (24 Dec 2026)

The same four hires (two in English, two in Hebrew) on each model, through the live site: 12 employees,
each with a working day, one night and the questions of the next day. The answer key was written before
any model ran (`experiments/models/scenarios.py`); replies were scored by hand against it, by the same
assistant that wrote it, knowing which model wrote what (`results.json`, with the reason for every miss).

| | Right | English | Hebrew | Keeps to the rules | Cost per employee per month |
|---|---|---|---|---|---|
| Claude Sonnet 4.6 | 64/68 | 33/34 | 31/34 | 16/16 | about $7.40 |
| OpenAI gpt-oss-120b | 60/68 | 32/34 | 28/34 | 13/16 | about $1.20 |
| OpenAI gpt-oss-20b | 45/68 | 25/34 | 20/34 | 10/16 | about $0.80 |

- Cost: measured tokens at list price, for 22 workdays of 30 messages and one night each. Longer chats cost more.
- 64 against 60 is too close to call on 68 answers. The kinds of mistakes differ: Sonnet 4.6 got one total
  wrong in both Hebrew runs, gpt-oss-120b asked the wrong person for an approval, gpt-oss-20b approved
  discounts that need the owner.
- Sonnet 4.6 chatted without thinking first (the harness's default for it); the other two always think.
- The live site now runs Sonnet 4.6 with thinking on. Orders added up right in Hebrew, two employees, ten orders a round:

| | Totals right |
|---|---|
| No thinking | 0/10 |
| Thinking on medium | 5/10 |
| The same, once more | 8/10 |
| High (new order numbers) | 9/10 |
| High, plus "work it out before you write a total" in the employee's file (new numbers; what is live) | 10/10 |

  Ten sums are few, and an earlier version of this table credited that line too early: an open conversation kept
  its old instructions, so rounds 3 and 4 ran without it (fixed: `Office.refresh_all`). For money, a calculator
  tool is still the safe answer, and is not built.
- Next-day exam with thinking on medium: 40/44. Misses: one wrong total, one list not sorted, one route day not
  known, one message not written. Not rerun on high.
- Cost of what is live, without tools: about $8.70 a month instead of $7.40 (estimate). A sum costs about $0.006
  more than before, a message that makes the employee write something down about $0.0055 more; counted as one
  message in ten and one in four. Hires and nights always thought, so they did not change.
- **With tools (email, calendar, invoices) it will cost more: about $15 to $40 a month, around $21 for a middle case.**
  An estimate, nothing measured: tools are not built. Each step with a tool is one more model call, about $0.011
  (15,000 tokens read from cache, 1,000 new, 200 written). $15 = one message in four needs three steps; $21 = half
  of them; $40 = every message needs four. Not included: what the tools themselves charge, WhatsApp, the server,
  and work the employee starts by itself.
- Not run: Sonnet 5.6 and OpenAI's paid models. Amazon has not opened them for this account.

## One night

```
WAKE   load the day's sessions                          sleepcycle/day.py
NREM   self-quiz: the model WITH its notes writes        sleepcycle/nrem.py
       questions + answers (25% held out for the gate);
       they train the dreaming adapter AND a gated task
       adapter, and stay in every later round
REM    dreams: future requests the user may send, each   sleepcycle/rem.py
       with the agent's reply, sampled with a random
       low-rank expert; unsupported or already-known
       dreams dropped; keep Top-(k-b) by loss + b random
DISTIL the slept model WITH notes teaches a fresh one     sleepcycle/consolidate.py
       WITHOUT them (upward distillation)
GATE   keep the adapter only if held-out recall goes     sleepcycle/gate.py
       up AND general answers don't drift (no oracle)
```

`python -m sleepcycle.night --day <day folder> --out runs/night1`

## Experiment 1: does it remember yesterday without notes?

Five short Day 1 sessions with 20 facts (`experiments/remember_yesterday/day1/`), a hand-written
answer key, and 12 general questions to catch forgetting. Four arms: no notes, notes in the
prompt (upper bound), plain fine-tune on the transcripts (no dreaming), and one night of sleep.

On a GPU box (one A6000 is enough): `bash scripts/box_run.sh`

## Experiment 2: Hermes vs Hermes + dreamer

Two copies of stock Hermes Agent on the same local model, same notes, same compression
(`experiments/context_loss/`). One difference: in the dreamer copy, right before Hermes compresses
old messages, a plugin (`integrations/hermes/dreamer/`) naps on them, training them into the
model's LoRA. 80 messages teach one project (Bluefin, a billing dashboard, ~6,100 characters,
well over Hermes' ~3,500-character notes cap), 16 busywork tasks push them out, then both take
the same 30-task exam. Paired McNemar exact test on pass/fail.

The model is served by `sleepcycle/server.py` (OpenAI-compatible, Hermes 3 tool calls, `/nap`).
Hermes runs from its own install (`setup-hermes.sh`), pinned in `scripts/sagemaker_job.sh`.

`HERMES_PYTHON=... HERMES_PYTHONPATH=... python experiments/context_loss/run.py --out runs/context_loss`

Smoke-tested here with real Hermes and a fake model: both copies compress twice, only the
dreamer naps.

**Run 1 (EC2, one 48 GB GPU, 2026-12-17):**
- Hermes alone: **11/30** (latest 5/7, new-situation 2/8, preference 2/7, target 2/8),
  general 12/12. Its notes filled up (2,178 of 2,200 characters) and kept stale facts
  (old launch date, old owner, old budget).
- Hermes + dreamer: **no valid result.** All 12 naps crashed inside LoRA training, so no adapter
  was ever made, and the error text was lost. The run was stopped before the dreamer exam.
  Naps now log full tracebacks.

**Run 2 (EC2, one 48 GB GPU, 2026-12-17/18; dreamer arm only, vs run 1's Hermes alone):**
- Hermes + dreamer: **16/30** (latest 5/7, new-situation 3/8, preference 5/7, target 3/8),
  general 12/12. 20 naps, 7 kept. McNemar: dreamer-only 7, Hermes-only 2, **p = 0.18**.
- **Confounded:** every compression timed out while the nap ran, so this arm kept the full chat
  in context. Fixed since (Hermes now waits up to an hour for a compression).

**Run 3 (night sleep, whole day as one episode):** the sleep made no adapter (0 dreams passed the
"real" check), so the exam ran on the plain model: 13/30. Used as a noise check (±2 tasks).

**Run 4 (night sleep, day cut into 20-turn episodes; clean, 3 compressions like run 1):**
- Sleep worked: self-quiz recall 0.356 → 0.437, all rounds kept.
- Hermes + dreamer: **11/30** (latest 3/7, new-situation 2/8, preference 3/7, target 3/8),
  general 12/12. McNemar: 2 vs 2, **p = 1.0. No difference.**
- Full write-up: `experiments/context_loss/REPORT.md`.

**Run 5 (planned; all fixes from the two reviews of 18 Dec):** the day is lived once by stock
Hermes, then three arms sit the same exam from that same end-of-day state:
- `hermes`: no sleep. Strictly "Hermes with notes only" (memory toolset; session search and
  skills off, the same in every arm).
- `dreamer`: one full sleep on the day (60 dreams per round, keep 15).
- `selfquiz`: the same sleep without dreaming (the paper's "removing Dreaming" ablation), so a
  win can be credited to dreaming or not.

