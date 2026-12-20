"""Experiment 3: 15 workdays. Does sleeping every night keep making the agent better, and does
it make it dumber?

Two agents live the same 15 workdays (world.py), each on its own Hermes home that persists from
day to day (Hermes's own notes carry over; each day is a new session):
  hermes   stock Hermes with its notes, on the base model. Never sleeps.
  dreamer  the same, plus a sleep every night on what the user said that day. Long-term memory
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

def live_day(port: int, day: int, out_path: str) -> None:
    """One workday in a new Hermes session; the notes in HERMES_HOME carry over."""
    msgs = world.days()[day - 1]
    agent, history, log, compressions = ctx._agent(port), [], [], 0
    for i, msg in enumerate(ctx._limit("CTX_LIMIT_DAY", msgs)):
        res = agent.run_conversation(msg, conversation_history=history)
        new = res.get("messages", [])
        compressions += len(new) < len(history) + 2
        history = new
        log.append({"turn": i + 1, "user": msg, "reply": ctx._reply(res)})
        print(f"day {day} turn {i + 1}/{len(msgs)}", flush=True)
    home = os.environ.get("HERMES_HOME", "")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"day": day, "compressions": compressions, "log": log, "history": history,
                   "notes_chars": ctx.notes_chars(home)}, f, indent=2)


def exam(port: int, day: int, day_path: str, out_path: str) -> None:
    """The exam at the end of `day`, from that day's history; notes restored before each task."""
    with open(day_path, encoding="utf-8") as f:
        d = json.load(f)
    key = ctx._limit("CTX_LIMIT_EXAM", world.key(day))
    mem = os.path.join(os.environ.get("HERMES_HOME", ""), "memories")
    snap = mem + f".exam{day}"
    if os.path.isdir(mem):
        shutil.copytree(mem, snap, dirs_exist_ok=True)
    answers = []
    for q in key:
        if os.path.isdir(snap):
            shutil.rmtree(mem, ignore_errors=True)
            shutil.copytree(snap, mem)
        res = ctx._agent(port).run_conversation(q["prompt"],
                                                conversation_history=copy.deepcopy(d["history"]))
        answers.append(ctx._reply(res))
        print(f"exam day {day} {q['id']} done", flush=True)
    if os.path.isdir(snap):              # the exam leaves no trace in the notes
        shutil.rmtree(mem, ignore_errors=True)
        shutil.copytree(snap, mem)
        shutil.rmtree(snap, ignore_errors=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"day": day, "probes": ctx.grade_rows(key, answers)}, f, indent=2)


# ---------- the parent ----------

def _hermes(args: list, home: str, port: int) -> None:
    import subprocess
    env = dict(os.environ, HERMES_HOME=home, OPENAI_BASE_URL=f"http://127.0.0.1:{port}/v1",
               OPENAI_API_KEY="local")
    if os.environ.get("HERMES_PYTHONPATH"):
        env["PYTHONPATH"] = os.environ["HERMES_PYTHONPATH"]
    py = os.environ.get("HERMES_PYTHON", sys.executable)
    subprocess.run([py, os.path.abspath(__file__), "--port", str(port)] + args,
                   env=env, check=True)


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
    ap.add_argument("--compress-at", type=int, default=8000)
    ap.add_argument("--episode-turns", type=int, default=20)
    ap.add_argument("--mmlu", type=int, default=0)
    ap.add_argument("--organizer", default="mistral-small-3.1-24b")
    ap.add_argument("--dreams", type=int, default=60)
    ap.add_argument("--keep", type=int, default=15)
    ap.add_argument("--nap-rounds", type=int, default=2)
    ap.add_argument("--live-day", type=int, help=argparse.SUPPRESS)
    ap.add_argument("--exam-day", type=int, help=argparse.SUPPRESS)
    ap.add_argument("--day-path", help=argparse.SUPPRESS)
    ap.add_argument("--out-path", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.live_day:
        return live_day(a.port, a.live_day, a.out_path)
    if a.exam_day:
        return exam(a.port, a.exam_day, a.day_path, a.out_path)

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
            ctx.setup_home(homes[arm], a.port, False, a.compress_at)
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
                _hermes(["--live-day", str(day), "--out-path", path], homes[arm], a.port)
                if arm == "dreamer":
                    log = json.load(open(path))["log"]
                    row = brain.nap(ctx.day_messages(log, "user"), a.episode_turns)
                    row = {k: v for k, v in row.items() if k != "traceback"}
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
                    _hermes(["--exam-day", str(day), "--day-path",
                             os.path.join(out, arm, f"day{day:02d}.json"), "--out-path", p],
                            homes[arm], a.port)
                    exams[(arm, day)] = json.load(open(p))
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
