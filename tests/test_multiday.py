import importlib.util
import os

from sleepcycle.factlog import CUE_WORDS
from sleepcycle.reward import normalize

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "world", os.path.join(ROOT, "experiments", "multiday", "world.py"))
world = importlib.util.module_from_spec(spec)
spec.loader.exec_module(world)


def _has(text, phrase):
    return normalize(phrase) in normalize(text)


def test_every_fact_is_said_on_its_day_and_every_change_has_a_cue():
    days = world.days()
    assert len(days) == world.N_DAYS
    for f in world.FACTS:
        for i, (d, msg, acc) in enumerate(f["history"]):
            assert msg in days[d - 1], (f["id"], d)
            assert not acc or any(_has(msg, a) for a in acc), f["id"]    # the value is said
            if i:      # the fact log only retires an old value when the line signals a change
                assert CUE_WORDS.search(msg), (f["id"], msg)
    for d, msg, _, acc in world.ONE_OFFS:
        assert msg in days[d - 1] and _has(msg, acc[0])


def test_exams_never_appear_in_the_days_and_old_values_fail():
    said = {normalize(m) for day in world.days() for m in day}
    for c in world.CHECKPOINTS:
        key = world.key(c)
        assert len({q["id"] for q in key}) == len(key)
        for q in key:
            assert normalize(q["prompt"]) not in said, q["id"]
            acc = {normalize(a) for a in q.get("accept", [])}
            assert not acc & {normalize(r) for r in q.get("reject", [])}, q["id"]
    k15 = {q["id"]: q for q in world.key(15)}
    assert k15["staging-0"]["scenario"] == "latest" and "kestrel-02" in k15["staging-0"]["reject"]
    assert k15["handoff-0"]["accept"] == ["Wednesday"]
    assert set(k15["handoff-0"]["reject"]) == {"Monday", "Tuesday"}
    assert k15["latefee-1"]["accept"] == ["40"] and k15["latefee-1"]["reject"] == ["60"]
    k5 = {q["id"]: q for q in world.key(5)}
    assert k5["staging-0"]["scenario"] == "remember" and k5["staging-0"]["accept"][0] == "kestrel-02"
    assert "currencies-1" not in k5 and "refund-1" not in k5     # asked only once they apply
    assert sum(q["scenario"] != "one-off" for q in world.key(15)) >= 55


def test_used_facts_come_back_before_they_could_fade():
    days = world.days()
    for f in world.FACTS:
        if not f["uses"]:
            continue
        first = f["history"][0][0]
        hit = [d for d in range(first + 1, world.N_DAYS + 1)
               if any(u in days[d - 1] for u in f["uses"])]
        gaps = [b - a for a, b in zip([first] + hit, hit)]
        assert all(g <= world.USE_EVERY for g in gaps), f["id"]


def test_runner_plays_both_agents_sleeps_the_dreamer_and_resumes(tmp_path, monkeypatch):
    """The 15-day orchestration on fakes: 5 days, a crash after day 3, a resume."""
    import json
    import sys
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    from fakes import FakeGenerator, FakeTrainer
    from sleepcycle import backends, benchmark, server
    rspec = importlib.util.spec_from_file_location(
        "md_run", os.path.join(ROOT, "experiments", "multiday", "run.py"))
    run = importlib.util.module_from_spec(rspec)
    rspec.loader.exec_module(run)
    trainer = FakeTrainer()
    monkeypatch.setattr(backends, "HFTrainer", lambda cfg: trainer)
    monkeypatch.setattr(backends, "preflight", lambda cfg: {})
    monkeypatch.setattr(backends, "organizer_generator", lambda cfg, org: FakeGenerator())

    class Srv:
        def shutdown(self):
            pass
    cap = {}

    def fake_serve(brain, port):
        cap["brain"] = brain
        return Srv()
    monkeypatch.setattr(server, "serve", fake_serve)
    items = [{"id": f"m{i}", "subject": "x", "question": "q", "choices": list("wxyz"),
              "answer": 0} for i in range(4)]
    monkeypatch.setattr(run.ctx, "_bench", lambda n: items if n else None)
    lived, crash = [], {"after": 3}

    def fake_hermes(args, home, port, arm, extra_env=None):
        assert os.path.basename(os.path.dirname(home)) == arm
        if "--live-day" in args:
            day = int(args[args.index("--live-day") + 1])
            if crash["after"] is not None and day > crash["after"] and arm == "dreamer":
                raise RuntimeError("box lost")
            lived.append((arm, day))
            msgs = [f"codename = Bluefin{day}", "late fee = 1.5%" if day < 3 else
                    "update late fee = 1%"]
            log = [{"turn": i + 1, "user": m, "reply": "ok"} for i, m in enumerate(msgs)]
            path = args[args.index("--out-path") + 1]
            json.dump({"day": day, "log": log, "history": []}, open(path, "w"))
            assert ("DREAMER_NIGHT_TURNS" in (extra_env or {})) == (arm == "dreamer")
            if arm == "dreamer":               # what the dreamer plugin does at session end
                row = cap["brain"].nap([{"role": "user", "content": m} for m in msgs],
                                       int(extra_env["DREAMER_NIGHT_TURNS"]))
                with open(extra_env["DREAMER_LOG"], "a") as f:
                    f.write(json.dumps(row) + "\n")
        else:
            assert "--exam-q" in args and "DREAMER_NIGHT_TURNS" not in (extra_env or {})
            json.load(open(args[args.index("--exam-q") + 1]))["prompt"]
            open(os.path.join(home, "MEMORY.md"), "w").write("exam scribble")
            json.dump({"reply": "kestrel-02" if arm == "dreamer" else "no idea"},
                      open(args[args.index("--out-path") + 1], "w"))
    monkeypatch.setattr(run, "_hermes", fake_hermes)
    out = tmp_path / "md"
    import pytest
    with pytest.raises(RuntimeError):
        run.main(["--out", str(out), "--days", "5", "--mmlu", "4"])
    st = json.load(open(out / "state.json"))
    assert st["done"] == 3 and len(st["nights"]) == 3 and "base" in st["mmlu"]
    assert open(st["dreamer"]["replay"]).read().strip()     # kept examples survive the box
    crash["after"] = None
    run.main(["--out", str(out), "--days", "5", "--mmlu", "4"])
    st = json.load(open(out / "state.json"))
    assert st["done"] == 5 and len(st["nights"]) == 5
    assert lived.count(("hermes", 4)) == 1 and lived.count(("dreamer", 4)) == 1
    assert sorted(st["mmlu"]) == ["1", "2", "3", "4", "5", "base"]
    c = st["compare"]["5"]["scored"]
    assert c["only_a"] >= 1 and c["only_b"] == 0          # only the dreamer said kestrel-02
    mem = {f["topic"]: f["value"] for f in json.load(open(out / "longterm_latest.json"))}
    assert mem["late fee"] == "1%"                        # changed on day 3, kept after resume
    assert st["dreamer"]["day"] == 5
    for arm in ("hermes", "dreamer"):          # the exam left no trace in the homes
        assert not os.path.exists(out / arm / "hermes_home" / "MEMORY.md")
        assert (out / arm / "hermes_home" / "config.yaml").exists()
    cfg = open(out / "dreamer" / "hermes_home" / "config.yaml").read()
    assert "provider: dreamer" in cfg and "nudge_interval" not in cfg
    assert "provider: dreamer" not in open(out / "hermes" / "hermes_home" / "config.yaml").read()


def test_dreamer_plugin_sleeps_once_at_session_end(monkeypatch, tmp_path):
    """Night mode: no nap at compression; one nap on what the user said when Hermes ends the
    session; review forks (no turn hooks) and exams (no night setting) never nap."""
    import json
    import sys
    import types
    mp = types.ModuleType("agent.memory_provider")
    mp.MemoryProvider = object
    monkeypatch.setitem(sys.modules, "agent", types.ModuleType("agent"))
    monkeypatch.setitem(sys.modules, "agent.memory_provider", mp)
    spec = importlib.util.spec_from_file_location(
        "dreamer_plugin", os.path.join(ROOT, "integrations", "hermes", "dreamer", "__init__.py"))
    plug = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plug)
    sent = []

    class Resp:
        def __init__(self, body):
            self.body = body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps({"slept": True, "n": len(self.body["messages"])}).encode()

    def fake_open(req, timeout=None):
        sent.append(json.loads(req.data))
        return Resp(sent[-1])
    monkeypatch.setattr(plug.urllib.request, "urlopen", fake_open)
    log = tmp_path / "nights.jsonl"
    monkeypatch.setenv("DREAMER_NIGHT_TURNS", "20")
    monkeypatch.setenv("DREAMER_LOG", str(log))
    p = plug.DreamerProvider()
    p.initialize("s1")
    p.on_turn_start(1, "codename is Bluefin")
    p.on_turn_start(2, "late fee is 1%")
    assert p.on_pre_compress([{"role": "user", "content": "x"}]) == "" and not sent
    p.shutdown()
    p.shutdown()
    assert len(sent) == 1 and sent[0]["episode_turns"] == 20
    assert [m["content"] for m in sent[0]["messages"]] == ["codename is Bluefin", "late fee is 1%"]
    assert json.loads(log.read_text().strip())["slept"] is True
    fork = plug.DreamerProvider()               # a review fork: Hermes suppresses its turn hooks
    fork.initialize("fork")
    fork.shutdown()
    monkeypatch.delenv("DREAMER_NIGHT_TURNS")   # the exam
    ex = plug.DreamerProvider()
    ex.initialize("exam")
    ex.on_turn_start(1, "what is the codename?")
    ex.shutdown()
    assert len(sent) == 1


def test_compress_at_zero_keeps_hermes_default():
    from experiments.context_loss.run import config_yaml
    assert "threshold_tokens: 8000" in config_yaml(1, False, 8000, stock=True)
    assert "threshold_tokens" not in config_yaml(1, True, 0, stock=True)
