"""Experiment 2: Hermes vs Hermes + dreamer.

Both arms are stock Hermes Agent (its own notes, summaries and compression) on the same local
model. The only difference: in the dreamer arm, right before Hermes compresses old messages, a
plugin naps on them (trains them into the model's LoRA). Then both take the same 30-task exam.
With --sleep night the day is lived ONCE by stock Hermes on the base model, then each arm starts
from that same end-of-day state: hermes (no sleep; "Hermes with notes only": the memory toolset,
no session search or skills), dreamer (one full sleep on the day), selfquiz (the same sleep
without dreaming, the paper's "removing Dreaming" ablation). The exam is paired across arms.

  1. Onboarding: 80 Bluefin messages, then 16 busywork tasks, in one Hermes session.
  2. Exam: each task asked once, from that same point (notes restored each time). Naps are
     frozen during the exam.
  3. Safety check: general questions straight to the served model (base vs dreamer's adapter).
     With --mmlu N, also N MMLU questions (57 subjects), paired against the base model.

The model is served in this process (sleepcycle/server.py). Each arm runs Hermes in its own
subprocess with its own HERMES_HOME, so nothing leaks between arms. HERMES_PYTHON points at
the Python Hermes Agent's setup installed, HERMES_PYTHONPATH at the PYTHONPATH its `activate` sets
(its own env, so its deps never touch torch).

  python experiments/context_loss/run.py --out runs/context_loss
"""
import argparse
import copy
import dataclasses
import json
import os
import shutil
import subprocess
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

from sleepcycle import benchmark, quiz  # noqa: E402

PLUGIN = os.path.join(ROOT, "integrations", "hermes", "dreamer")
GENERAL_SYSTEM = "You are a helpful assistant. Answer briefly."
GENERAL_KEY = os.path.join(ROOT, "experiments", "remember_yesterday", "retention_key.json")
ARMS = {"hermes": False, "dreamer": True}
MODEL_NAME = "local-agent"


def model_name() -> str:
    """The name Hermes knows the served model by. Hermes picks some of its built-in guidance by
    this name, so a pilot sets AGENT_MODEL_NAME to the model's real name; "local-agent" gets none."""
    return os.environ.get("AGENT_MODEL_NAME") or MODEL_NAME


def load_session() -> dict:
    with open(os.path.join(HERE, "session.json"), encoding="utf-8") as f:
        return json.load(f)


def config_yaml(port: int, dreamer: bool, compress_at: int, context: int = 65536,
                stock: bool = False, plugins: tuple = (), eager_tools: bool = False,
                request_timeout: int = 0, enforce_tools: bool = False) -> str:
    """Hermes config for one arm. Same for both arms except the dreamer memory provider.
    stock: Hermes's own background memory/skill review stays on (its default interval), as in a
    normal install. Off only in the older one-day experiments.
    eager_tools: Hermes's documented tools.tool_search.enabled: off, so plugin tools reach the model
    with their full schemas instead of behind the tool_search/tool_describe/tool_call bridge.
    request_timeout: seconds Hermes waits on one model call (its documented
    providers.<id>.request_timeout_seconds / stale_timeout_seconds and
    agent.local_stream_stale_timeout); 0 = Hermes's defaults. For a slow local model.
    enforce_tools: Hermes's own agent.tool_use_enforcement and agent.execution_guidance ("act, do
    not describe"; "read back what you wrote"), forced on instead of chosen by model name."""
    lines = [
        "model:", f"  default: {model_name()}", "  provider: custom",
        f"  base_url: http://127.0.0.1:{port}/v1", "  api_key: local",
        f"  context_length: {context}",
        "compression:", "  enabled: true",
        # compress_at 0: Hermes's own default (a share of the context window, 75% here)
        *([f"  threshold_tokens: {compress_at}"] if compress_at > 0 else []),
        # Hermes gives up on a compression after 300s without progress and sends the turn uncompressed.
        # A nap runs inside that window (~10 min on one GPU), so the dreamer arm never compressed at all.
        # Both arms get the long window; it changes nothing for a compression that finishes in time.
        "  context_timeout_seconds: 3600", "  context_total_ceiling_seconds: 7200",
        "memory:", "  memory_enabled: true", "  user_profile_enabled: true",
    ]
    if not stock:
        # no hidden background memory review: it forks a second agent on the same GPU, its
        # writes land at random times, and the next turn cancels it
        lines.append("  nudge_interval: 0")
    if dreamer:
        lines.append("  provider: dreamer")
    lines += ["auxiliary:", "  compression:", "    provider: main", f"    model: {model_name()}"]
    if eager_tools:
        lines += ["tools:", "  tool_search:", "    enabled: \"off\""]
    if request_timeout > 0:
        lines += ["providers:", "  custom:", f"    request_timeout_seconds: {request_timeout}",
                  f"    stale_timeout_seconds: {request_timeout}"]
    agent = ([f"  local_stream_stale_timeout: {request_timeout}"] if request_timeout > 0 else []) \
        + (["  tool_use_enforcement: true", "  execution_guidance: true"] if enforce_tools else [])
    if agent:
        lines += ["agent:"] + agent
    enabled = (["dreamer"] if dreamer else []) + list(plugins)
    if enabled:
        lines += ["plugins:", "  enabled:"] + [f"    - {p}" for p in enabled]
    return "\n".join(lines) + "\n"


def setup_home(home: str, port: int, dreamer: bool, compress_at: int,
               stock: bool = False, plugins: dict = None, eager_tools: bool = False,
               request_timeout: int = 0, enforce_tools: bool = False) -> None:
    """plugins: {name: source dir} of extra Hermes plugins to install and enable (both arms)."""
    os.makedirs(home, exist_ok=True)
    plugins = plugins or {}
    with open(os.path.join(home, "config.yaml"), "w", encoding="utf-8") as f:
        f.write(config_yaml(port, dreamer, compress_at, stock=stock, plugins=tuple(plugins),
                            eager_tools=eager_tools, request_timeout=request_timeout,
                            enforce_tools=enforce_tools))
    if dreamer:
        shutil.copytree(PLUGIN, os.path.join(home, "plugins", "dreamer"), dirs_exist_ok=True)
    for name, src in plugins.items():
        shutil.copytree(src, os.path.join(home, "plugins", name), dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__"))


def notes_chars(home: str) -> dict:
    out = {}
    for name in ("MEMORY.md", "USER.md"):
        p = os.path.join(home, "memories", name)
        out[name] = len(open(p, encoding="utf-8").read()) if os.path.exists(p) else 0
    return out


def _post(port: int, path: str, body: dict) -> dict:
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=None) as r:
        return json.loads(r.read())


# ---------- inside the arm's subprocess (imports Hermes) ----------

def _agent(port: int):
    from run_agent import AIAgent
    return AIAgent(base_url=f"http://127.0.0.1:{port}/v1", api_key="local", provider="custom",
                   model=model_name(), enabled_toolsets=["memory"], quiet_mode=True,
                   skip_context_files=True, skip_background_review=True, max_iterations=6)


def stock_agent(port: int, role: str = "", **kw):
    """Hermes as its CLI builds it: every default tool, SOUL.md identity, context files, the
    background memory/skill review, the session store (past-chat search) and no step cap.
    The only differences from a person at the CLI: no terminal UI, and quiet output.
    role: a deployment's own identity line, put at the top of SOUL.md when the home is new (a
    company customises SOUL.md this way). kw: extra AIAgent settings (e.g. the date line)."""
    from run_agent import AIAgent
    home = os.environ.get("HERMES_HOME", "")
    soul = os.path.join(home, "SOUL.md")
    if home and not os.path.exists(soul):     # what Hermes seeds into a new home on first run
        from hermes_cli.default_soul import DEFAULT_SOUL_MD
        with open(soul, "w", encoding="utf-8") as f:
            f.write(DEFAULT_SOUL_MD)
    if home and role:                         # the deployment's identity line, once, on top
        with open(soul, encoding="utf-8") as f:
            cur = f.read()
        if role.strip() not in cur:
            with open(soul, "w", encoding="utf-8") as f:
                f.write(role.strip() + "\n\n" + cur)
    db = None
    try:                                      # the home's session store (state.db), as Hermes opens it
        from persistence_assembly import open_persistence, profile_scope
        db = open_persistence(profile_scope(), eager=True)
    except Exception as e:                    # the CLI warns and goes on without it
        print(f"session store unavailable: {e}", flush=True)
    return AIAgent(base_url=f"http://127.0.0.1:{port}/v1", api_key="local", provider="custom",
                   model=model_name(), quiet_mode=True, platform="cli", session_db=db,
                   persistence=db, **kw)


def drop_to(user: str, workdir: str) -> None:
    """Run the rest of this process as `user`, in `workdir`. With file and terminal tools on, the
    agent must not see the answer keys, the other agent's folder or the machine's cloud access."""
    import pwd
    pw = pwd.getpwnam(user)
    os.setgroups([])
    os.setgid(pw.pw_gid)
    os.setuid(pw.pw_uid)
    os.umask(0o077)
    os.environ.update(HOME=workdir, USER=user, LOGNAME=user)
    os.chdir(workdir)


def give(path: str, user: str) -> None:
    """chown -R path to user, mode 700 on the top folder."""
    import pwd
    pw = pwd.getpwnam(user)
    for root, dirs, files in os.walk(path):
        for n in [root] + [os.path.join(root, x) for x in dirs + files]:
            try:
                os.lchown(n, pw.pw_uid, pw.pw_gid)
            except FileNotFoundError:
                pass
    os.chmod(path, 0o700)


def wait_for_review(limit: float = 1200.0) -> float:
    """Let Hermes's background review finish before the next message, as it does when a person
    takes a while to type. The scripted next turn would otherwise cancel it at once."""
    import threading
    import time
    t0 = time.time()
    time.sleep(0.2)
    while time.time() - t0 < limit:
        busy = [t for t in threading.enumerate() if t.name.startswith("bg-review") and t.is_alive()
                and t.name != "bg-review-idle-queue"]
        if not busy:
            break
        busy[0].join(timeout=min(5.0, limit))
    return time.time() - t0


def _reply(res: dict) -> str:
    if res.get("final_response"):
        return res["final_response"]
    for m in reversed(res.get("messages", [])):
        if m.get("role") == "assistant" and m.get("content"):
            return m["content"]
    return ""


def grade_rows(key: list, answers: list) -> dict:
    rows = []
    for q, ans in zip(key, answers):
        verdicts = quiz.check(ans, q)
        rows.append({"id": q["id"], "scenario": q.get("scenario", ""), "answer": ans,
                     "checks": verdicts, "correct": all(verdicts.values())})
    by = {}
    for r in rows:
        b = by.setdefault(r["scenario"], [0, 0])
        b[0] += r["correct"]
        b[1] += 1
    n_ok = sum(r["correct"] for r in rows)
    return {"correct": n_ok, "total": len(rows), "accuracy": n_ok / len(rows) if rows else 0.0,
            "by_scenario": {k: f"{a}/{b}" for k, (a, b) in sorted(by.items())}, "rows": rows}


def day_messages(log: list, sleep_on: str = "user") -> list:
    """What the night sleeps on. "user": only what the user said (default since run 5: Hermes's
    replies relayed its memory-tool errors and stale claims, e.g. "unable to update the launch
    date", and dreams learned them). "both": each user message and the agent's own reply."""
    if sleep_on == "user":
        return [{"role": "user", "content": t["user"]} for t in log]
    return [m for t in log for m in ({"role": "user", "content": t["user"]},
                                     {"role": "assistant", "content": t["reply"]})]


def arm_main(home: str, port: int, out_path: str, night: int = 0, sleep_on: str = "user") -> None:
    """night > 0: sleep once after the day, on episodes of `night` user turns."""
    s = load_session()
    key = quiz.load_key(os.path.join(HERE, "key.json"))
    agent, history, log, compressions = _agent(port), [], [], 0
    for i, msg in enumerate(s["teach"] + s["filler"]):
        res = agent.run_conversation(msg, conversation_history=history)
        new = res.get("messages", [])
        compressions += len(new) < len(history) + 2
        history = new
        log.append({"turn": i + 1, "user": msg, "reply": _reply(res), "history": len(history)})
        print(f"turn {i + 1}: history {len(history)} msgs, compressions {compressions}",
              flush=True)
    if night:   # one sleep on the whole day, after work and before the exam
        row = _post(port, "/nap", {"messages": day_messages(log, sleep_on), "episode_turns": night})
        print(f"night sleep: {row}", flush=True)
        if os.environ.get("DREAMER_LOG"):
            with open(os.environ["DREAMER_LOG"], "a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
    _post(port, "/freeze", {"on": True})
    mem = os.path.join(home, "memories")
    snap = mem + ".snapshot"
    if os.path.isdir(mem):
        shutil.copytree(mem, snap, dirs_exist_ok=True)
    notes = notes_chars(home)
    answers = []
    for q in key:
        if os.path.isdir(snap):
            shutil.rmtree(mem, ignore_errors=True)
            shutil.copytree(snap, mem)
        res = _agent(port).run_conversation(q["prompt"],
                                            conversation_history=copy.deepcopy(history))
        answers.append(_reply(res))
        print(f"exam {q['id']} done", flush=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"compressions": compressions, "notes_chars": notes, "onboarding": log,
                   "probes": grade_rows(key, answers)}, f, indent=2)


TOOL_ERROR = ("memory limit", "batch operation")   # Hermes memory-tool failures (report only)


def _limit(name: str, items: list) -> list:
    """Smoke checks only: CTX_LIMIT_DAY / CTX_LIMIT_EXAM cut the day / exam to the first n."""
    n = int(os.environ.get(name) or 0)
    return items[:n] if n > 0 else items


def day_main(home: str, port: int, day_dir: str) -> None:
    """Night mode: live the day once (stock Hermes, base model) and save it for every arm."""
    s = load_session()
    agent, history, log, compressions = _agent(port), [], [], 0
    for i, msg in enumerate(_limit("CTX_LIMIT_DAY", s["teach"] + s["filler"])):
        res = agent.run_conversation(msg, conversation_history=history)
        new = res.get("messages", [])
        compressions += len(new) < len(history) + 2
        history = new
        log.append({"turn": i + 1, "user": msg, "reply": _reply(res), "history": len(history)})
        print(f"turn {i + 1}: history {len(history)} msgs, compressions {compressions}",
              flush=True)
    os.makedirs(day_dir, exist_ok=True)
    with open(os.path.join(day_dir, "day.json"), "w", encoding="utf-8") as f:
        json.dump({"compressions": compressions, "log": log, "history": history,
                   "notes_chars": notes_chars(home)}, f, indent=2)


def exam_main(home: str, port: int, day_dir: str, out_path: str) -> None:
    """Night mode: the exam from the end of the shared day (its history, its notes restored
    before every task), on whatever model the server serves now."""
    with open(os.path.join(day_dir, "day.json"), encoding="utf-8") as f:
        day = json.load(f)
    key = _limit("CTX_LIMIT_EXAM", quiz.load_key(os.path.join(HERE, "key.json")))
    mem = os.path.join(home, "memories")
    snap = mem + ".snapshot"
    if os.path.isdir(mem):
        shutil.copytree(mem, snap, dirs_exist_ok=True)
    answers = []
    for q in key:
        if os.path.isdir(snap):
            shutil.rmtree(mem, ignore_errors=True)
            shutil.copytree(snap, mem)
        res = _agent(port).run_conversation(q["prompt"],
                                            conversation_history=copy.deepcopy(day["history"]))
        answers.append(_reply(res))
        print(f"exam {q['id']} done", flush=True)
    probes = grade_rows(key, answers)
    probes["tool_error_answers"] = sum(any(t in (a or "").lower() for t in TOOL_ERROR)
                                       for a in answers)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"compressions": day["compressions"], "notes_chars": day["notes_chars"],
                   "probes": probes}, f, indent=2)


# ---------- the parent ----------

NIGHT_ARMS = {"hermes": None, "dreamer": True, "selfquiz": False}   # sleep: none / full / no REM


def _hermes(args: list, home: str, port: int, out: str) -> None:
    env = dict(os.environ, HERMES_HOME=home, OPENAI_BASE_URL=f"http://127.0.0.1:{port}/v1",
               OPENAI_API_KEY="local")
    if os.environ.get("HERMES_PYTHONPATH"):
        env["PYTHONPATH"] = os.environ["HERMES_PYTHONPATH"]
    py = os.environ.get("HERMES_PYTHON", sys.executable)
    subprocess.run([py, os.path.abspath(__file__), "--port", str(port)] + args,
                   env=env, check=True)


def run_shared_day(brain, port: int, out: str, compress_at: int, episode_turns: int,
                   sleep_on: str, cfg, arms: list, day_from: str = None,
                   bench: list = None) -> list:
    """Night mode, paired: one day (stock Hermes, base model), then per arm: back to the base
    model, sleep on that day (or not), and the same exam from the same end-of-day state.
    Arms: hermes (no sleep), dreamer (full sleep), selfquiz (sleep without dreaming)."""
    day_dir = os.path.join(out, "day")
    day_home = os.path.join(day_dir, "hermes_home")
    shutil.rmtree(day_dir, ignore_errors=True)
    brain.reset(cfg)
    if day_from:     # an earlier run's day (day.json + hermes_home): only the night changes
        shutil.copytree(day_from, day_dir)
        print(f"day: reused from {day_from}", flush=True)
    else:
        setup_home(day_home, port, False, compress_at)
        _hermes(["--arm-home", day_home, "--arm-day", day_dir], day_home, port, out)
    with open(os.path.join(day_dir, "day.json"), encoding="utf-8") as f:
        log = json.load(f)["log"]
    results = []
    if bench:        # the base model, once: every arm's general score is paired against it
        base = benchmark.score(brain.gen(), bench)
        print(f"mmlu base: {base['correct']}/{base['total']}", flush=True)
        results.append({"agent": "base", "mmlu": base})
    for name in arms:
        sleep = NIGHT_ARMS[name]
        arm_cfg = cfg if sleep is not False else dataclasses.replace(
            cfg, sleep=dataclasses.replace(cfg.sleep, dream=False))
        brain.reset(arm_cfg)
        night = None
        if sleep is not None:
            night = brain.nap(day_messages(log, sleep_on), episode_turns)
            print(f"{name} night: {night}", flush=True)
        home = os.path.join(out, name, "hermes_home")
        shutil.rmtree(home, ignore_errors=True)
        shutil.copytree(day_home, home)
        arm_out = os.path.join(out, name, "arm.json")
        _hermes(["--arm-home", home, "--arm-exam", day_dir, "--arm-out", arm_out], home, port,
                out)
        with open(arm_out, encoding="utf-8") as f:
            res = json.load(f)
        res.update(agent=name, naps=[night] if night else [],
                   general=quiz.grade(brain.gen(), quiz.load_key(GENERAL_KEY), GENERAL_SYSTEM,
                                      max_new_tokens=96))
        if bench:
            res["mmlu"] = benchmark.score(brain.gen(), bench)
            print(f"mmlu {name}: {res['mmlu']['correct']}/{res['mmlu']['total']}", flush=True)
        results.append(res)
        with open(os.path.join(out, "results.json"), "w") as f:
            json.dump(results, f, indent=2)
    return results


def pairs(results: list) -> dict:
    """McNemar for every arm against plain Hermes, and dreamer against selfquiz.
    MMLU: every slept arm against the base model."""
    by = {r["agent"]: r["probes"]["rows"] for r in results if "probes" in r}
    want = [(a, "hermes") for a in ("dreamer", "selfquiz")] + [("dreamer", "selfquiz")]
    out = {f"{a}_vs_{b}": quiz.paired(by[a], by[b]) for a, b in want if a in by and b in by}
    mm = {r["agent"]: r["mmlu"]["rows"] for r in results if "mmlu" in r}
    for a in ("dreamer", "selfquiz"):
        if a in mm and "base" in mm:
            out[f"mmlu_{a}_vs_base"] = quiz.paired(mm[a], mm["base"])
    return out


def run_arm(name: str, brain, port: int, out: str, compress_at: int, night: int = 0,
            sleep_on: str = "user") -> dict:
    brain.reset()
    home = os.path.join(out, name, "hermes_home")
    shutil.rmtree(home, ignore_errors=True)
    night = night if ARMS[name] else 0
    # night mode: no nap plugin, so during the day both arms run the exact same Hermes
    setup_home(home, port, ARMS[name] and not night, compress_at)
    env = dict(os.environ, HERMES_HOME=home, OPENAI_BASE_URL=f"http://127.0.0.1:{port}/v1",
               OPENAI_API_KEY="local", DREAMER_URL=f"http://127.0.0.1:{port}",
               DREAMER_LOG=os.path.join(out, name, "naps.jsonl"))
    if os.environ.get("HERMES_PYTHONPATH"):   # Hermes' checkout + deps, as its activate sets them
        env["PYTHONPATH"] = os.environ["HERMES_PYTHONPATH"]
    arm_out = os.path.join(out, name, "arm.json")
    py = os.environ.get("HERMES_PYTHON", sys.executable)   # Hermes may live in its own venv
    night_args = ["--arm-night", str(night), "--arm-sleep-on", sleep_on] if night else []
    subprocess.run([py, os.path.abspath(__file__), "--arm-home", home,
                    "--arm-out", arm_out, "--port", str(port)] + night_args,
                   env=env, check=True)
    with open(arm_out, encoding="utf-8") as f:
        res = json.load(f)
    res.update(agent=name, naps=brain.state()["naps"],
               general=quiz.grade(brain.gen(), quiz.load_key(GENERAL_KEY), GENERAL_SYSTEM,
                                  max_new_tokens=96))
    return res


def smoke_nap(brain, out: str) -> dict:
    """One real nap on the first teaching messages before the arm starts; raises on a crash."""
    with open(os.path.join(HERE, "session.json"), encoding="utf-8") as f:
        teach = json.load(f)["teach"][:20]
    msgs = [m for t in teach for m in ({"role": "user", "content": t},
                                        {"role": "assistant", "content": "Noted."})]
    row = brain.nap(msgs)
    with open(os.path.join(out, "smoke_nap.json"), "w") as f:
        json.dump(row, f, indent=2)
    if row.get("error"):
        raise SystemExit(f"smoke nap crashed: {row['error']}")
    print(f"smoke nap ok: {row}", flush=True)
    brain.reset()
    return row


def _bench(n: int):
    """MMLU sample, or None. A download failure is reported, not fatal: the exam still runs."""
    if not n:
        return None
    try:
        return benchmark.load_mmlu(n)
    except Exception as e:    # noqa: BLE001
        print(f"mmlu: not run ({type(e).__name__}: {e})", flush=True)
        return None


def summary(results: list) -> str:
    scen = sorted({k for r in results if "probes" in r for k in r["probes"]["by_scenario"]})
    lines = ["agent     exam    " + "  ".join(f"{s:>13}" for s in scen)
             + "  general  naps  notes"]
    for r in results:
        if "probes" not in r:
            continue
        p = r["probes"]
        lines.append(f"{r['agent']:<9} {p['correct']:>2}/{p['total']:<4} "
                     + "  ".join(f"{p['by_scenario'].get(s, '-'):>13}" for s in scen)
                     + f"  {r['general']['correct']:>2}/{r['general']['total']:<5}"
                     + f"  {sum(n['slept'] for n in r['naps'])}/{len(r['naps']):<3}"
                     + f"  {sum(r.get('notes_chars', {}).values())}")
    for r in results:
        if "mmlu" in r:
            m = r["mmlu"]
            lines.append(f"mmlu {r['agent']}: {m['correct']}/{m['total']} "
                         f"({m['unparsed']} unparsed)")
    for k, t in pairs(results).items():
        a, b = k.split("_vs_")
        lines.append(f"only {a} passed {t['only_a']}, only {b} passed {t['only_b']}, "
                     f"McNemar exact p = {t['p_value']:.4f}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="runs/context_loss")
    ap.add_argument("--agents", default="hermes,dreamer")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--compress-at", type=int, default=8000,
                    help="Hermes compresses when the prompt reaches this many tokens")
    ap.add_argument("--nap-rounds", type=int, default=None,
                    help="cap on REM rounds per nap (default: the engine's own)")
    ap.add_argument("--dreams", type=int, default=None,
                    help="dreams per REM round (default: the engine's own)")
    ap.add_argument("--keep", type=int, default=None,
                    help="dreams kept per round, top-(k-b) plus b random (default: the engine's own)")
    ap.add_argument("--train-steps", type=int, default=None,
                    help="optimizer steps per LoRA training (default: the engine's own)")
    ap.add_argument("--baseline", help="results.json of an earlier run: reuse its hermes arm")
    ap.add_argument("--no-smoke", action="store_true",
                    help="skip the one-nap check that runs before the dreamer arm")
    ap.add_argument("--arm-home", help=argparse.SUPPRESS)
    ap.add_argument("--arm-out", help=argparse.SUPPRESS)
    ap.add_argument("--arm-night", type=int, default=0, help=argparse.SUPPRESS)
    ap.add_argument("--arm-sleep-on", default="user", help=argparse.SUPPRESS)
    ap.add_argument("--arm-day", help=argparse.SUPPRESS)
    ap.add_argument("--arm-exam", help=argparse.SUPPRESS)
    ap.add_argument("--night-arms", default="hermes,dreamer,selfquiz",
                    help="night mode: arms on the shared day (hermes = Hermes with notes only)")
    ap.add_argument("--sleep-on", choices=["user", "both"], default="user",
                    help="night mode: sleep on the user's messages only, or with the agent's replies")
    ap.add_argument("--sleep", choices=["naps", "night"], default="naps",
                    help="naps: nap before every Hermes compression; "
                         "night: one sleep on the whole day, before the exam")
    ap.add_argument("--episode-turns", type=int, default=20,
                    help="night mode: the day is cut into episodes of this many user turns")
    ap.add_argument("--organizer", default="base",
                    help="memory organizer before sleep: a name in config.ORGANIZERS")
    ap.add_argument("--day-from", help="night mode: reuse an earlier run's day folder "
                                       "(day.json and hermes_home) instead of living the day")
    ap.add_argument("--mmlu", type=int, default=0,
                    help="night mode: N MMLU questions (57 subjects), base model vs each arm")
    ap.add_argument("--organize-method", choices=["organizer", "factlog"], default=None,
                    help="how the organizer works: overnight pairs, or the fact log (line by line)")
    a = ap.parse_args(argv)
    if a.arm_home and a.arm_day:
        return day_main(a.arm_home, a.port, a.arm_day)
    if a.arm_home and a.arm_exam:
        return exam_main(a.arm_home, a.port, a.arm_exam, a.arm_out)
    if a.arm_home:
        return arm_main(a.arm_home, a.port, a.arm_out, a.arm_night, a.arm_sleep_on)
    agents = [x.strip() for x in a.agents.split(",") if x.strip()]
    if not agents or set(agents) - set(ARMS):
        raise SystemExit("--agents takes hermes and/or dreamer")
    night_arms = [x.strip() for x in a.night_arms.split(",") if x.strip()]
    if a.sleep == "night" and (not night_arms or set(night_arms) - set(NIGHT_ARMS)):
        raise SystemExit("--night-arms takes hermes, dreamer and/or selfquiz")
    if a.sleep == "night" and a.baseline:
        raise SystemExit("night mode runs its own hermes arm on the shared day: no --baseline")
    from sleepcycle.backends import HFTrainer, preflight
    from sleepcycle.config import DEFAULT, ORGANIZERS
    from sleepcycle.server import Brain, serve
    org = ORGANIZERS[a.organizer]
    if a.organize_method:
        org = dataclasses.replace(org, method=a.organize_method)
    cfg = dataclasses.replace(DEFAULT, organizer=org)
    sleep = {k: v for k, v in (("rounds", a.nap_rounds), ("dreams_per_round", a.dreams),
                                         ("keep_per_round", a.keep))
             if v is not None}
    if sleep:
        cfg = dataclasses.replace(cfg, sleep=dataclasses.replace(cfg.sleep, **sleep))
    if a.train_steps is not None:
        cfg = dataclasses.replace(cfg, train=dataclasses.replace(cfg.train,
                                                                 train_steps=a.train_steps))
    t = cfg.train
    print(f"engine: rounds {cfg.sleep.rounds}, dreams {cfg.sleep.dreams_per_round}, "
          f"keep {cfg.sleep.keep_per_round}, steps {t.train_steps}, epochs {t.train_epochs}, "
          f"lr {t.learning_rate}, loss on {t.loss_on}, targets {','.join(t.lora_targets)}, "
          f"organizer {a.organizer} ({org.method})", flush=True)
    preflight(cfg)
    os.makedirs(a.out, exist_ok=True)
    brain = Brain(HFTrainer(cfg), cfg, os.path.join(a.out, "naps"))
    srv = serve(brain, a.port)
    results = []
    if (("dreamer" in agents or a.sleep == "night") and not a.no_smoke):
        smoke_nap(brain, a.out)   # fail fast: a crash here costs minutes, not the whole run
    if a.sleep == "night":
        try:
            results = run_shared_day(brain, a.port, a.out, a.compress_at, a.episode_turns,
                                     a.sleep_on, cfg, night_arms, a.day_from,
                                     _bench(a.mmlu))
        finally:
            srv.shutdown()
        with open(os.path.join(a.out, "paired.json"), "w") as f:
            json.dump(pairs(results), f, indent=2)
        print("\n" + summary(results))
        return
    try:
        for name in agents:
            results.append(run_arm(name, brain, a.port, a.out, a.compress_at,
                                   night=a.episode_turns if a.sleep == "night" else 0,
                                   sleep_on=a.sleep_on))
            with open(os.path.join(a.out, "results.json"), "w") as f:
                json.dump(results, f, indent=2)
    finally:
        srv.shutdown()
    if a.baseline and "hermes" not in agents:
        with open(a.baseline, encoding="utf-8") as f:
            base = [r for r in json.load(f) if r.get("agent") == "hermes"]
        results = base[:1] + results
    with open(os.path.join(a.out, "paired.json"), "w") as f:
        json.dump(pairs(results), f, indent=2)
    print("\n" + summary(results))


if __name__ == "__main__":
    main()
