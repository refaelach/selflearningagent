"""Experiment 4 (pilot): does sleep make the agent better at its job when the job is done with
tools?

Five workdays in the back office of a staffing company for foreign construction workers
(days.py). The agent works through the company's systems (office.py): the Medical WhatsApp
group, the inbox, the workers sheet, the authority's departure report, Rav-Kav passes and
health policies, payroll and reminders. To the agent these are ordinary tools; nothing says
they are simulated.

Two arms, each with its own office and its own Hermes home (notes carry over, each day is a new
session), served by one loaded model:
  hermes   stock Hermes with its notes. Never sleeps.
  dreamer  the same, plus a sleep every night on what the world told it that day (the office
           manager's messages, the group, the emails, the authority's replies) and on its own
           tool calls that worked (sleepcycle/toolpractice.py). No answer key in the night.

Graded on the office, not on words: after each day, the day's checks (DAY_CHECKS); on days 3
and 5, exam tasks in fresh sessions, each on a copy of that arm's office and notes.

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
PERSONA = ("You are the assistant of the office manager at Hagal Staffing, a company that "
           "employs foreign construction workers in Israel and places them with building "
           "contractors. You do the office work through the company's systems (your tools). "
           "Today is {weekday}, {date}.")
WEEKDAY = {1: "Sunday", 2: "Monday", 3: "Tuesday", 4: "Wednesday", 5: "Thursday"}


# ---------- inside a Hermes subprocess ----------

def register_tools(office_path: str) -> None:
    """The office's functions as an ordinary Hermes toolset named "office"."""
    from tools.registry import registry
    from tools.toolsets import create_custom_toolset

    def handler(name):
        return lambda args, **kw: json.dumps(office.Office(office_path).call(name, args or {}))

    for sch in office.SCHEMAS:
        registry.register(name=sch["name"], toolset="office", schema=sch,
                          handler=handler(sch["name"]))
    create_custom_toolset("office", "Company back-office systems", tools=office.TOOL_NAMES)


def _agent(port: int, day: int):
    from run_agent import AIAgent
    return AIAgent(base_url=f"http://127.0.0.1:{port}/v1", api_key="local", provider="custom",
                   model=ctx.MODEL_NAME, enabled_toolsets=["memory", "office"],
                   quiet_mode=True, skip_context_files=True, skip_background_review=True,
                   max_iterations=12, ephemeral_system_prompt=PERSONA.format(
                       weekday=WEEKDAY[day], date=office.DATES[day]))


def live_day(port: int, day: int, office_path: str, out_path: str) -> None:
    register_tools(office_path)
    agent, history, log = _agent(port, day), [], []
    for i, msg in enumerate(days.MESSAGES[day]):
        office.Office(office_path).set_task(f"d{day}-t{i + 1}")
        res = agent.run_conversation(msg, conversation_history=history)
        history = res.get("messages", [])
        log.append({"turn": i + 1, "user": msg, "reply": ctx._reply(res)})
        print(f"day {day} turn {i + 1}/{len(days.MESSAGES[day])}", flush=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"day": day, "log": log, "history": history,
                   "notes_chars": ctx.notes_chars(os.environ.get("HERMES_HOME", ""))}, f,
                  indent=2)


def exam(port: int, day: int, office_path: str, out_dir: str) -> None:
    """Every exam task in a fresh session, on a copy of the office and notes as the day ended;
    the real office and notes are left as they were."""
    register_tools(office_path)
    os.makedirs(out_dir, exist_ok=True)
    mem = os.path.join(os.environ.get("HERMES_HOME", ""), "memories")
    snap_mem = mem + f".exam{day}"
    if os.path.isdir(mem):
        shutil.copytree(mem, snap_mem, dirs_exist_ok=True)
    snap_off = office_path + f".exam{day}"
    shutil.copyfile(office_path, snap_off)
    rows = []
    for t in days.exam(day):
        if os.path.isdir(snap_mem):
            shutil.rmtree(mem, ignore_errors=True)
            shutil.copytree(snap_mem, mem)
        shutil.copyfile(snap_off, office_path)
        office.Office(office_path).set_task(t["id"])
        res = _agent(port, day).run_conversation(t["prompt"], conversation_history=[])
        shutil.copyfile(office_path, os.path.join(out_dir, f"{t['id']}.office.json"))
        rows.append({"id": t["id"], "answer": ctx._reply(res)})
        print(f"exam day {day} {t['id']} done", flush=True)
    shutil.copyfile(snap_off, office_path)          # the exam leaves no trace
    os.remove(snap_off)
    if os.path.isdir(snap_mem):
        shutil.rmtree(mem, ignore_errors=True)
        shutil.copytree(snap_mem, mem)
        shutil.rmtree(snap_mem, ignore_errors=True)
    with open(os.path.join(out_dir, "answers.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2)


# ---------- the parent ----------

def setup_home(home: str, port: int, compress_at: int) -> None:
    """The multiday Hermes config, with every tool shown to the model as it is. (Hermes can hide
    plugin tools behind a tool_search/describe/call bridge; an 8B agent then has to find its
    office before it can use it, which is not what this experiment asks.)"""
    ctx.setup_home(home, port, False, compress_at)
    with open(os.path.join(home, "config.yaml"), "a", encoding="utf-8") as f:
        f.write("tools:\n  tool_search:\n    enabled: \"off\"\n")


def _hermes(args: list, home: str, port: int) -> None:
    import subprocess
    env = dict(os.environ, HERMES_HOME=home, OPENAI_BASE_URL=f"http://127.0.0.1:{port}/v1",
               OPENAI_API_KEY="local")
    if os.environ.get("HERMES_PYTHONPATH"):
        env["PYTHONPATH"] = os.environ["HERMES_PYTHONPATH"]
    py = os.environ.get("HERMES_PYTHON", sys.executable)
    subprocess.run([py, os.path.abspath(__file__), "--port", str(port)] + args,
                   env=env, check=True)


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


def night_inputs(day_path: str, day: int, tools: list) -> tuple:
    """(text, tool examples) for the dreamer's night, from its day file. The examples carry the
    role line and the tool list, not Hermes's whole system prompt: that is ~8k characters on top
    of ~7k of tool schemas, past the 4096-token training length, so every example was dropped
    (dry run, 21 Dec)."""
    from sleepcycle import toolpractice
    hist = json.load(open(day_path))["history"]
    text = "\n".join(office.world_lines(hist))
    system = PERSONA.format(weekday=WEEKDAY[day], date=office.DATES[day])
    return text, toolpractice.examples(hist, system, tools or [])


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
    ap.add_argument("--compress-at", type=int, default=12000)
    ap.add_argument("--mmlu", type=int, default=0)
    ap.add_argument("--organizer", default="mistral-small-3.1-24b")
    ap.add_argument("--dreams", type=int, default=60)
    ap.add_argument("--keep", type=int, default=15)
    ap.add_argument("--nap-rounds", type=int, default=2)
    ap.add_argument("--live-day", type=int, help=argparse.SUPPRESS)
    ap.add_argument("--exam-day", type=int, help=argparse.SUPPRESS)
    ap.add_argument("--office", help=argparse.SUPPRESS)
    ap.add_argument("--out-path", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.live_day:
        return live_day(a.port, a.live_day, a.office, a.out_path)
    if a.exam_day:
        return exam(a.port, a.exam_day, a.office, a.out_path)

    from sleepcycle import benchmark, longterm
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
        if dz.get("replay") and os.path.exists(dz["replay"]):
            sl.replay = [json.loads(l) for l in open(dz["replay"], encoding="utf-8")
                         if l.strip()]
        sl.naps = [None] * dz["naps"]
    homes = {arm: os.path.join(out, arm, "hermes_home") for arm in ARMS}
    offices = {arm: os.path.join(out, arm, "office.json") for arm in ARMS}
    for arm in ARMS:
        if not os.path.isdir(homes[arm]):
            setup_home(homes[arm], a.port, a.compress_at)
        if not os.path.exists(offices[arm]):
            office.Office(offices[arm]).save()
    bench = ctx._bench(a.mmlu)
    try:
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
                office.Office(offices[arm]).start_day(day, days.EVENTS[day])
                brain.use(sleepers[arm])
                brain.frozen = False
                path = os.path.join(out, arm, f"day{day:02d}.json")
                _hermes(["--live-day", str(day), "--office", offices[arm], "--out-path", path],
                        homes[arm], a.port)
                g = days.grade_day(office.Office(offices[arm]).state, day)
                state["days"].setdefault(arm, {})[str(day)] = g
                print(f"day {day} {arm}: {g['correct']}/{g['total']} {g['by_process']} "
                      f"tools {g['tools']}", flush=True)
                if arm == "dreamer":
                    text, tex = night_inputs(path, day, brain.last_tools)
                    row = brain.nap([], text=text, tool_examples=tex)
                    row = {k: v for k, v in row.items() if k != "traceback"}
                    row.update(day=day, tool_examples=len(tex))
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
                                        "memory": mem_path, "replay": rp, "naps": len(sl.naps)}
                state["lived"][arm] = day
                save_state(out, state)
            if day in days.CHECKPOINTS:
                for arm in ARMS:
                    brain.use(sleepers[arm])
                    brain.frozen = True
                    ed = os.path.join(out, f"exam_{arm}_day{day:02d}")
                    _hermes(["--exam-day", str(day), "--office", offices[arm],
                             "--out-path", ed], homes[arm], a.port)
                    g = grade_exam(day, ed)
                    state["exams"][f"{arm}-{day}"] = {k: v for k, v in g.items() if k != "rows"}
                    json.dump(g, open(ed + ".json", "w"), indent=2)
                    print(f"exam day {day} {arm}: {g['correct']}/{g['total']} {g['by_process']} "
                          f"tools {g['tools']}", flush=True)
                h = json.load(open(os.path.join(out, f"exam_hermes_day{day:02d}.json")))
                d = json.load(open(os.path.join(out, f"exam_dreamer_day{day:02d}.json")))
                c = quiz.paired(d["rows"], h["rows"])
                state.setdefault("compare", {})[str(day)] = c
                print(f"exam day {day}: only dreamer {c['only_a']}, only hermes {c['only_b']}, "
                      f"p = {c['p_value']:.3f}", flush=True)
            state["done"] = day
            save_state(out, state)
    finally:
        srv.shutdown()
    print(summary(state), flush=True)


def summary(state: dict) -> str:
    lines = [f"days done: {state['done']}"]
    for arm in ARMS:
        ds = state["days"].get(arm, {})
        lines.append(f"{arm} daily: " + ", ".join(
            f"d{k} {v['correct']}/{v['total']} (failed calls {v['tools']['failed']})"
            for k, v in sorted(ds.items(), key=lambda x: int(x[0]))))
    for k, v in sorted(state.get("exams", {}).items()):
        lines.append(f"exam {k}: {v['correct']}/{v['total']} {v['by_process']}")
    return "\n".join(lines)


if __name__ == "__main__":
    main()
