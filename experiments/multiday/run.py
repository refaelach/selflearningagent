"""Experiment 3: 15 workdays. Does sleeping every night keep making the agent better, and does
it make it dumber?

Two agents live the same 15 workdays (world.py), each on its own Hermes home that persists from
day to day (each day is a new session; notes, skills and past chats carry over):
  hermes   stock Hermes as its CLI builds it (all default tools, SOUL.md, background memory and
           skill review, past-chat search), on the base model. Never sleeps.
  dreamer  the same, plus the dreamer plugin: when Hermes ends the day's session it sleeps on what
           the user said that day. Long-term memory
           (sleepcycle/longterm.py) carries the facts from night to night: newest value wins,
           what is used is replayed, what is not used fades.
Both are served by one loaded model; the server switches between their adapters.

Every night: MMLU (base once at the start, then the dreamer) and the 12 general questions.
Days 5, 10 and 15: the exam on everything said so far, at the end of the day, for both.
After every day the state is saved (state.json); a new run with the same --out resumes.

  python experiments/multiday/run.py --out /opt/run/multiday --mmlu 570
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

import world  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "ctx_run", os.path.join(ROOT, "experiments", "context_loss", "run.py"))
ctx = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ctx)
from sleepcycle import benchmark, quiz  # noqa: E402

ARMS = ("hermes", "dreamer")


# ---------- inside a Hermes subprocess ----------
# Both agents are stock Hermes as its CLI builds it (ctx.stock_agent): every default tool, SOUL.md,
# the background memory/skill review, past-chat search. The dreamer's home adds the dreamer
# plugin, which sleeps on the day when Hermes ends the session. That is the only difference.

def _as_agent(work: str) -> None:
    if os.environ.get("AGENT_USER"):
        ctx.drop_to(os.environ["AGENT_USER"], work)


def live_day(port: int, day: int, out_path: str, work: str) -> None:
    """One workday in a new Hermes session; Hermes's home carries over from day to day."""
    msgs = ctx._limit("CTX_LIMIT_DAY", world.days()[day - 1])
    _as_agent(work)
    agent, history, log, compressions = ctx.stock_agent(port), [], [], 0
    for i, msg in enumerate(msgs):
        res = agent.run_conversation(msg, conversation_history=history)
        new = res.get("messages", [])
        compressions += len(new) < len(history) + 2
        history = new
        waited = ctx.wait_for_review()
        log.append({"turn": i + 1, "user": msg, "reply": ctx._reply(res),
                    "review_wait_s": round(waited, 1)})
        print(f"day {day} turn {i + 1}/{len(msgs)}", flush=True)
    home = os.environ.get("HERMES_HOME", "")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"day": day, "compressions": compressions, "log": log, "history": history,
                   "notes_chars": ctx.notes_chars(home)}, f, indent=2)
    agent.shutdown_memory_provider(history)   # session end, as when the CLI exits; dreamer sleeps here


def exam_task(port: int, q_path: str, day_path: str, out_path: str, work: str) -> None:
    """One exam question in a new Hermes session, from the end-of-day history. The parent restores
    the whole Hermes home before each question, so the exam leaves no trace."""
    with open(day_path, encoding="utf-8") as f:
        history = json.load(f)["history"]
    with open(q_path, encoding="utf-8") as f:
        prompt = json.load(f)["prompt"]
    _as_agent(work)
    res = ctx.stock_agent(port).run_conversation(prompt, conversation_history=history)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"reply": ctx._reply(res)}, f)


# ---------- the parent ----------

def _user(arm: str) -> str:
    pre = os.environ.get("AGENT_USER_PREFIX", "")
    return pre + arm if pre else ""


def _hermes(args: list, home: str, port: int, arm: str, extra_env: dict = None) -> None:
    import subprocess
    adir = os.path.dirname(home)
    work = os.path.join(adir, "work")
    os.makedirs(work, exist_ok=True)
    env = dict(os.environ, HERMES_HOME=home, OPENAI_BASE_URL=f"http://127.0.0.1:{port}/v1",
               OPENAI_API_KEY="local", DREAMER_URL=f"http://127.0.0.1:{port}")
    for k in ("DREAMER_NIGHT_TURNS", "DREAMER_LOG", "AGENT_USER"):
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


def run_exam(out: str, arm: str, day: int, home: str, port: int) -> dict:
    """Every question on a copy of the home as it was at the end of the day."""
    adir = os.path.dirname(home)
    snap = os.path.join(out, f"snap_{arm}_day{day:02d}")
    shutil.rmtree(snap, ignore_errors=True)
    shutil.copytree(home, snap, symlinks=True)
    day_path = os.path.join(adir, f"day{day:02d}.json")
    key = ctx._limit("CTX_LIMIT_EXAM", world.key(day))
    answers = []
    try:
        for q in key:
            shutil.rmtree(home, ignore_errors=True)
            shutil.copytree(snap, home, symlinks=True)
            qp, ap = os.path.join(adir, "exam_q.json"), os.path.join(adir, "exam_a.json")
            with open(qp, "w", encoding="utf-8") as f:
                json.dump({"prompt": q["prompt"]}, f)
            if os.path.exists(ap):
                os.remove(ap)
            _hermes(["--exam-q", qp, "--day-path", day_path, "--out-path", ap], home, port, arm)
            answers.append(json.load(open(ap, encoding="utf-8"))["reply"])
            print(f"exam day {day} {arm} {q['id']} done", flush=True)
    finally:                                  # the exam leaves no trace in the home
        shutil.rmtree(home, ignore_errors=True)
        shutil.copytree(snap, home, symlinks=True)
        shutil.rmtree(snap, ignore_errors=True)
        if _user(arm):
            ctx.give(adir, _user(arm))
    return {"day": day, "probes": ctx.grade_rows(key, answers)}


def night_row(log_path: str) -> dict:
    """The dreamer plugin's report of the night (last line of its log)."""
    try:
        lines = [l for l in open(log_path, encoding="utf-8") if l.strip()]
        return json.loads(lines[-1])
    except (OSError, IndexError, ValueError) as e:
        return {"slept": False, "error": f"no night report: {e}"}


def scored(probes: dict) -> list:
    """Rows that count for the pass rule: everything but one-off details."""
    return [r for r in probes["rows"] if r["scenario"] != "one-off"]


def compare(exams: dict, day: int) -> dict:
    h, d = exams.get(("hermes", day)), exams.get(("dreamer", day))
    if not (h and d):
        return {}
    return {"all": quiz.paired(d["probes"]["rows"], h["probes"]["rows"]),
            "scored": quiz.paired(scored(d["probes"]), scored(h["probes"]))}


def save_state(out: str, state: dict) -> None:
    tmp = os.path.join(out, "state.json.tmp")
    with open(tmp, "w") as f:
        json.dump(state, f, indent=2)
    os.replace(tmp, os.path.join(out, "state.json"))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="runs/multiday")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--days", type=int, default=world.N_DAYS)
    ap.add_argument("--compress-at", type=int, default=8000,
                    help="0 = Hermes default (75%% of the context window)")
    ap.add_argument("--episode-turns", type=int, default=20)
    ap.add_argument("--mmlu", type=int, default=0)
    ap.add_argument("--organizer", default="mistral-small-3.1-24b")
    ap.add_argument("--dreams", type=int, default=60)
    ap.add_argument("--keep", type=int, default=15)
    ap.add_argument("--nap-rounds", type=int, default=2)
    ap.add_argument("--live-day", type=int, help=argparse.SUPPRESS)
    ap.add_argument("--exam-q", help=argparse.SUPPRESS)
    ap.add_argument("--day-path", help=argparse.SUPPRESS)
    ap.add_argument("--out-path", help=argparse.SUPPRESS)
    ap.add_argument("--work", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.live_day:
        return live_day(a.port, a.live_day, a.out_path, a.work)
    if a.exam_q:
        return exam_task(a.port, a.exam_q, a.day_path, a.out_path, a.work)

    from sleepcycle import longterm
    from sleepcycle.agent import Sleeper
    from sleepcycle.backends import HFTrainer, preflight
    from sleepcycle.config import DEFAULT, ORGANIZERS
    from sleepcycle.server import Brain, serve
    org = dataclasses.replace(ORGANIZERS[a.organizer], method="factlog")
    cfg = dataclasses.replace(DEFAULT, organizer=org, sleep=dataclasses.replace(
        DEFAULT.sleep, rounds=a.nap_rounds, dreams_per_round=a.dreams, keep_per_round=a.keep))
    preflight(cfg)
    out = os.path.abspath(a.out)
    os.makedirs(out, exist_ok=True)
    if os.environ.get("AGENT_USER_PREFIX"):   # agents run as their own users: keep the rest private
        os.umask(0o077)
        os.chmod(out, 0o711)
    trainer = HFTrainer(cfg)
    brain = Brain(trainer, cfg, os.path.join(out, "naps"))
    srv = serve(brain, a.port)
    sp = os.path.join(out, "state.json")
    state = json.load(open(sp)) if os.path.exists(sp) else {"done": 0, "nights": [],
                                                            "mmlu": {}, "general": {}}
    sleepers = {"hermes": Sleeper(trainer, cfg, os.path.join(out, "naps", "hermes")),
                "dreamer": Sleeper(trainer, cfg, os.path.join(out, "naps", "dreamer"),
                                   memory=[])}
    dz = state.get("dreamer")
    if dz:                                   # resume: the dreamer's adapter and memory
        sl = sleepers["dreamer"]
        sl.adapter, sl.day = dz["adapter"], dz["day"]
        sl.memory = longterm.load(dz["memory"])
        rp = dz.get("replay")
        if rp and os.path.exists(rp):          # yesterday's kept examples (night.py replay)
            sl.replay = [json.loads(l) for l in open(rp, encoding="utf-8") if l.strip()]
        sl.naps = [None] * dz["naps"]         # new nights get new folders
        print(f"resume after day {state['done']}: adapter {sl.adapter}, "
              f"{len(sl.memory)} facts", flush=True)
    homes = {arm: os.path.join(out, arm, "hermes_home") for arm in ARMS}
    for arm in ARMS:
        if not os.path.isdir(homes[arm]):
            ctx.setup_home(homes[arm], a.port, arm == "dreamer", a.compress_at, stock=True)
    bench = ctx._bench(a.mmlu)
    general = quiz.load_key(ctx.GENERAL_KEY)
    exams = {}
    for name in os.listdir(out):
        if name.startswith("exam_") and name.endswith(".json"):
            _, arm, d = name[:-5].split("_")
            exams[(arm, int(d[3:]))] = json.load(open(os.path.join(out, name)))
    try:
        if bench and "base" not in state["mmlu"]:
            brain.use(sleepers["hermes"])
            m = benchmark.score(brain.gen(), bench)
            json.dump(m, open(os.path.join(out, "mmlu_base.json"), "w"), indent=1)
            state["mmlu"]["base"] = [m["correct"], m["total"]]
            print(f"mmlu base: {m['correct']}/{m['total']}", flush=True)
            save_state(out, state)
        from sleepcycle import night
        night.drift_check(trainer, cfg)    # load now: a missing split must stop the run here
        for day in range(state["done"] + 1, a.days + 1):
            for arm in ARMS:
                if state.setdefault("lived", {}).get(arm, 0) >= day:
                    continue                  # resume: this arm finished the day before a crash
                brain.use(sleepers[arm])
                path = os.path.join(out, arm, f"day{day:02d}.json")
                nights = os.path.join(out, arm, "nights.jsonl")
                extra = ({"DREAMER_NIGHT_TURNS": str(a.episode_turns), "DREAMER_LOG": nights}
                         if arm == "dreamer" else {})
                _hermes(["--live-day", str(day), "--out-path", path], homes[arm], a.port, arm,
                        extra)
                if arm == "dreamer":
                    row = {k: v for k, v in night_row(nights).items() if k != "traceback"}
                    print(f"dreamer night {day}: {row}", flush=True)
                    state["nights"].append(dict(row, day=day))
                    g = quiz.grade(brain.gen(), general, ctx.GENERAL_SYSTEM, max_new_tokens=96)
                    state["general"][str(day)] = [g["correct"], g["total"]]
                    if bench:
                        m = benchmark.score(brain.gen(), bench)
                        json.dump(m, open(os.path.join(out, f"mmlu_day{day:02d}.json"), "w"),
                                  indent=1)
                        state["mmlu"][str(day)] = [m["correct"], m["total"]]
                        base = json.load(open(os.path.join(out, "mmlu_base.json")))
                        t = quiz.paired(m["rows"], base["rows"])
                        print(f"mmlu day {day}: {m['correct']}/{m['total']} vs base "
                              f"{base['correct']}; only dreamer {t['only_a']}, only base "
                              f"{t['only_b']}, p = {t['p_value']:.3f}", flush=True)
                state["lived"][arm] = day
                if arm == "dreamer":
                    sl = sleepers["dreamer"]
                    mem_path = os.path.join(out, "longterm_latest.json")
                    longterm.save(mem_path, sl.memory or [])
                    rp = os.path.join(out, "replay_latest.jsonl")
                    with open(rp, "w", encoding="utf-8") as fh:
                        fh.writelines(json.dumps(e) + "\n" for e in sl.replay)
                    state["dreamer"] = {"adapter": sl.adapter, "day": sl.day,
                                        "memory": mem_path, "replay": rp, "naps": len(sl.naps)}
                save_state(out, state)
            if day in world.CHECKPOINTS:
                for arm in ARMS:
                    brain.use(sleepers[arm])
                    brain.frozen = True
                    p = os.path.join(out, f"exam_{arm}_day{day:02d}.json")
                    exams[(arm, day)] = run_exam(out, arm, day, homes[arm], a.port)
                    with open(p, "w") as f:
                        json.dump(exams[(arm, day)], f, indent=2)
                    pr = exams[(arm, day)]["probes"]
                    print(f"exam day {day} {arm}: {pr['correct']}/{pr['total']} "
                          f"{pr['by_scenario']}", flush=True)
                c = compare(exams, day)
                state.setdefault("compare", {})[str(day)] = c
                print(f"exam day {day}: {json.dumps(c)}", flush=True)
            state["done"] = day
            save_state(out, state)
    finally:
        srv.shutdown()
    print(summary(state), flush=True)


def summary(state: dict) -> str:
    lines = [f"days done: {state['done']}"]
    for d, c in sorted(state.get("compare", {}).items(), key=lambda x: int(x[0])):
        if c:
            s = c["scored"]
            lines.append(f"day {d}: only dreamer {s['only_a']}, only hermes {s['only_b']}, "
                         f"McNemar p = {s['p_value']:.4f} (one-offs excluded)")
    if state.get("mmlu"):
        lines.append("mmlu: " + ", ".join(f"{k} {v[0]}/{v[1]}" for k, v in
                                           sorted(state["mmlu"].items(),
                                                  key=lambda x: -1 if x[0] == "base" else int(x[0]))))
    return "\n".join(lines)


if __name__ == "__main__":
    main()
