"""Hiring: a few questions, and the model writes everything a new employee needs from the answers."""
import json
import re
from pathlib import Path

from portal import howto, knowledge as k, site
from portal.brain import Shape
from portal.folders import mounts
from portal.store import called

# Not asked with the company: a name and what they do belong to a person, on the Users page.
YOU = {"id": "you", "ask": "What's your name, and what do you do at the company?"}
# Asked once, when the company joins.
COMPANY = [
    {"id": "business", "ask": "What does your company do?",
     "hint": "a dental clinic in Haifa, 3 dentists, about 40 patients a day", "long": True},
    {"id": "people", "ask": "Who works there, and what does each one do?",
     "hint": "Dana at the front desk, Omer the accountant", "long": True, "skip": True},
]
# Asked for every employee.
QUESTIONS = [
    {"id": "job", "ask": "What job are you hiring for?", "hint": "office manager", "long": False,
     "soon": ["Payroll", "Customer service", "Bookkeeping"]},
    {"id": "week", "ask": "What will they do in a normal week?",
     "hint": "order supplies on Monday, chase unpaid invoices, plan the shifts", "long": True},
    {"id": "way", "ask": "How do you like things done? Anything they must never do?",
     "hint": "orders over 2,000 need my OK, never give out patient details", "long": True, "skip": True},
    {"id": "name", "ask": "Who is joining you?", "hint": "Name", "long": False, "skip": True},
]
LIMIT = 4000
# The one job there is for now. The others are shown as coming soon.
JOBS = ("Office manager", "מנהלת משרד", "מנהל משרד", "ניהול משרד")
# Face number (static/faces) and the names that go with it, English and Hebrew.
PEOPLE = {1: ("Noa נועה", "Michal מיכל"), 2: ("Itai איתי", "Eitan איתן"), 3: ("Tamar תמר", "Hila הילה"),
          4: ("Omer עומר", "Yonatan יונתן"), 5: ("Shira שירה", "Efrat אפרת"), 6: ("Amir אמיר", "Nadav נדב"),
          7: ("Yael יעל", "Rona רונה"), 8: ("Daniel דניאל", "Guy גיא"), 9: ("Maya מאיה", "Liat ליאת"),
          10: ("Avi אבי", "Moshe משה"), 11: ("Adi עדי", "Eden עדן"), 12: ("Yoav יואב", "Gil גיל")}


class Line(Shape):
    text: str
    quote: str
    everyone: bool


class Files(Shape):
    name: str
    job_title: str
    company: str
    job: str
    character: str
    facts: list[Line]
    rules: list[Line]
    preferences: list[Line]
    about_the_boss: list[str]
    first_message: str
    ask_first: list[str]


SYSTEM = """You set up new AI employees for small businesses. From an owner's short answers you write what \
the employee needs on day one. Write in the language of the owner's answers.

- name: the name the owner gave. If none, a common first name that fits the language. In a language with \
grammatical gender, such as Hebrew, the employee speaks about itself in the gender that fits the name. \
Hebrew is the everyday Hebrew of an Israeli office, never formal or translated.
- job_title, company: short. company is the name you get, as it is; if there is none, a plain description such as \
"the dental clinic".
- job: what they are responsible for and what a normal week looks like, 60 to 120 words, addressed to the \
employee as "you".
- character: how this employee works and speaks, 50 to 90 words, addressed as "you". Specific to this job and \
this business. No slogans.
- facts: what is true about the business, its people and its suppliers. rules: how things must be done, and what \
must never be done. preferences: how someone likes things. One short sentence per line, each understandable by \
itself, with names instead of "she" or "they".
- Every line has a quote: the exact words of the owner's answer it comes from, copied letter for letter. Only \
write lines the answers support. Do not add usual practice, laws or numbers from your own knowledge.
- everyone: true when any colleague would need the line to do their work right: what the business is, its hours \
and addresses, who does what, suppliers, rules for the whole company. false when it is only about this \
employee's own job, and always false for pay, health and anything private.
- What the company's other employees already know, when you get it, is known to this one too. Don't write it again.
- about_the_boss: one to three short lines about the person who is hiring, only from the answers.
- first_message: the employee's first chat message to the person hiring: who they are in one sentence, then one \
useful question. Under 45 words.
- ask_first: up to three things the employee most needs to know that the answers don't say, each as one short \
question to the owner that asks for one thing only."""


def boss(e: dict, who: str = "the person you work for") -> str:
    """Whoever opened the company, by name, for where others write too: the person an employee works for, unless they said that it is somebody else. The name is the one on the Users page, or the one they gave at the start."""
    people = e.get("people") or []
    who = "who manages you" if who == "the person you work for" and any(p.get("boss") and not p["first"] for p in people) else who
    name = next((p["name"] for p in people if p["first"]), "") or called((e.get("answers") or {}).get("you"))
    return f"{name} ({who})" if name else who[0].upper() + who[1:]


def suggest(answers: dict, team: list = ()) -> list:
    """An Israeli name for every face, in the language of the answers, the best first: [{face, name}].
    Not a name someone in the team or in the answers already has, so nobody is mixed up."""
    told = " ".join(v for v in answers.values() if isinstance(v, str))
    he = bool(re.search("[א-ת]", told))
    words = set(re.findall(r"\w+", " ".join([told, *(e["profile"].get("name", "") for e in team)]).lower()))
    words |= {w[1:] for w in words if w[0] in "ולבהמש"}                     # "and Omer", "to Omer" in Hebrew
    used, out = {look(e) for e in team}, []
    for face, names in PEOPLE.items():
        pairs = [n.split() for n in names]
        free = [p for p in pairs if not words & {p[0].lower(), p[1]}]
        out.append((not free, face in used, face, (free or pairs)[0][he]))
    return [{"face": f, "name": n} for *_, f, n in sorted(out)]


def look(e: dict) -> int:
    """The employee's face; one hired before there were faces gets the one its number falls on."""
    return e["profile"].get("face") or e["answers"].get("face") or 1 + int(e["id"], 16) % len(PEOPLE)


def clean(answers: dict, questions: list = None) -> dict:
    out = {}
    for q in questions or COMPANY + QUESTIONS:
        v = answers.get(q["id"], "")
        v = v.strip() if isinstance(v, str) else ""
        if not v and not q.get("skip"):
            raise ValueError(f"Please answer: {q['ask']}")
        if len(v) > LIMIT:
            raise ValueError("One of the answers is too long.")
        out[q["id"]] = v
    if answers.get("face"):
        out["face"] = a_face(answers["face"])
    return out


def a_face(n) -> int:
    if type(n) is not int or n not in PEOPLE:
        raise ValueError("Please choose a face from the list.")
    return n


def write(brain, employee: str, answers: dict, shared: list = (), company: str = "") -> tuple:
    """answers -> (profile, what the employee knows). A line whose quote is not in the answers is kept
    but marked unchecked, so the person sees that it was guessed before anyone starts work."""
    told = "\n\n".join(f"{q['ask']}\n{answers.get(q['id']) or '(no answer)'}" for q in [YOU] + COMPANY + QUESTIONS)
    f = brain.ask(employee, "hire", SYSTEM, (f"<company_name>{company}</company_name>\n\n" if company else "")
                  + f"<answers>\n{told}\n</answers>"
                  + ("\n\n<already_known>\n" + "\n".join(f"- {i['text']}" for i in shared) + "\n</already_known>"
                     if shared else "") + k.write_in(" ".join(map(str, answers.values()))), Files)
    if answers["name"]:
        f.name = answers["name"]
    items, texts = [], [answers.get(q["id"], "") for q in [YOU] + COMPANY + QUESTIONS]
    for kind, lines in (("fact", f.facts), ("rule", f.rules), ("preference", f.preferences)):
        for x in lines:
            if x.text.strip() and not k.secret(x.text):
                items.append({**k.item(items, kind, x.text, "hiring", x.quote, k.said(x.quote, texts)),
                              "everyone": x.everyone})
    for q in f.ask_first[:3]:
        items.append(k.item(items, "open", q, "hiring"))
    profile = {"name": f.name.strip()[:60], "job_title": f.job_title.strip()[:80], "company": f.company.strip()[:120],
               "job": f.job.strip(), "character": f.character.strip(),
               "boss": [b.strip() for b in f.about_the_boss if b.strip()], "first_message": f.first_message.strip()}
    if answers.get("face"):
        profile["face"] = answers["face"]
    return profile, items


# Skills everyone gets: how to make a skill, and with the computer how to make files. The ones from the night and from the chat are the employee's own.
READY = {f"skills/{p.relative_to(HERE)}": p.read_text(encoding="utf-8") for HERE in [Path(__file__).with_name("skills")]
         for p in sorted(HERE.rglob("*")) if p.suffix in (".md", ".py")}


def files(e: dict, settings, work: str) -> dict:
    """Every file Hermes needs for this employee: {path in its home: text}."""
    p = e["profile"]
    return {
        "SOUL.md": k.soul(p, bool(settings.computer), bool(works_with_google(e) or looks_after(e) or looks_after(e, "mail")), e.get("internet", True), e.get("books") == "on", signs(settings), browses(settings, e.get("internet", True))),
        "work/AGENTS.md": k.handbook(p, e["knowledge"], e.get("shared", []), bool(settings.computer),
                                    works_with_google(e), e.get("google_email") or "", looks_after(e), e.get("made", []), e.get("internet", True), e.get("whatsapp", False), e.get("books") == "on", looks_after(e, "mail"), signs(settings), e.get("people", []), (e.get("told") or "", e.get("their_told") or ""), e.get("team", []), bool(looks_after(e, "tidy")), browses(settings, e.get("internet", True)), e.get("website") or {}),
        **{f: x for f, x in READY.items() if settings.computer or f.startswith("skills/skill-creator/")},
        **{f"skills/{s['id']}/SKILL.md": howto.file(s) for s in e.get("skills", [])},
        **({f"skills/{site.SKILL}/SKILL.md": site.skill(e["website"], e.get("company") or p["company"])} if (e.get("website") or {}).get("topics") else {}),
        "config.yaml": config(settings, work, p.get("tz", ""), e["id"], e["account"], bool(works_with_google(e) or looks_after(e) or looks_after(e, "mail")), e.get("folders", []), e.get("internet", True), e.get("books") == "on"),
        ".no-bundled-skills": "",          # Hermes's own skills are for programmers
    }


CHAT = ("You are writing in the chat on the company's own page. It shows paragraphs, short lists, tables, bold and "
        "links that can be pressed, and nothing else. Text that is meant to be copied and sent, such as an email, goes in lines that start with "
        "\"> \": the page puts a copy button on it. Most answers need no formatting at all.")


def computer(settings, eid: str, account: str, folders: list = ()) -> dict:
    """Commands and files of an employee happen in its own Docker container, never on this server: no network, no
    keys, not root, and of all our folders only those it may open (portal/folders.py). Hermes itself recommends this for a
    server. The container goes when the employee is switched off; the folders stay."""
    return {
        "backend": "docker", "docker_image": settings.computer, "docker_network": False,
        "docker_run_as_host_user": True, "docker_forward_env": [], "env_passthrough": [],
        "docker_volumes": mounts(settings.data, eid, account, folders),
        "cwd": "/private",             # Hermes still finds the handbook: it was started in the employee's own folder
        "docker_mount_cwd_to_workspace": False, "docker_persist_across_processes": False,
        "container_persistent": True, "container_cpu": 1, "container_memory": 768, "container_disk": 0,
        "docker_extra_args": ["--label", f"portal={eid}", "--pull", "never", "--ulimit", "fsize=200000000",
                              "--memory-swap", "768m"],
        "timeout": 120, "lifetime_seconds": 600}


def signs(settings) -> bool:
    """Can employees sign documents here (portal/signing.py)? It takes the locked computer, and the key that locks the signatures."""
    return bool(settings.computer and settings.key)


def browses(settings, internet: bool) -> bool:
    """Do employees have a browser here (portal/browser.py)? It belongs to the internet, and goes off with it."""
    return bool(internet and settings.browser and settings.computer)


def works_with_google(e: dict) -> list:
    """["mail", "calendar"], or less; [] when Google is not connected (any more)."""
    return e.get("can") or [] if e.get("google") == "on" else []


def looks_after(e: dict, app: str = "calendar") -> str:
    """Whose calendar this employee looks after, or (app: "mail") whose mailbox it can read, besides its own; "" when nobody's."""
    return (e.get("their_email") or "the person you work for") if e.get("their_calendar") == "on" and app in (e.get("their_can") or []) else ""


# Where anyone can have an address: a company can't give out new ones there.
ANYONES = re.compile(r"@((gmail|googlemail|outlook|hotmail|live|msn|yahoo|icloud|me|aol|proton|protonmail|gmx|walla)\.[a-z.]+|bezeqint\.net|"
                     r"012\.net\.il|netvision\.net\.il)$", re.I)


def spellings(name: str) -> list:
    """The name in both alphabets, as far as we know it: some write Shira to שירה. Not what is a word of its own there, as "guy" and גיל (age) are."""
    other = next((x for some in PEOPLE.values() for p in some if name in p.split() for x in p.split() if x != name), "")
    return [name] + ([other] if other and other not in ("Guy", "גיל") else [])


def address(name: str, email: str) -> str:
    """noa@company.com, for someone new at the company of this email; "" when we can't tell."""
    latin = next((p.split()[0] for some in PEOPLE.values() for p in some if name in p.split()), name).lower()
    return f"{latin}@{email.split('@')[-1]}" if re.fullmatch("[a-z]+", latin) and not ANYONES.search(email) else ""


def config(settings, work: str, tz: str = "", eid: str = "", account: str = "", google: bool = False, folders: list = (), internet: bool = True, books: bool = False) -> str:
    """Hermes settings, as JSON (which is also YAML). Everything not named here is Hermes's default."""
    return json.dumps({
        "model": {"default": settings.model_id, "provider": "bedrock", "context_length": settings.window,
                  "supports_vision": settings.claude,          # Hermes would look this up on a website; without it pictures are described by nobody
                  "base_url": f"https://bedrock-runtime.{settings.region}.amazonaws.com"},
        "bedrock": {"region": settings.region},
        # Thinks before it answers. Without it, Sonnet 4.6 wrote a total before adding it up, and got it wrong.
        # On "medium" it still skipped the thinking on short questions (experiments/models/sums.py).
        # Off: advice for programmers (finish the build, package managers, the state of Python on this machine).
        "agent": {"reasoning_effort": "high", "task_completion_guidance": False, "environment_probe": False},
        # Hermes's own hint says plain text only, and how to send files by their path. Our page shows more than that.
        "platform_hints": {"api_server": {"replace": CHAT}},
        # People answer minutes later, not seconds. With the usual five minutes the whole conversation is paid for
        # in full again after every pause; an hour costs more to keep and much less to come back to.
        "prompt_caching": {"cache_ttl": "1h"},
        "curator": {"enabled": False},         # it files away skills nobody used for a month; ours are kept by the night
        "timezone": tz,
        "terminal": {"cwd": work, **(computer(settings, eid, account, folders) if settings.computer else {})},
        # What an employee may use: remember, look up old conversations, keep a to-do list, open its
        # skills (Hermes's own way to write them is off: ours are tried first, at night or with save_skill), and work on its computer.
        # Hermes's own tools for the web stay off: ours go through the gate (portal/internet.py).
        # Hermes would stop and wait for someone to approve a command, and nobody can: our chat has no such
        # button. What a command can reach is limited by the container, not by a question.
        "approvals": {"mode": "off"},
        # No session_search: it finds what others said in their own conversation. `earlier` (portal/clock.py) looks only in this one.
        "platform_toolsets": {"api_server": ["memory", "todo", "skills",
                                             *(["file", "terminal"] + ["vision"] * settings.claude if settings.computer else []),
                                             "clock", "skillmaker", *(["internet"] if internet else []), *(["folders"] if settings.computer else []), *(["google"] if google else []), *(["books"] if books else []), *(["signing"] if signs(settings) else []), *(["browser"] if browses(settings, internet) else [])]},
        # Only our own gate (portal/google.py): the clock, the skills it makes, the internet, the folders, Google, the books, the signatures and the browser. It holds the keys, and it waits for a person before anything goes out.
        "mcp_servers": {name: {"url": "http://127.0.0.1:${PORTAL_GATE}/mcp", "timeout": 900, "connect_timeout": 30,
                               "headers": {"Authorization": "Bearer ${PORTAL_GATE_KEY}", "Counter": name},
                               "sampling": {"enabled": False}, "elicitation": {"enabled": False}} for name in ["clock", "skillmaker"] + ["internet"] * internet + ["folders"] * bool(settings.computer) + ["google"] * google + ["books"] * books + ["signing"] * signs(settings) + ["browser"] * browses(settings, internet)},
        # The list of skills shows whole descriptions: at the usual 60 letters it can't be told when to use one.
        "skills": {"creation_nudge_interval": 0, "index_desc_limit": 1024, "disabled": ["hermes-agent"]},
        # Google's tools alone are longer than all the instructions: they come in when a job needs them, and until then
        # only their names are there. Everyday tools stay in view: in_view in hermes_launch.py. []: so do Hermes's own.
        "tools": {"tool_search": {"enabled": "on", "defer": []}},
        # A picture of its screen arrives as it is: made smaller, the places in it would not be those on the page.
        "vision": {"embed_target_bytes": 600_000},
        # The notebook only has to last until the night. The pilot's was 2,200 characters: it filled up
        # by day 3 and notes were lost.
        "memory": {"memory_char_limit": 12000, "user_char_limit": 4000},
        "auxiliary": {"title_generation": {"enabled": False}},
    }, indent=2) + "\n"
