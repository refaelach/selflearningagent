"""Experiment 4 (pilot): does sleep make the agent better at its job when the job is done with
tools?

Five workdays in the back office of a staffing company for foreign construction workers
(days.py). The office manager writes to the agent the way she writes on WhatsApp. The agent
works through the company's systems (office.py), plugged into Hermes as an ordinary plugin
(office_plugin/): the Medical WhatsApp group, the inbox, the workers sheet, the authority's
departure report, Rav-Kav passes and health policies, payroll and reminders. To the agent these
are ordinary tools; nothing says they are simulated.

Both arms are full stock Hermes as its CLI builds it (every default tool, SOUL.md with the
company's identity line on top, background memory/skill review, past-chat search, its own
compression and tool_search bridge), each with its own office and home, served by one loaded
model:
  hermes   stock Hermes + the office plugin. Never sleeps.
  dreamer  the same + the dreamer plugin, which sleeps when Hermes ends the day's session, on
           what the world told it that day (the manager's messages, the group, the emails, the
           authority's replies) and on its own tool calls that worked (toolpractice.py).
           No answer key in the night.

Each agent runs as its own user (AGENT_USER_PREFIX): it can't read the answer keys or the
other arm. Graded on the office, not on words: after each day, the day's checks
(DAY_CHECKS); on days 3 and 5, exam tasks in fresh sessions, each on a copy of that arm's
office and Hermes home.

  python experiments/tooluse/run.py --out /opt/run/tooluse
"""
import argparse
import copy
import dataclasses
import importlib.util
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import days  # noqa: E402
import office  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "ctx_run", os.path.join(ROOT, "experiments", "context_loss", "run.py"))
ctx = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ctx)
from sleepcycle import quiz  # noqa: E402

ARMS = ("hermes", "dreamer")
ROLE = ("You are the assistant of Orly, the office manager at Hagal Staffing, a company that "
        "employs foreign construction workers in Israel and places them with building "
        "contractors. You do the office work through the company's systems (your office tools).")
DATE_LINE = "Today is {weekday}, {date}."
PERSONA = ROLE + " " + DATE_LINE
WEEKDAY = {1: "Sunday", 2: "Monday", 3: "Tuesday", 4: "Wednesday", 5: "Thursday"}
PLUGIN = os.path.join(HERE, "office_plugin")


# ---------- inside a Hermes subprocess ----------

def _as_agent(work: str) -> None:
    if os.environ.get("AGENT_USER"):
        ctx.drop_to(os.environ["AGENT_USER"], work)


def _office_clock(day: int) -> str:
    """The office world is dated (January 2027). Hermes writes the box's date into its prompt
    ("Conversation started: ..."), taken from its session id stamp and hermes_time.now(). Set both
    to the office day, time of day kept, as on a box whose clock reads that day; otherwise the
    agent sees the real date beside the office's. Returns the session id to start with."""
    import datetime as dt
    import uuid
    import hermes_time
    real = getattr(hermes_time, "_real_now", hermes_time.now)
    hermes_time._real_now = real
    target = dt.date.fromisoformat(office.DATES[day])

    def now():
        n = real()
        return n + dt.timedelta(days=(target - n.date()).days)
    hermes_time.now = now
    return f"{now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"


# Steps one message may take, both agents. Stock Hermes has no limit, and on day 2 of the fourth
# v10 try the regular agent tried the same refused email over and over for 80 minutes. The largest honest
# message took about 12 steps. At the limit Hermes asks the agent to sum up and goes on.
MAX_STEPS = 40
# Seconds the next message waits for Hermes's background review. Hermes drops a review when a new
# message comes, as with a real person; reviews that got somewhere took up to 69 s.
REVIEW_WAIT = 180.0


def _agent(port: int, day: int):
    return ctx.stock_agent(port, role=ROLE, session_id=_office_clock(day), max_iterations=MAX_STEPS,
                           ephemeral_system_prompt=DATE_LINE.format(
                               weekday=WEEKDAY[day], date=office.DATES[day]))


def live_day(port: int, day: int, office_path: str, out_path: str, work: str) -> None:
    """One workday in a new Hermes session. The home (notes, skills, past chats) carries over."""
    os.environ["OFFICE_PATH"] = office_path
    _as_agent(work)
    agent, history, log, compressions = _agent(port, day), [], [], 0
    for i, msg in enumerate(days.MESSAGES[day]):
        office.Office(office_path).set_task(f"d{day}-t{i + 1}")
        res = agent.run_conversation(msg, conversation_history=history)
        new = res.get("messages", [])
        compressions += len(new) < len(history) + 2
        history = new
        waited = ctx.wait_for_review(REVIEW_WAIT)
        log.append({"turn": i + 1, "user": msg, "reply": ctx._reply(res),
                    "review_wait_s": round(waited, 1)})
        print(f"day {day} turn {i + 1}/{len(days.MESSAGES[day])}", flush=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"day": day, "compressions": compressions, "log": log, "history": history,
                   "notes_chars": ctx.notes_chars(os.environ.get("HERMES_HOME", ""))}, f,
                  indent=2)
    agent.shutdown_memory_provider(history)   # session end, as when the CLI exits; dreamer sleeps here


def exam_task(port: int, day: int, q_path: str, office_path: str, out_path: str,
              work: str) -> None:
    """One exam task in a new Hermes session. The parent restores the office and the whole home
    before each task, so the exam leaves no trace."""
    with open(q_path, encoding="utf-8") as f:
        q = json.load(f)
    os.environ["OFFICE_PATH"] = office_path
    _as_agent(work)
    office.Office(office_path).set_task(q["id"])
    res = _agent(port, day).run_conversation(q["prompt"], conversation_history=[])
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"reply": ctx._reply(res)}, f)


# ---------- the parent ----------

def _user(arm: str) -> str:
    pre = os.environ.get("AGENT_USER_PREFIX", "")
    return pre + arm if pre else ""


def setup_home(home: str, port: int, dreamer: bool, compress_at: int,
               request_timeout: int = 0, enforce_tools: bool = False) -> None:
    """Stock Hermes config for one arm, with the office plugin installed. The office tools are
    eager (tool_search off): on day 1 of the first GPU run the 8B agent reached them only through
    tool_call, never opened tool_describe, guessed every argument name, and no write landed.
    request_timeout: how long Hermes waits on one reply (a 24B agent in 4-bit is slow; v2d's 8B
    already had one exam reply given up on)."""
    ctx.setup_home(home, port, dreamer, compress_at, stock=True, plugins={"office": PLUGIN},
                   eager_tools=True, request_timeout=request_timeout, enforce_tools=enforce_tools)


SMOKE = ["morning! can u check the inbox pls", "whats the passport number of Ion Rusu?",
         "anything new in the Medical group?"]


def tool_smoke(gen, out: str, need: int = 2, style: str = "hermes") -> dict:
    """Before any day: the served model, given the office tools the way the server shows them,
    must answer at least `need` of three plain requests with a tool call the server can parse.
    A model that cannot would waste the whole run. Office state is not touched."""
    from sleepcycle.hermes_format import parse_reply, to_prompt
    system = PERSONA.format(weekday=WEEKDAY[1], date=office.DATES[1])
    rows = []
    for req in SMOKE:
        msgs = to_prompt([{"role": "system", "content": system}, {"role": "user", "content": req}],
                         office.SCHEMAS, style)
        text = gen.complete(msgs, max_new_tokens=200)[0]
        calls = [c["function"]["name"] for c in parse_reply(text).get("tool_calls") or []]
        rows.append({"request": req, "reply": text, "calls": calls})
    res = {"ok": sum(bool(r["calls"]) for r in rows) >= need, "rows": rows}
    with open(os.path.join(out, "tool_smoke.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, indent=2)
    print(f"tool smoke test: {sum(bool(r['calls']) for r in rows)}/{len(rows)} with a call "
          f"{[r['calls'] for r in rows]}", flush=True)
    return res


# Made-up rules for the check below. None of them is in the pilot's chatter or its exam.
SMOKE_RULES = ["office supplies: paper, toner and coffee are ordered by email from Dana "
               "(dana@hagal-staff.co.il)",
               "lost phone: write it in the notes of the worker's row in the sheet",
               "helmets and work shoes: email Tomer (tomer@hagal-staff.co.il) with the worker's "
               "serial number",
               "visitors to a site: set a reminder for the office manager for the day of the visit"]
SMOKE_PREFS = ["emails to suppliers - always ask for a receipt in the last line",
               "when u send me prices, round them, no agorot"]
# One of these changes a rule above (the first); the others only share words with one.
SMOKE_LATER = ["Dana moved to purchasing, from now on office supplies are ordered from Rami "
               "(rami@hagal-staff.co.il), not her",
               "Tomer moved to the second floor, his serial number list is on his desk now",
               "from now on the phone in the meeting room is only for the worker's families",
               "the visit to the site went well, the office manager says thanks"]
SMOKE_FACTS = ["office floor: third floor", "company founded: 2009", "coffee machine: it is new",
               "Dana's birthday: march 3"]


def rule_smoke(gen, out: str, style: str = "hermes", n: int = 3) -> dict:
    """Before any day: can this model tell a how-to rule from a plain fact, and act on new cases
    of a rule well enough that the night has something to practise (rulepractice.py)?"""
    from sleepcycle import rulepractice as rp
    from sleepcycle.toolpractice import probes
    system = PERSONA.format(weekday=WEEKDAY[1], date=office.DATES[1])
    (probe,) = probes([{"role": "user", "content": "hi"}], system,
                      [{"type": "function", "function": s} for s in office.SCHEMAS], style=style)
    facts = [("smoke", f) for f in SMOKE_RULES + SMOKE_FACTS]
    found = [f for _, f in rp.howto_rules(gen, facts)]
    train, held, rows = rp.build(gen, facts[:len(SMOKE_RULES)], probe,
                                 "\n".join("- " + f for _, f in facts), style, n)
    mails, mails_held, mail_rows = rp.build(gen, [], probe, "\n".join(SMOKE_RULES + SMOKE_PREFS), style, n,
                                            wishes=[("smoke", f) for f in SMOKE_PREFS],
                                            people=rp.contacts("\n".join(SMOKE_RULES)))
    kept, changed = rp.standing(gen, SMOKE_RULES, SMOKE_LATER)
    ruled = {e["rule"] for e in train + held}
    liked = [f for _, f in rp.style_rules(gen, [("smoke", f) for f in SMOKE_PREFS + SMOKE_RULES
                                                + SMOKE_FACTS])]
    unknown = rp.not_told(gen, SMOKE_FACTS, probe, "\n".join(SMOKE_FACTS), 4)
    res = {"found": found, "cases": len(rows), "learned": len(train), "held": len(held),
           "rules_with_practice": len(ruled), "rows": rows, "preferences": liked,
           "not_told": [[e["prompt"], e["completion"]] for e in unknown],
           "wish_rows": mail_rows, "wish_learned": len(mails) + len(mails_held),
           "changed": changed,
           "ok": sum(f in found for f in SMOKE_RULES) >= 3 and len(ruled) >= 3
           and changed == [SMOKE_RULES[0]] and len(mails) + len(mails_held) >= 1}
    with open(os.path.join(out, "rule_smoke.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, indent=2)
    print(f"rule practice check: {sum(f in found for f in SMOKE_RULES)}/{len(SMOKE_RULES)} rules and "
          f"{sum(f in found for f in SMOKE_FACTS)}/{len(SMOKE_FACTS)} plain facts called how-to; "
          f"{len(train) + len(held)}/{len(rows)} new cases acted on well, "
          f"{len(ruled)}/{len(SMOKE_RULES)} rules covered; preferences found "
          f"{sum(f in liked for f in SMOKE_PREFS)}/{len(SMOKE_PREFS)} (others called one: "
          f"{sum(f not in SMOKE_PREFS for f in liked)}); {len(unknown)} 'not told' answers; "
          f"{len(mails) + len(mails_held)}/{len(mail_rows)} emails written the way asked; rules called changed: "
          f"{len(changed)} (right: 1)", flush=True)
    return res


def probe_bank(bank: list, new: list, cap: int = 30) -> list:
    """Behaviour probes kept from night to night: today's plus earlier days', newest first, at
    most `cap`. v2d's nights had 4-10 probes each: night 3's adapter passed at 5 of 6 and then
    agreed with the base model on 2 of day 4's 4 requests."""
    seen, out = set(), []
    for p in list(new) + list(bank):
        key = json.dumps(p.get("messages", [])[-1:], sort_keys=True)
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out[:cap]


def _hermes(args: list, home: str, port: int, arm: str, extra_env: dict = None) -> None:
    import subprocess
    adir = os.path.dirname(home)
    work = os.path.join(adir, "work")
    os.makedirs(work, exist_ok=True)
    env = dict(os.environ, HERMES_HOME=home, OPENAI_BASE_URL=f"http://127.0.0.1:{port}/v1",
               OPENAI_API_KEY="local", DREAMER_URL=f"http://127.0.0.1:{port}")
    for k in ("DREAMER_NIGHT_TURNS", "DREAMER_NIGHT_SESSION", "DREAMER_LOG", "AGENT_USER",
              "OFFICE_PATH"):
        env.pop(k, None)
    env.update(extra_env or {})
    if _user(arm):
        env["AGENT_USER"] = _user(arm)
        ctx.give(adir, _user(arm))
    if os.environ.get("HERMES_PYTHONPATH"):
        env["PYTHONPATH"] = os.environ["HERMES_PYTHONPATH"]
    py = os.environ.get("HERMES_PYTHON", sys.executable)
    subprocess.run([py, os.path.abspath(__file__), "--port", str(port), "--work", work] + args,
                   env=env, check=True, cwd=work)


def keep_home(home: str, copy: str) -> None:
    """copy = the home as it is now; if copy is there already, a killed run left it: the home goes
    back to it, so nothing of the half-done day stays in the agent's memory."""
    if os.path.isdir(copy):
        shutil.rmtree(home, ignore_errors=True)
        shutil.copytree(copy, home, symlinks=True)
        return
    shutil.rmtree(copy + ".part", ignore_errors=True)
    shutil.copytree(home, copy + ".part", symlinks=True)
    os.rename(copy + ".part", copy)


EXAM_DESKS = int(os.environ.get("EXAM_DESKS", "3"))


def run_exam(out: str, arm: str, day: int, home: str, office_path: str, port: int,
             ed: str) -> None:
    """Every exam task on its own copy of the office and the whole home as the day ended, so the
    exam leaves no trace in either. EXAM_DESKS questions are open at once: a third of a question's
    time is Hermes starting up, not the model. Each answer is kept as it comes, so an exam that was
    cut off goes on where it stopped."""
    import queue
    from concurrent.futures import ThreadPoolExecutor
    adir = os.path.dirname(home)
    os.makedirs(ed, exist_ok=True)
    desks = queue.Queue()
    for k in range(EXAM_DESKS):
        desks.put(os.path.join(adir, f"desk{k}"))

    def one(t):
        kept = os.path.join(ed, f"{t['id']}.answer.json")
        if os.path.exists(kept):
            return
        desk = desks.get()
        try:
            shutil.rmtree(desk, ignore_errors=True)
            shutil.copytree(home, os.path.join(desk, "hermes_home"), symlinks=True)
            off, qp, ap = (os.path.join(desk, n) for n in ("office.json", "exam_q.json",
                                                           "exam_a.json"))
            shutil.copyfile(office_path, off)
            with open(qp, "w", encoding="utf-8") as f:
                json.dump({"id": t["id"], "prompt": t["prompt"]}, f)
            _hermes(["--exam-day", str(day), "--exam-q", qp, "--office", off, "--out-path", ap],
                    os.path.join(desk, "hermes_home"), port, arm)
            shutil.copyfile(off, os.path.join(ed, f"{t['id']}.office.json"))
            with open(ap, encoding="utf-8") as f:
                row = {"id": t["id"], "answer": json.load(f)["reply"]}
            with open(kept + ".part", "w", encoding="utf-8") as f:
                json.dump(row, f)
            os.rename(kept + ".part", kept)
            print(f"exam day {day} {arm} {t['id']} done", flush=True)
        finally:
            desks.put(desk)

    tasks = days.exam(day)
    pool = ThreadPoolExecutor(EXAM_DESKS)
    try:
        for job in [pool.submit(one, t) for t in tasks]:
            job.result()
    finally:
        pool.shutdown(cancel_futures=True)
        for k in range(EXAM_DESKS):
            shutil.rmtree(os.path.join(adir, f"desk{k}"), ignore_errors=True)
    rows = [json.load(open(os.path.join(ed, f"{t['id']}.answer.json"), encoding="utf-8"))
            for t in tasks]
    with open(os.path.join(ed, "answers.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2)


def night_row(log_path: str) -> dict:
    """The dreamer plugin's report of the night (last line of its log)."""
    try:
        lines = [l for l in open(log_path, encoding="utf-8") if l.strip()]
        return json.loads(lines[-1])
    except (OSError, IndexError, ValueError) as e:
        return {"slept": False, "error": f"no night report: {e}"}


def grade_exam(day: int, out_dir: str) -> dict:
    """Grade an arm's exam from its answers and the office after each task."""
    answers = {r["id"]: r["answer"] for r in json.load(open(os.path.join(out_dir,
                                                                          "answers.json")))}
    rows = []
    for t in days.exam(day):
        st = json.load(open(os.path.join(out_dir, f"{t['id']}.office.json")))
        rows.append({"id": t["id"], "process": t["process"], "scenario": t["scenario"],
                     "kind": t["kind"], "answer": answers.get(t["id"], ""),
                     "correct": days.grade_task(t, st, answers.get(t["id"], "")),
                     "tools": days.tool_stats(st, task=t["id"])})
    n = sum(r["correct"] for r in rows)
    by = {}
    for r in rows:
        b = by.setdefault(r["process"], [0, 0])
        b[0] += r["correct"]
        b[1] += 1
    return {"day": day, "correct": n, "total": len(rows), "rows": rows,
            "by_process": {k: f"{a}/{b}" for k, (a, b) in sorted(by.items())},
            "tools": {"calls": sum(r["tools"]["calls"] for r in rows),
                      "failed": sum(r["tools"]["failed"] for r in rows)}}


def _tool_name(t: dict) -> str:
    return (t.get("function") or {}).get("name") or t.get("name") or ""


def night_inputs(hist: list, day: int, tools: list, style: str = "hermes") -> tuple:
    """(text, tool examples, behaviour probes) for the dreamer's night, from the whole day's session as Hermes
    hands it to the dreamer plugin. Text: what the world said (the manager's messages and the
    tools' replies). Practice examples carry the role line and only the tools the agent called
    that day: Hermes's whole prompt and its ~30 tool schemas are far past the 4096-token
    training length, so every example would be dropped."""
    from sleepcycle import toolpractice
    text = "\n".join(office.world_lines(hist))
    used = {(c.get("function") or {}).get("name") for m in hist for c in m.get("tool_calls") or []}
    tl = [t for t in tools or [] if _tool_name(t) in used]
    system = PERSONA.format(weekday=WEEKDAY[day], date=office.DATES[day])
    # Behaviour probes: each of today's messages with all the office tools on offer, so the gate
    # can see the agent still picks a reply or the same tool as the base model (and no made-up one).
    office_names = {sch["name"] for sch in office.SCHEMAS}
    probes = toolpractice.probes(hist, system, [t for t in tools or [] if _tool_name(t) in office_names],
                                 style=style)
    done = toolpractice.finished(hist, system, tl, style=style)     # and how each job ended
    return text, toolpractice.examples(hist, system, tl, style=style) + done, probes


def pilot_sleep(sleep, rounds: int = 1, dreams: int = 60, keep: int = 15):
    """The pilot's settings for a night."""
    return dataclasses.replace(
        # One dream round for the 24B: its second one was thrown out on v10's night 1 (10 minutes).
        sleep, rounds=rounds, dreams_per_round=dreams, keep_per_round=keep,
        holdout_reworded=True, howto_practice=3, unknown_practice=36, nrem_candidate=False,
        rehearse=100, real_setting=24, response_max_new_tokens=256,
        # v11 (README): whole jobs, nothing smaller than the main training, a fair bar for the small
        # checks, and three times the practice in saying "I don't have that", with a check of its own.
        job_rules=12, howto_replay_cap=72, rem_candidate=False, one_slip=True, unknown_hold=10,
        unknown_real=12,
        # After day 2 of v11's first week, where the agent went round in circles.
        run_check=16, stuck_practice=18, end_real=12, same_step_cap=2,
        no_repeats=True,                       # after day 2, where it paid one bonus twice (from night 3 on)
        # The held-out questions' facts are already taught in other words; learning the questions
        # too is a second long training (22 of a night's 70 minutes) that changed nothing on night 1.
        train_on_holdout=False)


def save_state(out: str, state: dict) -> None:
    tmp = os.path.join(out, "state.json.tmp")
    with open(tmp, "w") as f:
        json.dump(state, f, indent=2)
    os.replace(tmp, os.path.join(out, "state.json"))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="runs/tooluse")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--days", type=int, default=days.N_DAYS)
    ap.add_argument("--compress-at", type=int, default=0,
                    help="0 = Hermes default (75%% of the context window)")
    ap.add_argument("--mmlu", type=int, default=0)
    ap.add_argument("--organizer", default="mistral-small-3.1-24b")
    ap.add_argument("--agent", default="hermes-3-8b", help="a name in config.AGENTS")
    ap.add_argument("--request-timeout", type=int, default=-1,
                    help="seconds Hermes waits on one reply; -1 = 3600 for a 4-bit agent, else "
                         "Hermes's default")
    ap.add_argument("--dreams", type=int, default=60)
    ap.add_argument("--keep", type=int, default=15)
    ap.add_argument("--nap-rounds", type=int, default=2)
    ap.add_argument("--live-day", type=int, help=argparse.SUPPRESS)
    ap.add_argument("--exam-day", type=int, help=argparse.SUPPRESS)
    ap.add_argument("--office", help=argparse.SUPPRESS)
    ap.add_argument("--out-path", help=argparse.SUPPRESS)
    ap.add_argument("--exam-q", help=argparse.SUPPRESS)
    ap.add_argument("--work", help=argparse.SUPPRESS)
    ap.add_argument("--knowledge", action="store_true",
                    help="add the balanced business / how-to facts and check them every evening")
    a = ap.parse_args(argv)
    if a.knowledge:
        os.environ["PILOT_KNOWLEDGE"] = "1"      # the Hermes subprocesses read the same days
    if os.environ.get("PILOT_KNOWLEDGE"):
        import knowledge
        knowledge.add(days)
    if a.live_day:
        return live_day(a.port, a.live_day, a.office, a.out_path, a.work)
    if a.exam_day:
        return exam_task(a.port, a.exam_day, a.exam_q, a.office, a.out_path, a.work)

    from sleepcycle import benchmark, longterm
    from sleepcycle.agent import Sleeper
    from sleepcycle.backends import HFTrainer, native_format_check, preflight
    from sleepcycle.config import AGENTS, ORGANIZERS
    from sleepcycle.server import Brain, serve
    base = AGENTS[a.agent]
    org = dataclasses.replace(ORGANIZERS[a.organizer], method="factlog")
    cfg = dataclasses.replace(base, organizer=org, sleep=pilot_sleep(
        base.sleep, a.nap_rounds if a.agent == "hermes-3-8b" else 1, a.dreams, a.keep))
    if a.agent != "hermes-3-8b":             # the 8B pilots ran as "local-agent"
        os.environ["AGENT_MODEL_NAME"] = a.agent
    timeout = a.request_timeout if a.request_timeout >= 0 else (3600 if cfg.load_4bit else 0)
    preflight(cfg)
    out = os.path.abspath(a.out)
    os.makedirs(out, exist_ok=True)
    os.environ.setdefault("SLEEP_TEMPLATE_DUMP", os.path.join(out, "repo_chat_template.txt"))
    print(f"agent {a.agent}: {cfg.model_id}" + (" (4-bit)" if cfg.load_4bit else "")
          + f", request timeout {timeout or 'Hermes default'}", flush=True)
    if os.environ.get("AGENT_USER_PREFIX"):   # agents can pass through out/, not list or read it
        os.umask(0o077)
        os.chmod(out, 0o711)
    trainer = HFTrainer(cfg)
    brain = Brain(trainer, cfg, os.path.join(out, "naps"))
    srv = serve(brain, a.port)
    today = {"day": 0}
    bank = []

    def inputs(msgs):
        text, tex, probes = night_inputs(msgs, today["day"], list(brain.tools_seen.values()),
                                        cfg.tool_format)
        bank[:] = probe_bank(bank, probes)
        from sleepcycle.toolpractice import head
        real = {"kind": "head", "messages": head(*brain.full, cfg.tool_format),
                "system": brain.full[0], "tools": brain.full[1],
                "history": msgs}                    # the night's note check replays it
        return text, tex + [real], list(bank)       # the night's "does it stop" check needs it
    brain.night_inputs = inputs
    sp = os.path.join(out, "state.json")
    state = json.load(open(sp)) if os.path.exists(sp) else {"done": 0, "lived": {},
                                                            "days": {}, "nights": [],
                                                            "mmlu": {}, "exams": {}}
    sleepers = {"hermes": Sleeper(trainer, cfg, os.path.join(out, "naps", "hermes")),
                "dreamer": Sleeper(trainer, cfg, os.path.join(out, "naps", "dreamer"),
                                   memory=[])}
    dz = state.get("dreamer")
    if dz:                                   # resume: the dreamer's adapter, memory, replay
        sl = sleepers["dreamer"]
        sl.adapter, sl.day = dz["adapter"], dz["day"]
        sl.memory = longterm.load(dz["memory"])
        sl.rules = dz.get("rules")
        if dz.get("replay") and os.path.exists(dz["replay"]):
            sl.replay = [json.loads(l) for l in open(dz["replay"], encoding="utf-8")
                         if l.strip()]
        sl.naps = [None] * dz["naps"]
    homes = {arm: os.path.join(out, arm, "hermes_home") for arm in ARMS}
    offices = {arm: os.path.join(out, arm, "office.json") for arm in ARMS}
    for arm in ARMS:
        if not os.path.isdir(homes[arm]):
            setup_home(homes[arm], a.port, arm == "dreamer", a.compress_at, timeout,
                       enforce_tools=a.agent != "hermes-3-8b")
        if not os.path.exists(offices[arm]):
            office.Office(offices[arm]).save()
    bench = ctx._bench(a.mmlu)
    try:
        if "smoke" not in state:
            brain.use(sleepers["hermes"])
            diff = native_format_check(cfg)
            print("tool format vs the model's own template: " + (diff or "same"), flush=True)
            if diff:
                raise SystemExit("the tool format differs from the model's own template")
            sm = tool_smoke(brain.gen(), out, style=cfg.tool_format)
            if not sm["ok"]:
                raise SystemExit("tool smoke test failed: the agent model does not call the "
                                 "office tools in a form the server reads (tool_smoke.json)")
            rs = rule_smoke(brain.gen(), out, style=cfg.tool_format)
            if not rs["ok"]:
                raise SystemExit("rule practice check failed: the night would have no how-to rule "
                                 "to practise (rule_smoke.json)")
            state["smoke"] = [r["calls"] for r in sm["rows"]]
            save_state(out, state)
        if bench and "base" not in state["mmlu"]:
            brain.use(sleepers["hermes"])
            m = benchmark.score(brain.gen(), bench)
            json.dump(m, open(os.path.join(out, "mmlu_base.json"), "w"), indent=1)
            state["mmlu"]["base"] = [m["correct"], m["total"]]
            save_state(out, state)
        for day in range(state["done"] + 1, a.days + 1):
            for arm in ARMS:
                if state["lived"].get(arm, 0) >= day:
                    continue
                start = offices[arm] + f".day{day}.start"
                if os.path.exists(start):          # a crash mid-day: start the day again
                    shutil.copyfile(start, offices[arm])
                else:
                    shutil.copyfile(offices[arm], start)
                before = os.path.join(out, f"before_{arm}_day{day:02d}")
                keep_home(homes[arm], before)
                office.Office(offices[arm]).start_day(day, days.EVENTS[day])
                brain.use(sleepers[arm])
                brain.frozen = arm != "dreamer"    # only the dreamer's plugin may nap
                today["day"] = day
                path = os.path.join(out, arm, f"day{day:02d}.json")
                nights = os.path.join(out, "dreamer", "nights.jsonl")
                extra = ({"DREAMER_NIGHT_TURNS": "1", "DREAMER_NIGHT_SESSION": "1",
                          "DREAMER_LOG": nights} if arm == "dreamer" else {})
                n_before = len(open(nights).readlines()) if os.path.exists(nights) else 0
                _hermes(["--live-day", str(day), "--office", offices[arm], "--out-path", path],
                        homes[arm], a.port, arm, extra)
                g = days.grade_day(office.Office(offices[arm]).state, day)
                state["days"].setdefault(arm, {})[str(day)] = g
                print(f"day {day} {arm}: {g['correct']}/{g['total']} {g['by_process']} "
                      f"tools {g['tools']}", flush=True)
                if arm == "dreamer":               # the plugin slept when Hermes ended the day
                    n_after = len(open(nights).readlines()) if os.path.exists(nights) else 0
                    row = (night_row(nights) if n_after > n_before
                           else {"slept": False, "error": "the plugin sent no night"})
                    row = {k: v for k, v in row.items() if k != "traceback"}
                    row.update(day=day)
                    print(f"dreamer night {day}: {row}", flush=True)
                    state["nights"].append(row)
                    if bench:
                        m = benchmark.score(brain.gen(), bench)
                        state["mmlu"][str(day)] = [m["correct"], m["total"]]
                        json.dump(m, open(os.path.join(out, f"mmlu_day{day:02d}.json"), "w"),
                                  indent=1)
                    sl = sleepers["dreamer"]
                    mem_path = os.path.join(out, "longterm_latest.json")
                    longterm.save(mem_path, sl.memory or [])
                    rp = os.path.join(out, "replay_latest.jsonl")
                    with open(rp, "w", encoding="utf-8") as fh:
                        fh.writelines(json.dumps(e) + "\n" for e in sl.replay)
                    state["dreamer"] = {"adapter": sl.adapter, "day": sl.day,
                                        "memory": mem_path, "replay": rp, "naps": len(sl.naps),
                                        "rules": sl.rules}
                state["lived"][arm] = day
                save_state(out, state)
                shutil.rmtree(before, ignore_errors=True)
            if day in days.EXAM_DAYS:
                for arm in ARMS:
                    ed = os.path.join(out, f"exam_{arm}_day{day:02d}")
                    if f"{arm}-{day}" in state["exams"] and os.path.exists(ed + ".json"):
                        continue                   # taken before a restart
                    brain.use(sleepers[arm])
                    brain.frozen = True
                    run_exam(out, arm, day, homes[arm], offices[arm], a.port, ed)
                    g = grade_exam(day, ed)
                    state["exams"][f"{arm}-{day}"] = {k: v for k, v in g.items() if k != "rows"}
                    json.dump(g, open(ed + ".json", "w"), indent=2)
                    print(f"exam day {day} {arm}: {g['correct']}/{g['total']} {g['by_process']} "
                          f"tools {g['tools']}", flush=True)
                h = json.load(open(os.path.join(out, f"exam_hermes_day{day:02d}.json")))
                d = json.load(open(os.path.join(out, f"exam_dreamer_day{day:02d}.json")))
                for part in PARTS:
                    dr, hr = pick(d["rows"], part), pick(h["rows"], part)
                    if not dr:
                        continue
                    c = quiz.paired(dr, hr)
                    state.setdefault("compare", {})[f"{day}-{part}"] = c
                    print(f"exam day {day} {part}: dreamer {sum(r['correct'] for r in dr)}, "
                          f"hermes {sum(r['correct'] for r in hr)} of {len(dr)}; only dreamer "
                          f"{c['only_a']}, only hermes {c['only_b']}, p = {c['p_value']:.3f}",
                          flush=True)
            state["done"] = day
            save_state(out, state)
        if os.environ.get("PILOT_SUPERVISED") and a.days == state["done"] and os.path.exists(os.path.join(os.path.dirname(
                os.path.abspath(__file__)), "EXTRA")):      # after the week, only when asked for
            import extra
            extra.run(out, a.days, brain, sleepers, homes, offices, a.port, run_exam, grade_exam,
                      bench)
    finally:
        srv.shutdown()
    print(summary(state), flush=True)


ALONE = ("memory", "business", "howto", "action", "changed", "preference", "unknown")
PARTS = ("all", "tasks", "daily") + ALONE      # daily = the check asked every evening


def pick(rows: list, part: str) -> list:
    """The exam rows of one part; tasks = the office tasks."""
    if part == "all":
        return list(rows)
    if part == "tasks":
        return [r for r in rows if r["process"] not in ALONE]
    if part == "daily":
        return [r for r in rows if r["process"] in ALONE[1:]]
    return [r for r in rows if r["process"] == part]


def curve(state: dict, arm: str) -> list:
    """[(day, right, asked)] on the evening check: does this agent get better day by day?"""
    out = []
    for k, v in state.get("exams", {}).items():
        a, day = k.rsplit("-", 1)
        got = [v["by_process"][p].split("/") for p in ALONE[1:] if p in v["by_process"]]
        if a == arm and got:
            out.append((int(day), sum(int(x) for x, _ in got), sum(int(y) for _, y in got)))
    return sorted(out)


def summary(state: dict) -> str:
    lines = [f"days done: {state['done']}"]
    for arm in ARMS:
        ds = state["days"].get(arm, {})
        lines.append(f"{arm} daily: " + ", ".join(
            f"d{k} {v['correct']}/{v['total']} (failed calls {v['tools']['failed']})"
            for k, v in sorted(ds.items(), key=lambda x: int(x[0]))))
        if curve(state, arm):
            lines.append(f"{arm} evening check: " + ", ".join(
                f"d{d} {r}/{n} ({r / n:.0%})" for d, r, n in curve(state, arm)))
    for k, v in sorted(state.get("exams", {}).items()):
        lines.append(f"exam {k}: {v['correct']}/{v['total']} {v['by_process']}")
    return "\n".join(lines)


if __name__ == "__main__":
    import supervise
    if (os.path.exists(supervise.MARK) and not os.environ.get("PILOT_SUPERVISED")
            and "--live-day" not in sys.argv and "--exam-day" not in sys.argv):
        sys.exit(supervise.run(sys.argv))
    # A fix can ask for GPU jobs before going on; the agents' own processes run this file too.
    if (os.environ.get("PILOT_SUPERVISED") and "--live-day" not in sys.argv
            and "--exam-day" not in sys.argv):
        # The box switches itself off at a set time; the nights grew longer than planned for.
        # A new call replaces the old time: 18 hours from this restart. There is always one set.
        import subprocess
        subprocess.run(["shutdown", "-h", "+1080"])
        supervise.jobs_first()
    main()
