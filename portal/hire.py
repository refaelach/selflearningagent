"""Hiring: a few questions, and the model writes everything a new employee needs from the answers."""
import json

from portal import knowledge as k
from portal.brain import Shape

QUESTIONS = [
    {"id": "you", "ask": "What's your name, and what do you do at the company?",
     "hint": "Maya Levi, I own and run it", "long": False},
    {"id": "business", "ask": "What does your company do?",
     "hint": "We're a dental clinic in Haifa. 3 dentists, 2 assistants, about 40 patients a day.", "long": True},
    {"id": "job", "ask": "What job are you hiring for?", "hint": "Office manager", "long": False,
     "choices": ["Office manager", "Payroll", "Customer service", "Bookkeeping"]},
    {"id": "week", "ask": "What will they do in a normal week?",
     "hint": "Order supplies on Monday, chase unpaid invoices, plan the shifts, answer supplier emails.", "long": True},
    {"id": "way", "ask": "How do you like things done? Anything they must never do?",
     "hint": "Orders over 2,000 need my OK. Never give out patient details.", "long": True, "skip": True},
    {"id": "people", "ask": "Who will they work with?",
     "hint": "Dana runs the front desk, Omer is our accountant.", "long": True, "skip": True},
    {"id": "name", "ask": "What should we call your new employee?", "hint": "Noa", "long": False, "skip": True},
]
LIMIT = 4000


class Line(Shape):
    text: str
    quote: str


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

- name: the name the owner gave. If none, a common first name that fits the language.
- job_title, company: short. company is the name the owner gave; if there is none, a plain description such as \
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
- about_the_boss: one to three short lines about the person who is hiring, only from the answers.
- first_message: the employee's first chat message to the person hiring: who they are in one sentence, then one \
useful question. Under 45 words.
- ask_first: up to three things the employee most needs to know that the answers don't say, each as one short \
question to the owner."""


def clean(answers: dict) -> dict:
    out = {}
    for q in QUESTIONS:
        v = answers.get(q["id"], "")
        v = v.strip() if isinstance(v, str) else ""
        if not v and not q.get("skip"):
            raise ValueError(f"Please answer: {q['ask']}")
        if len(v) > LIMIT:
            raise ValueError("One of the answers is too long.")
        out[q["id"]] = v
    return out


def write(brain, employee: str, answers: dict) -> tuple:
    """answers -> (profile, what the employee knows). A line whose quote is not in the answers is kept
    but marked unchecked, so the person sees that it was guessed before anyone starts work."""
    told = "\n\n".join(f"{q['ask']}\n{answers[q['id']] or '(no answer)'}" for q in QUESTIONS)
    f = brain.ask(employee, "hire", SYSTEM, f"<answers>\n{told}\n</answers>", Files)
    if answers["name"]:
        f.name = answers["name"]
    items, texts = [], list(answers.values())
    for kind, lines in (("fact", f.facts), ("rule", f.rules), ("preference", f.preferences)):
        for x in lines:
            if x.text.strip() and not k.secret(x.text):
                items.append(k.item(items, kind, x.text, "hiring", x.quote, k.said(x.quote, texts)))
    for q in f.ask_first[:3]:
        items.append(k.item(items, "open", f"Find out: {q}", "hiring"))
    profile = {"name": f.name.strip()[:60], "job_title": f.job_title.strip()[:80], "company": f.company.strip()[:120],
               "job": f.job.strip(), "character": f.character.strip(),
               "boss": [b.strip() for b in f.about_the_boss if b.strip()], "first_message": f.first_message.strip()}
    return profile, items


def files(e: dict, model_id: str, region: str, work: str) -> dict:
    """Every file Hermes needs for this employee: {path in its home: text}."""
    p = e["profile"]
    return {
        "SOUL.md": k.soul(p),
        "work/AGENTS.md": k.handbook(p, e["knowledge"], e["carry"]),
        "config.yaml": config(model_id, region, work, p.get("tz", "")),
        ".no-bundled-skills": "",          # Hermes's own skills are for programmers
    }


def config(model_id: str, region: str, work: str, tz: str = "") -> str:
    """Hermes settings, as JSON (which is also YAML). Everything not named here is Hermes's default."""
    return json.dumps({
        "model": {"default": model_id, "provider": "bedrock", "context_length": 1000000,
                  "base_url": f"https://bedrock-runtime.{region}.amazonaws.com"},
        "bedrock": {"region": region},
        "timezone": tz,
        "terminal": {"cwd": work},
        # What an employee may use: remember, look up old conversations, keep a to-do list, write down
        # how-tos. No shell, files, browser or web until the tools page is real.
        "platform_toolsets": {"api_server": ["memory", "session_search", "todo", "skills"]},
        "tools": {"tool_search": {"enabled": "off"}},
        # The notebook only has to last until the night. The pilot's was 2,200 characters: it filled up
        # by day 3 and notes were lost.
        "memory": {"memory_char_limit": 12000, "user_char_limit": 4000},
        "auxiliary": {"title_generation": {"enabled": False}},
    }, indent=2) + "\n"
