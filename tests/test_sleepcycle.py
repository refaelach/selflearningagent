import dataclasses
import json
import os

import pytest

from sleepcycle import backends, gate, nrem, quiz, rem
from sleepcycle.config import DEFAULT, SleepConfig
from sleepcycle.day import Episode, load_day
from sleepcycle.night import run_night
from sleepcycle.experts import ExpertPool
from sleepcycle.organize import candidates, organize, parse_facts
from sleepcycle.reward import normalize, select_dreams

from fakes import FakeGenerator, FakeTrainer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXP = os.path.join(ROOT, "experiments", "remember_yesterday")


# ---------- day loading ----------

def test_load_day_reads_md_and_both_jsonl_shapes(tmp_path):
    (tmp_path / "a.md").write_text("user: hi\nassistant: hello\n")
    (tmp_path / "b.jsonl").write_text(
        json.dumps({"role": "system", "content": "sys"}) + "\n"
        + json.dumps({"role": "user", "content": "x = 1"}) + "\n")
    (tmp_path / "c.jsonl").write_text(
        json.dumps({"conversations": [{"from": "human", "value": "q"},
                                      {"from": "gpt", "value": "a"}]}) + "\n"
        + json.dumps({"conversations": [{"from": "human", "value": "q2"}]}) + "\n")
    (tmp_path / "empty.md").write_text("   ")
    eps = load_day(str(tmp_path))
    assert [e.id for e in eps] == ["a", "b", "c#0", "c#1"]
    assert eps[1].text == "user: x = 1"            # system turns are left out
    assert eps[2].text == "user: q\nassistant: a"


# ---------- pure pieces ----------

def test_parse_qa_and_split():
    pairs = nrem.parse_qa("Q: one?\nA: 1\nnoise\nQ: two?\nA: 2\nQ: one?\nA: dup")
    assert pairs == [("one?", "1"), ("two?", "2")]
    probes = [nrem.Probe(ep, f"q{ep}{i}", "a") for ep in "ab" for i in range(4)]
    train, hold = nrem.split_probes(probes, 0.25, seed=1)
    assert len(hold) == 2 and {p.episode_id for p in hold} == {"a", "b"}
    assert not set(train) & set(hold)


def test_imitation_reward_and_selection():
    picked = select_dreams(list("abcdef"), [6, 5, 4, 3, 2, 1], k=3, b=1, seed=0)
    assert picked[:2] == ["a", "b"] and picked[2] in "cdef" and len(picked) == 3
    assert select_dreams(["a"], [1], k=3, b=1) == ["a"]


def test_backend_pure_helpers():
    assert backends.mask_prompt([1, 2, 3, 4], 2) == [-100, -100, 3, 4]
    assert backends.batch_plan(32, 4) == (4, 8)
    assert backends.resolve_max_steps(40, 8, 32) == 16          # 8 epochs x ceil(40/32)
    assert backends.train_steps(DEFAULT.train, 7) == 20         # 20 epochs x 1 batch
    assert backends.train_steps(DEFAULT.train, 137) == 100      # = the sweep's 100 steps
    assert backends.train_steps(DEFAULT.train, 190) == 120      # 20 epochs x 6 batches
    assert backends.train_steps(DEFAULT.train, 267) == 120      # 15-day run night 10: was 180
    uncapped = dataclasses.replace(DEFAULT.train, max_train_steps=0)
    assert backends.train_steps(uncapped, 267) == 180
    assert DEFAULT.train.learning_rate == 2e-4 and DEFAULT.train.loss_on == "completion"
    assert "down_proj" in DEFAULT.train.lora_targets and DEFAULT.sleep.expert_scale == 0.002
    padded = backends.pad_rows([{"input_ids": [1], "attention_mask": [1], "labels": [1]},
                                {"input_ids": [1, 2], "attention_mask": [1, 1],
                                 "labels": [-100, 2]}], pad_id=0)
    assert padded["input_ids"] == [[1, 0], [1, 2]]
    assert padded["labels"][0] == [1, -100]


def test_comprehension_covers_every_line_in_batches():
    lines = [f"k{i} = v{i}" for i in range(30)]
    eps = [Episode("e1", "\n".join(lines))]
    cfg = SleepConfig(comprehend_batch=12)
    probes = nrem.comprehend(FakeGenerator(), eps, cfg)
    assert len(probes) == 30 and len(nrem.line_batches(eps[0].text, 12)) == 3


def test_dreams_use_bands_and_a_fresh_expert_per_micro_batch():
    gen = FakeGenerator()
    cfg = SleepConfig(dreams_per_round=12, micro_batch=3, seed=0)
    eps = [Episode("e1", "codename = Bluefin\nlaunch = March 3"),
           Episode("e2", "db = Postgres\nbackups = 35 days")]
    dreams = rem.dream(gen, eps, cfg, round_idx=0, pool=ExpertPool())
    assert {d.request for d in dreams} == {f"Remind me, what is the {k}?"
                                           for k in ("codename", "launch", "db", "backups")}
    # 8 focus (3 micro-batches of 3) + 4 wild (2): a fresh, non-zero expert per micro-batch
    assert len(gen.expert_seeds) == 5 and all(gen.expert_seeds)
    assert len(set(gen.expert_seeds)) == 5
    off = FakeGenerator()
    rem.dream(off, eps, SleepConfig(expert_mode="off", dreams_per_round=6), 0, pool=ExpertPool())
    assert off.expert_seeds == []


def test_expert_pool_mixes_fresh_and_stable_experts():
    import random
    pool = ExpertPool(p_random=0.0)
    assert pool.sample(random.Random(0))[0] == "__random__"        # empty pool: always fresh
    pool.add("adapter-a")
    h, seed = pool.sample(random.Random(0))
    assert h == "adapter-a" and seed == pool.sample(random.Random(1))[1] and seed > 0


def test_ground_and_novelty_filters():
    eps = [Episode("e1", "codename = Bluefin")]
    ds = [rem.Dream("e1", "Remind me, what is the codename?", "The codename is Bluefin"),
          rem.Dream("e1", "Say hi", "INVENTED fact")]
    real = rem.ground_filter(FakeGenerator(), ds, eps)
    assert [d.response for d in real] == ["The codename is Bluefin"]
    judge = FakeGenerator()
    assert rem.novel_filter(FakeGenerator(), real, set(), judge) == real
    assert rem.novel_filter(FakeGenerator(), real, {normalize(real[0].request)}, judge) == []
    knows = FakeGenerator(memory=[(real[0].request, real[0].response)])
    assert rem.novel_filter(knows, real, set(), judge) == []        # already known: not novel
    # Reworded but the same fact -> not novel; a different value -> novel.
    reworded = FakeGenerator(memory=[(real[0].request, "Bluefin, that's our codename")])
    assert rem.novel_filter(reworded, real, set(), judge) == []
    wrong = FakeGenerator(memory=[(real[0].request, "It's Redfin")])
    assert rem.novel_filter(wrong, real, set(), judge) == real


def test_later_episodes_correct_stale_values():
    """A reply or check written from an early episode sees what changed later that day."""
    eps = [Episode("e1", "fee = 1.5%\ncodename = Bluefin"), Episode("e2", "fee = 1%")]
    notes = rem.with_later(eps)
    assert "fee = 1%" in notes["e1"] and notes["e2"] == "fee = 1%"
    cfg = SleepConfig()
    stale = rem.Dream("e1", "Remind me, what is the fee?")
    [edit] = rem.write_responses(FakeGenerator(), [stale], eps, cfg)
    assert edit.response == "The fee is 1%"                  # latest value, not 1.5%
    # the self-quiz and the real-check for the early episode are shown the later change too
    seen = []

    class Recording(FakeGenerator):
        def generate_many(self, system, prompts, **kw):
            seen.extend(prompts)
            return super().generate_many(system, prompts, **kw)

    nrem.comprehend(Recording(), eps, cfg)
    rem.ground_filter(Recording(), [edit], eps)
    early = [p for p in seen if "fee = 1.5%" in p]
    assert len(early) == 2 and all("Later the same day" in p and "fee = 1%" in p for p in early)


def test_dreams_skip_small_talk_lines():
    gen = FakeGenerator()
    eps = [Episode("e1", "codename = Bluefin\nexplain DNS please"),
           Episode("e2", "tell me a joke\nhow does TCP work")]
    lines = rem.fact_lines(gen, eps)
    assert lines == {"e1": ["codename = Bluefin"], "e2": []}
    dreams = rem.dream(gen, eps, SleepConfig(dreams_per_round=6, expert_mode="off"), 0,
                       pool=ExpertPool(), lines=lines)
    assert dreams and {d.episode_id for d in dreams} == {"e1"}
    assert {d.request for d in dreams} == {"Remind me, what is the codename?"}
    # no fact anywhere: fall back to every line rather than dream nothing
    none = rem.dream(gen, eps, SleepConfig(dreams_per_round=4, expert_mode="off"), 0,
                     pool=ExpertPool(), lines={"e1": [], "e2": []})
    assert none


def test_gate_questions_never_reach_training():
    ds = [rem.Dream("e1", "What is the codename?", "Bluefin"),
          rem.Dream("e1", "When is launch?", "March 17"),
          rem.Dream("e2", "What is the codename?", "Bluefin")]
    hold = [nrem.Probe("e1", "what is the codename", "Bluefin")]
    kept = rem.drop_gate_questions(FakeGenerator(), ds, hold)
    assert [(d.episode_id, d.request) for d in kept] == [("e1", "When is launch?"),
                                                         ("e2", "What is the codename?")]


def test_gate_scores_by_meaning():
    probes = [nrem.Probe("e1", "What is the codename?", "Bluefin")]
    student = FakeGenerator(memory=[("What is the codename?", "It is called Bluefin, I recall")])
    judge = FakeGenerator()
    ref = gate.reference_answers(judge)
    recall, retention = gate.recall_and_retention(student, probes, ref, judge)
    assert recall == 1.0 and retention == 1.0                        # reworded, still right
    broken = FakeGenerator(memory=[("What is the codename?", "Redfin")], damaged=True)
    assert gate.recall_and_retention(broken, probes, ref, judge) == (0.0, 0.0)
    assert len(gate.RETENTION_PROMPTS) >= 20


def test_quiz_grading():
    assert quiz.is_correct("We launch on March 3.", ["March 3"])
    assert not quiz.is_correct("We launch on March 30.", ["March 3"])
    assert quiz.is_correct("It's in bluefin_core", ["bluefin_core"])


# ---------- the night ----------

def _day(tmp_path):
    d = tmp_path / "day"
    d.mkdir()
    (d / "s1.md").write_text("codename = Bluefin\nlaunch = March 3\nstaging = kestrel-02\n"
                             "budget = 4800\n")
    (d / "s2.md").write_text("database = Postgres\nbackups = 35 days\neditor = Helix\n"
                             "report day = Thursday\n")
    return str(d)


def test_organize_keeps_the_newest_value_and_logs_the_old_one():
    eps = [Episode("e1", "user: fee = 1.5%\nuser: codename = Bluefin"),
           Episode("e2", "user: hello there\nuser: fee = 1%")]
    new, log = organize(FakeGenerator(), eps)
    assert [e.id for e in new] == ["e1", "e2"]
    assert new[0].text == "user: codename = Bluefin"          # the line held only the old fee
    assert new[1].text == "user: hello there\nuser: fee = 1%"   # word for word
    assert log == [{"kind": "replaced", "episode": "e1", "line": "user: fee = 1.5%",
                    "old": "fee: 1.5%", "new": "fee: 1%", "by": "user: fee = 1%"}]
    same, none = organize(FakeGenerator(), [Episode("e1", "a = 1\nb = 2\na = 1")])
    assert same[0].text == "a = 1\nb = 2\na = 1" and none == []   # a repeat changes nothing


def test_organize_rewrites_only_the_replaced_fact_of_a_line():
    eps = [Episode("e1", "user: owner = Ido\nuser: billing = Paylane"),
           Episode("e2", "user: owner = Shira")]
    new, log = organize(FakeGenerator(), eps)
    assert new[0].text == "user: billing = Paylane" and new[1].text == "user: owner = Shira"
    assert len(log) == 1 and log[0]["old"] == "owner: Ido"


def test_organize_widens_an_update_worded_differently():
    # no shared words, so the shortlist finds nothing; the line has a change word, so the most
    # recent facts are offered too and the alias is found
    eps = [Episode("e1", "user: owner = Ido\nuser: database = Postgres"),
           Episode("e2", "user: update billing lead = Shira")]
    new, log = organize(FakeGenerator(), eps)
    assert new[0].text == "user: database = Postgres"
    assert [r["kind"] for r in log] == ["replaced"] and log[0]["old"] == "owner: Ido"


def test_organize_keeps_facts_that_can_both_be_true_and_reports_unresolved_changes():
    eps = [Episode("e1", "user: pet = a dog Rex"), Episode("e2", "user: pet = a second dog Max"),
           Episode("e3", "user: update office = Haifa")]
    new, log = organize(FakeGenerator(), eps)
    assert new[0].text == "user: pet = a dog Rex"           # the answer held both values
    assert [r["kind"] for r in log] == ["unresolved change"]
    assert log[0]["line"] == "user: update office = Haifa"


def test_organizer_parses_facts_and_only_offers_related_candidates():
    assert parse_facts("- customer service owner: Shira\n2. tickets go to: Shira\nNONE") == [
        ("customer service owner", "Shira"), ("tickets go to", "Shira")]
    assert parse_facts("NONE") == [] and parse_facts("no colon here") == []
    slots = [{"topic": "customer service owner", "value": "Danny", "line": 0},
             {"topic": "budget cap", "value": "$4,800 a month", "line": 1}, None]
    assert candidates("customer service owner", "Shira", slots) == [0]
    assert candidates("standup time", "11:45", slots) == []      # nothing shared: no model call


def test_night_never_trains_on_a_stale_value(tmp_path):
    d = tmp_path / "day"
    d.mkdir()
    (d / "s1.md").write_text("codename = Bluefin\nlate fee = 1.5%\nstaging = kestrel-02\n")
    (d / "s2.md").write_text("database = Postgres\nlate fee = 1%\nreport day = Thursday\n")
    trainer = FakeTrainer()
    out = tmp_path / "out"
    run_night(str(d), str(out), trainer, DEFAULT)
    trained = [c for m, _ in trainer.adapters.values() for p in m for c in p]
    assert trained and not any("1.5%" in t for t in trained)
    assert any("1%" in t for t in trained)
    replaced = [json.loads(l) for l in (out / "organized.jsonl").read_text().splitlines()]
    assert [(r["kind"], r["old"]) for r in replaced] == [("replaced", "late fee: 1.5%")]
    assert "1.5%" not in "".join(p.read_text() for p in (out / "organized").iterdir())


def test_night_can_keep_the_notes_current_with_the_fact_log(tmp_path):
    import dataclasses
    d = tmp_path / "day"
    d.mkdir()
    (d / "s1.md").write_text("codename = Bluefin\nlate fee = 1.5%\n")
    (d / "s2.md").write_text("database = Postgres\nlate fee = 1% now\n")
    trainer = FakeTrainer()
    out = tmp_path / "out"
    cfg = dataclasses.replace(DEFAULT, organizer=dataclasses.replace(DEFAULT.organizer,
                                                                     method="factlog"))
    run_night(str(d), str(out), trainer, cfg)
    trained = [c for m, _ in trainer.adapters.values() for p in m for c in p]
    assert trained and not any("1.5%" in t for t in trained)
    replaced = [json.loads(l) for l in (out / "organized.jsonl").read_text().splitlines()]
    assert [(r["kind"], r["old"]) for r in replaced] == [("replaced", "late fee: 1.5%")]


def test_night_improves_recall_and_writes_outputs(tmp_path):
    trainer = FakeTrainer()
    rep = run_night(_day(tmp_path), str(tmp_path / "out"), trainer, DEFAULT)
    assert rep["recall_before"] < 0.5 and rep["recall_after"] == 1.0
    assert rep["slept"] and rep["rounds"][0]["kept"]
    assert not rep["rounds"][-1]["kept"]            # stops at the first round that doesn't improve
    assert os.path.exists(tmp_path / "out" / "report.json")
    kept = (tmp_path / "out" / "kept.jsonl").read_text().splitlines()
    assert rep["comprehension_adapter"] and rep["consolidation"]["kept"]
    assert kept and {json.loads(l)["source"] for l in kept} == {"distill"}
    comp = [c for c in trainer.calls if c[0].endswith("comprehension0")]
    assert comp and set(comp[0][2]) == {"nrem"}                   # comprehension: its own adapter
    rounds = [c for c in trainer.calls if "round" in c[0]]
    srcs = set(rounds[0][2])                         # task: the self-quiz pairs + dreams
    assert "rehearsal" in srcs                       # + the base model's general answers
    srcs -= {"rehearsal"}
    assert rounds and srcs in ({"nrem", "rem:focus"}, {"nrem", "rem:focus", "rem:wild"})
    assert "nrem" in rep and rep["nrem"]["examples"] > 0      # NREM consolidation was gated


def test_no_dreaming_arm_sleeps_on_the_self_quiz_only(tmp_path):
    from dataclasses import replace
    cfg = replace(DEFAULT, sleep=replace(DEFAULT.sleep, dream=False))
    trainer = FakeTrainer()
    rep = run_night(_day(tmp_path), str(tmp_path / "out"), trainer, cfg)
    assert rep["rounds"] == [] and not any("round" in c[0] for c in trainer.calls)
    assert not (tmp_path / "out" / "dreams.jsonl").exists()
    assert "nrem" in rep


def test_night_logs_every_dream_with_its_fate(tmp_path):
    rep = run_night(_day(tmp_path), str(tmp_path / "out"), FakeTrainer(), DEFAULT)
    rows = [json.loads(l) for l in (tmp_path / "out" / "dreams.jsonl").read_text().splitlines()]
    fates = {"gate question", "no reply", "not real", "not novel", "not selected", "selected"}
    assert rows and all(r["fate"] in fates for r in rows)
    for row in rep["rounds"]:
        mine = [r for r in rows if r["round"] == row["round"]]
        assert len(mine) >= row["dreams"]
        assert sum(r["fate"] == "selected" for r in mine) == row["selected"]
    assert all(r["expert"].startswith(("random:", "learned:")) and r["temperature"] > 0
               for r in rows)


def test_dream_log_names_the_first_filter_a_dream_failed():
    mk = lambda q: rem.Dream("e", q, response="r")  # noqa: E731
    a, b, c, d, e = (mk(x) for x in "abcde")
    rows = rem.dream_log([a, b, c, d, e], [a, b, c, d, e], [a, b, c, d], [a, b, c], [a, b],
                         [a], [])
    assert [r["fate"] for r in rows] == ["not selected", "not novel", "gate question",
                                         "not real", "no reply"]


def test_holdout_probes_are_not_trained_on_until_the_gate_has_judged(tmp_path):
    import dataclasses
    day = _day(tmp_path)
    eps = load_day(day)
    probes = nrem.comprehend(FakeGenerator(), eps, DEFAULT.sleep)
    _, hold = nrem.split_probes(probes, DEFAULT.sleep.probe_holdout_frac, DEFAULT.sleep.seed)
    held = {p.question for p in hold}
    # every gated candidate trains without the held-out questions
    off = dataclasses.replace(DEFAULT, sleep=dataclasses.replace(DEFAULT.sleep,
                                                                 train_on_holdout=False))
    run_night(day, str(tmp_path / "off"), FakeTrainer(), off)
    trained = {json.loads(l)["prompt"]
               for l in (tmp_path / "off" / "kept.jsonl").read_text().splitlines()}
    assert hold and not held & trained
    # then the kept recipe is trained once more on all of them
    rep = run_night(day, str(tmp_path / "on"), FakeTrainer(), DEFAULT)
    trained = {json.loads(l)["prompt"]
               for l in (tmp_path / "on" / "kept.jsonl").read_text().splitlines()}
    assert held <= trained and rep["adapter"].endswith("consolidated_all")
    assert rep["consolidation"]["all_examples"] == len(trained)


def test_retention_veto_reverts_the_night(tmp_path):
    trainer = FakeTrainer(damage_from_round=0)      # every candidate breaks general answers
    rep = run_night(_day(tmp_path), str(tmp_path / "out"), trainer, DEFAULT)
    assert not rep["slept"] and rep["adapter"] is None
    assert rep["rounds"][0]["retention"] < DEFAULT.sleep.retention_floor
    assert len(rep["rounds"]) == 1


def test_distillation_runs_when_every_round_is_reverted(tmp_path):
    # 15-day run, night 2: the REM round failed retention, so the night never distilled.
    import dataclasses
    trainer = FakeTrainer(damage_from_round=0, spare="consolidated")
    rep = run_night(_day(tmp_path), str(tmp_path / "out"), trainer, DEFAULT)
    assert not any(r["kept"] for r in rep["rounds"]) and not rep["nrem"]["kept"]
    assert rep["consolidation"]["kept"] and rep["slept"]
    assert "consolidated" in rep["adapter"] or rep["adapter"].endswith("adapter")
    off = dataclasses.replace(DEFAULT, sleep=dataclasses.replace(DEFAULT.sleep,
                                                                 distill_always=False))
    (tmp_path / "b").mkdir()
    rep2 = run_night(_day(tmp_path / "b"), str(tmp_path / "out2"),
                     FakeTrainer(damage_from_round=0, spare="consolidated"), off)
    assert "consolidation" not in rep2 and not rep2["slept"]


def test_second_night_trains_fresh_on_replay_plus_new(tmp_path):
    trainer = FakeTrainer()
    r1 = run_night(_day(tmp_path), str(tmp_path / "n1"), trainer, DEFAULT)
    replay = [json.loads(l) for l in (tmp_path / "n1" / "kept.jsonl").read_text().splitlines()]
    d2 = tmp_path / "day2"
    d2.mkdir()
    (d2 / "s.md").write_text("talk city = Lisbon\ntalk date = April 22\nvenue = Hall B\n"
                             "host = Dana\n")
    n = len(trainer.calls)
    r2 = run_night(str(d2), str(tmp_path / "n2"), trainer, DEFAULT,
                   init_adapter=r1["adapter"], replay=replay)
    task = [c for c in trainer.calls[n:] if "round" in c[0] or "consolidated" in c[0]]
    assert task and all(c[1] > len(replay) for c in task)          # replay + tonight, from scratch
    assert r2["slept"]
    gen = trainer.generator_with(r2["adapter"]) if r2["adapter"] in trainer.adapters else None
    assert gen is None or gen.generate_many(nrem.MEMORY_SYSTEM, ["What is the codename?"])[0] \
        == "Bluefin"                                               # night 1 not forgotten


# ---------- experiment materials (the answer key must be honest) ----------

def test_answer_key_is_grounded_in_day1():
    day_text = normalize(" ".join(e.text for e in load_day(os.path.join(EXP, "day1"))))
    key = quiz.load_key(os.path.join(EXP, "answer_key.json"))
    assert len(key) == 20 and len({q["id"] for q in key}) == 20
    for q in key:
        assert any(f" {normalize(a)} " in f" {day_text} " for a in q["accept"]), q["id"]


def test_retention_key_is_well_formed():
    key = quiz.load_key(os.path.join(EXP, "retention_key.json"))
    assert len(key) == 12 and all(q["accept"] for q in key)


def test_experiment_rejects_unknown_arms():
    import importlib.util
    spec = importlib.util.spec_from_file_location("exp_run", os.path.join(EXP, "run.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    with pytest.raises(SystemExit):
        mod.main(["--arms", "sleepless,dreamy"])


def test_pretrained_downloads_when_the_local_cache_is_partial():
    from sleepcycle.backends import _pretrained
    calls = []

    class Tok:
        @staticmethod
        def from_pretrained(model_id, local_files_only=False, **kw):
            calls.append(local_files_only)
            if local_files_only:   # what a config-only cache does to the tokenizer
                raise AttributeError("'NoneType' object has no attribute 'endswith'")
            return "tok"

    assert _pretrained(Tok, "m") == "tok"
    assert calls == [True, False]


def test_adapter_switch_reuses_the_resident_base(monkeypatch):
    """Base <-> adapter switches swap LoRA layers on the loaded model; only a new model id
    reloads from disk."""
    import sys
    import types
    loads, events = [], []

    class Base:
        def eval(self):
            return self

    class Peft:
        def __init__(self, base, path):
            self.base, self.path = base, path
            events.append(("wrap", path))

        @classmethod
        def from_pretrained(cls, base, path):
            return cls(base, path)

        def unload(self):
            events.append(("unload", self.path))
            return self.base

        def eval(self):
            return self

    class Auto:
        @staticmethod
        def from_pretrained(model_id, **kw):
            loads.append(model_id)
            return Base()

    monkeypatch.setitem(sys.modules, "torch", types.SimpleNamespace(bfloat16="bf16"))
    monkeypatch.setitem(sys.modules, "transformers",
                        types.SimpleNamespace(AutoModelForCausalLM=Auto))
    monkeypatch.setitem(sys.modules, "peft", types.SimpleNamespace(PeftModel=Peft))
    monkeypatch.setattr(backends, "_tokenizer", lambda mid: "tok")
    monkeypatch.setattr(backends, "_free_live", lambda: backends._LIVE.update(
        key=None, model=None, tok=None))
    backends._LIVE.update(key=None, model=None, tok=None)
    try:
        m0, _ = backends._load("m")
        m1, _ = backends._load("m", "/a/one")
        m2, _ = backends._load("m", "/a/two")
        m3, _ = backends._load("m")
        assert loads == ["m"]
        assert isinstance(m1, Peft) and m1.base is m0 and m2.base is m0 and m3 is m0
        assert events == [("wrap", "/a/one"), ("unload", "/a/one"), ("wrap", "/a/two"),
                          ("unload", "/a/two")]
        backends._load("other")
        assert loads == ["m", "other"]
    finally:
        backends._LIVE.update(key=None, model=None, tok=None)


def test_organizer_cases_are_well_formed_and_scored():
    import importlib.util
    path = os.path.join(os.path.dirname(__file__), "..", "experiments", "context_loss",
                        "organize_check.py")
    spec = importlib.util.spec_from_file_location("organize_check", path)
    oc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(oc)
    cases = json.load(open(oc.CASES, encoding="utf-8"))
    assert len({c["id"] for c in cases}) == len(cases) >= 15
    for c in cases:
        assert all(0 <= i < len(c["lines"]) for i in c["by"])
        assert all(any(v.lower() in l.lower() for l in c["lines"]) for v in c["stale"] + c["keep"])
    c = next(c for c in cases if c["id"] == "owner-change")
    upd = "user: Update: Shira handles customer service from now on."
    assert oc.score_case(c, upd)["pass"]
    assert oc.score_case(c, "user: customer service owner: Danny\n" + upd)["stale"] == ["Danny"]
    assert oc.score_case(c, "user: Customer service is handled by Danny.")["lost"] == ["Shira"]


def test_organizer_grounds_facts_and_reads_current_value_answers():
    from sleepcycle.organize import grounded, replaced_by
    assert parse_facts("topic: late fee\nvalue: 1.5% per month\ntopic: value: 9") == [
        ("late fee", "1.5% per month")]
    assert parse_facts("Here are the facts:\nupdate: x\ntax service: Ledgerly") == [
        ("tax service", "Ledgerly")]
    line = "Update: the late fee drops to 1% per month."
    assert grounded("1% per month", line) and not grounded("1.5% per month", line)
    assert not grounded("America/New_York", line)          # made up, or copied from elsewhere
    assert replaced_by("Shira", "Danny", "Shira")
    assert not replaced_by("Rex and Max", "a dog, Rex", "a second dog, Max")
    assert not replaced_by("kestrel-02", "kestrel-02", "6,000 dollars a month")
    assert replaced_by("1% per month", "1.5% per month", "1% per month")
    assert replaced_by("Wednesdays and Fridays", "Tuesdays and Fridays", "Wednesday and Friday")
    assert not replaced_by("kestrel-02", "kestrel-02", "kestrel-02")   # same value: no change


def test_organizer_full_days_are_well_formed_and_scored():
    import importlib.util
    path = os.path.join(os.path.dirname(__file__), "..", "experiments", "context_loss",
                        "organize_check.py")
    spec = importlib.util.spec_from_file_location("organize_check", path)
    oc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(oc)
    days = json.load(open(oc.DAYS, encoding="utf-8"))
    assert len(days) == 3
    for d in days:
        assert len(d["hours"]) == 9 and all(2 <= len(v) <= 5 for v in d["hours"].values())
        text = "\n".join(l for v in d["hours"].values() for l in v)
        for c in d["changes"]:
            assert c["by"] in text.splitlines()
            assert all(v.lower() in text.lower() for v in c["stale"] + c["current"])
        assert all(v.lower() in text.lower() for v in d["keep"])
        raw = "\n".join(e.text for e in oc.day_episodes(d))
        before = oc.score_day(d, raw)
        assert before["changes_ok"] == 0 and before["lost"] == []   # unorganized: all stale


def test_normalize_keeps_hebrew_so_hebrew_notes_can_be_matched():
    from sleepcycle.reward import normalize
    assert normalize("תקציב הענן: 4,800 דולר!") == "תקציב הענן 4 800 דולר"
    slots = [{"topic": "תקציב ענן", "value": "4,800 דולר", "line": 0},
             {"topic": "שרת בדיקות", "value": "kestrel-02", "line": 1}]
    assert candidates("תקציב ענן", "6,000 דולר", slots) == [0]


def test_reasoning_answers_keep_only_what_follows_the_thinking():
    from sleepcycle.backends import split_thinking
    assert split_thinking("<think>old 1.5%, later 1%</think>\n1% per month") == "1% per month"
    assert split_thinking("1% per month") == "1% per month"
    assert split_thinking("<think>still thinking about 1.5") == ""   # ran out of room: no answer


def test_organizers_are_approved_and_not_chinese():
    from sleepcycle.config import DEFAULT, ORGANIZERS
    banned = ("deepseek", "qwen", "kimi", "moonshot", "glm", "zhipu", "minimax")
    assert DEFAULT.organizer.model_id == ""                 # default: the agent's own model
    for org in ORGANIZERS.values():
        assert not any(b in org.model_id.lower() for b in banned)


def test_organizer_gives_a_reasoning_model_room_to_think():
    gen = FakeGenerator()
    seen = []
    real = gen.generate_many

    def spy(system, prompts, max_new_tokens=0, **kw):
        seen.append(max_new_tokens)
        return real(system, prompts, max_new_tokens=max_new_tokens, **kw)

    gen.generate_many = spy
    organize(gen, [Episode("d", "user: fee = 1.5%\nuser: update fee = 1%")], think=500)
    assert seen and min(seen) >= 500


def test_unfinished_thinking_is_no_answer():
    from sleepcycle.backends import _decode

    class Tok:
        all_special_tokens = ["</s>"]

        def decode(self, ids, skip_special_tokens=False):
            text = "".join(ids)
            return text.replace("</s>", "") if skip_special_tokens else text

    assert _decode(Tok(), ["fee is 1.5", " or 1"], thinks=True) == ""     # template opened <think>
    assert _decode(Tok(), ["hmm</think>", "1%", "</s>"], thinks=True) == "1%"
    assert _decode(Tok(), ["1%", "</s>"]) == "1%"


def test_mistral_fallback_template_renders_system_and_user():
    jinja2 = pytest.importorskip("jinja2")
    from sleepcycle.backends import MISTRAL_TEMPLATE
    out = jinja2.Template(MISTRAL_TEMPLATE).render(
        bos_token="<s>", eos_token="</s>",
        messages=[{"role": "system", "content": "S"}, {"role": "user", "content": "U"}])
    assert out == "<s>[SYSTEM_PROMPT]S[/SYSTEM_PROMPT][INST]U[/INST]"


def test_hosted_organizer_answers_in_parallel_and_counts_tokens():
    from types import SimpleNamespace as NS
    from sleepcycle.backends import BedrockGenerator, HFGenerator, organizer_generator
    from sleepcycle.config import DEFAULT, ORGANIZERS
    assert isinstance(organizer_generator(DEFAULT, ORGANIZERS["haiku"]), BedrockGenerator)
    assert isinstance(organizer_generator(DEFAULT, ORGANIZERS["dicta-24b"]), HFGenerator)

    class Client:
        class messages:                      # noqa: N801 - mirrors the SDK shape
            @staticmethod
            def create(**kw):
                text = kw["messages"][0]["content"]
                stop = "refusal" if "refuse" in text else "end_turn"
                return NS(stop_reason=stop, usage=NS(input_tokens=10, output_tokens=3),
                          content=[NS(type="thinking"), NS(type="text", text=f" re:{text} ")])
    g = BedrockGenerator()
    g._client, g._model = Client(), "m"
    assert g.generate_many("sys", ["a", "b", "please refuse"], 24) == ["re:a", "re:b", ""]
    assert g.usage["calls"] == 3 and g.usage["input"] == 30 and g.usage["output"] == 9


# ---------- fact log: one call per line, the whole sheet in view, code applies newest-wins ----------

def test_factlog_keeps_the_newest_value_and_rewrites_only_the_retired_fact():
    from sleepcycle.factlog import factlog
    eps = [Episode("e1", "user: owner = Ido\nuser: billing = Paylane\nuser: fee = 1.5%"),
           Episode("e2", "user: hello there\nuser: fee = 1% now\nuser: update billing lead = Shira")]
    new, log = factlog(FakeGenerator(), eps)
    assert [e.id for e in new] == ["e1", "e2"]
    assert new[0].text == "user: billing = Paylane"
    assert new[1].text == ("user: hello there\nuser: fee = 1% now\n"
                           "user: update billing lead = Shira")
    assert [(r["kind"], r["old"]) for r in log] == [("replaced", "fee: 1.5%"),
                                                     ("replaced", "owner: Ido")]
    assert log[1]["new"] == "owner: Shira"          # the update keeps the sheet's topic


def test_factlog_needs_a_change_cue_and_a_yes_before_it_retires_a_fact():
    from sleepcycle.factlog import factlog
    # no change word in the line: the new value is added next to the old one, nothing is retired
    new, log = factlog(FakeGenerator(), [Episode("e", "user: server = kestrel-02\n"
                                                      "user: server = kestrel-02 logs 7 days")])
    assert new[0].text == "user: server = kestrel-02\nuser: server = kestrel-02 logs 7 days"
    assert [r["kind"] for r in log] == ["no change cue"]
    # a change word, but the confirm question says the old fact still holds: kept too
    new, log = factlog(FakeGenerator(), [Episode("e", "user: refunds = Dana\n"
                                                      "user: refunds = back to the card KEEP")])
    assert new[0].text == "user: refunds = Dana\nuser: refunds = back to the card KEEP"
    assert [r["kind"] for r in log] == ["not confirmed", "unresolved change"]


def test_factlog_leaves_repeats_and_additions_alone():
    from sleepcycle.factlog import factlog
    same, none = factlog(FakeGenerator(), [Episode("e1", "a = 1\nb = 2\na = 1")])
    assert same[0].text == "a = 1\nb = 2\na = 1" and none == []
    both, log = factlog(FakeGenerator(), [Episode("e1", "user: pet = a dog Rex\n"
                                                         "user: pet = a second dog Max")])
    assert both[0].text == "user: pet = a dog Rex\nuser: pet = a second dog Max" and log == []


def test_factlog_fixes_a_wrong_fact_number_by_topic():
    from sleepcycle.factlog import factlog

    class Scripted:
        def __init__(self, replies):
            self.replies = list(replies)

        def generate_many(self, system, prompts, **kw):
            return [self.replies.pop(0) for _ in prompts]

    eps = [Episode("e", "user: red = errors\nuser: sign-off = Avi\nuser: Lior signs off now")]
    new, log = factlog(Scripted(["ADD | error color: red", "ADD | sign-off: Avi",
                                 "UPDATE 1 | sign-off: Lior", "YES"]), eps)
    assert new[0].text == "user: red = errors\nuser: Lior signs off now"
    assert [r["kind"] for r in log] == ["wrong number", "replaced"]
    assert log[1]["old"] == "sign-off: Avi"
    # no live fact with that topic: kept as new, nothing retired
    new, log = factlog(Scripted(["ADD | error color: red", "UPDATE 1 | sign-off: Lior"]),
                       [Episode("e", "user: red = errors\nuser: Lior signs off now")])
    assert new[0].text == "user: red = errors\nuser: Lior signs off now"
    assert [r["kind"] for r in log] == ["wrong number", "unresolved change"]


def test_factlog_never_retires_one_fact_twice_and_retires_restated_copies():
    from sleepcycle.factlog import factlog

    class Scripted:
        def __init__(self, replies):
            self.replies = list(replies)

        def generate_many(self, system, prompts, **kw):
            return [self.replies.pop(0) for _ in prompts]

    # the second UPDATE has the wrong number and its topic points at the slot the first one
    # already retires: it is kept as new, not a second retirement (used to crash the night)
    eps = [Episode("e", "user: red = errors\nuser: sign-off = Avi\nuser: Lior signs off now")]
    new, log = factlog(Scripted(["ADD | error color: red", "ADD | sign-off: Avi",
                                 "UPDATE 2 | sign-off: Lior\nUPDATE 1 | sign-off: Lior", "YES"]), eps)
    assert new[0].text == "user: red = errors\nuser: Lior signs off now"
    assert [r["kind"] for r in log] == ["wrong number", "replaced"]
    # a line that restates the fact (SAME) and a second copy (ADD twice) go when it changes
    eps = [Episode("e", "user: staging = kestrel-02\nuser: staging is still kestrel-02\n"
                        "user: staging: kestrel-02\nuser: what is staging?\n"
                        "user: staging moved to kestrel-05 now")]
    new, log = factlog(Scripted(["ADD | staging: kestrel-02", "SAME 1", "ADD | staging: kestrel-02",
                                 "SAME 1", "UPDATE 1 | staging: kestrel-05", "YES"]), eps)
    assert new[0].text == "user: what is staging?\nuser: staging moved to kestrel-05 now"
    assert [r["kind"] for r in log] == ["replaced", "replaced"]


def test_factlog_one_change_retires_only_the_fact_the_line_names():
    from sleepcycle.factlog import factlog

    class Scripted:
        def __init__(self, replies):
            self.replies = list(replies)

        def generate_many(self, system, prompts, **kw):
            return [self.replies.pop(0) for _ in prompts]

    # tool pilot, night 2: a new manager in Holon also retired the one of Beit Shemesh
    old = Episode("mem", "note: field manager: Yossi Peretz (beit shemesh, yossi@hagal.co.il)\n"
                         "note: field manager: Moran Levi (ashdod, moran@hagal.co.il)\n"
                         "note: field manager: Avi Dahan (holon, avi@hagal.co.il)")
    line = ("user: From today Shira Azulay (shira@hagal.co.il) is the field manager in Holon. "
            "Avi moved to the new Haifa project")
    new = "field manager: Shira Azulay (holon, shira@hagal.co.il)"
    for reply in (f"UPDATE 1 | {new}", f"UPDATE 1 | {new}\nUPDATE 3 | {new}",
                  f"UPDATE 3 | {new}\nUPDATE 1 | {new}"):
        sheet = []
        _, log = factlog(Scripted([reply, "YES", "YES"]), [old, Episode("e", line)], seed="mem",
                         sheet=sheet)
        assert [r["old"][:18] for r in log if r["kind"] == "replaced"] == ["field manager: Avi"]
        assert [f["value"].split()[0] for f in sheet] == ["Yossi", "Moran", "Shira"]
    # a wrong number whose topic fits several facts, none of them named: nothing is retired
    old = Episode("mem", "note: worker: Vikram\nnote: reason: flu\nnote: reason: work accident")
    sheet = []
    _, log = factlog(Scripted(["UPDATE 1 | reason: ran away", "NONE", "NONE"]),
                     [old, Episode("e", "user: now Vikram ran away")], seed="mem", sheet=sheet)
    assert [r["kind"] for r in log] == ["wrong number", "another one", "unresolved change"]
    assert len(sheet) == 4


def test_factlog_keeps_changes_said_by_name_in_long_labels_or_with_another_article():
    from sleepcycle.factlog import factlog, parse_ops

    class Scripted:
        def __init__(self, replies):
            self.replies = list(replies)

        def generate_many(self, system, prompts, **kw):
            return [self.replies.pop(0) for _ in prompts]

    def run(notes, line, *replies):
        judge, sheet = Scripted(replies), []
        factlog(judge, [Episode("m", notes), Episode("d", line)], seed="m", sheet=sheet)
        assert judge.replies == []
        return [f"{f['topic']}: {f['value']}" for f in sheet]

    assert parse_ops("ADD | orders: Dana Levi: discount: 5%") == [
        ("ADD", None, "orders: dana levi: discount", "5%")]
    from sleepcycle.consolidate import _label, _value
    assert (_label("orders: Dana Levi: discount: 8%"), _value("orders: Dana Levi: discount: 8%")) == (
        "orders, Dana Levi, discount", "8%") and _value("standup: 11:15") == "11:15"
    # one value of one person, not a whole new line about the topic
    assert run("note: orders: dana levi 77: discount: 5%", "Small fix: Dana's discount should be 8%, not 5%.",
               "UPDATE 1 | orders: Dana Levi 77: discount: 8%", "YES") == [
        "orders: dana levi 77: discount: 8%"]
    # the line says only the name; the sheet has the whole of it
    notes = "note: keys: Omer (omer@x.com)\nnote: north branch: Noa Bar (haifa, noa@x.com)"
    line = "Omer gave the keys to Noa. from now on ask her"
    assert run(notes, line, "UPDATE 1 | keys: Noa Bar (haifa, noa@x.com)", "NONE", "YES") == [
        "north branch: Noa Bar (haifa, noa@x.com)", "keys: Noa Bar (haifa, noa@x.com)"]
    assert run(notes, line, "UPDATE 1 | keys: Noa Bar", "NONE", "YES")[-1] == "keys: Noa Bar"
    # ... but a detail that stands nowhere is still made up
    assert run(notes, line, "UPDATE 1 | keys: Noa Bar (eilat branch, second floor)",
               "NONE")[0].startswith("keys: Omer")
    # another article is the same label
    assert run("note: the tax office contact: Gadi", "we have a new tax office contact, Lihi",
               "UPDATE 1 | tax office contact: Lihi", "YES") == ["tax office contact: Lihi"]
    # "changed" to what it already says: nothing is replaced, and the new one next to it is asked about
    notes = "note: manager: Avi (holon)\nnote: manager: Moran (ashdod)"
    line = "From today Shira is the manager in Holon, Avi moved"
    assert run(notes, line, "UPDATE 1 | manager: Avi (holon)\nADD | manager: Shira (holon)", "ANSWER: 1",
               "ANSWER: 2", "YES") == ["manager: Moran (ashdod)", "manager: Shira (holon)"]


def test_factlog_picks_by_meaning_when_the_words_do_not_say_which_fact_changed():
    from sleepcycle.factlog import factlog

    class Scripted:
        def __init__(self, replies):
            self.replies, self.asked = list(replies), []

        def generate_many(self, system, prompts, **kw):
            self.asked += prompts
            return [self.replies.pop(0) for _ in prompts]

    old = Episode("mem", "note: field manager: Yossi (beit shemesh)\nnote: field manager: Moran "
                         "(ashdod)\nnote: field manager: Avi (holon)")
    day = Episode("e", "user: the south site is a mess\nuser: we have a new field manager, Shira")

    def run(*replies):
        judge, sheet = Scripted(["NONE", *replies]), []
        _, log = factlog(judge, [old, day], seed="mem", sheet=sheet)
        assert judge.replies == []
        return [f["value"].split()[0] for f in sheet], [r["kind"] for r in log], judge.asked

    # the model guesses Yossi; side by side it picks Moran, in both orders (2 of 3, 2 of 3)
    for first in ("UPDATE 1 | field manager: Shira", "ADD | field manager: Shira"):
        names, kinds, asked = run(first, "2", "2", "YES")
        assert names == ["Yossi", "Avi", "Shira"] and kinds == ["replaced"]
    assert "1. Yossi (beit shemesh)" in asked[2] and "1. Avi (holon)" in asked[3]
    assert "the south site is a mess" in asked[2]          # the lines before are in view
    # always the first on the list, or it says so: it cannot tell, so nobody is crossed out
    for pick in (("1", "1"), ("UNCLEAR", "UNCLEAR"), ("2", "NONE"), ("7", "7")):
        names, kinds, _ = run("UPDATE 1 | field manager: Shira", *pick)
        assert names == ["Yossi", "Moran", "Avi", "Shira"]
        assert kinds == ["unclear which", "another one"]
    # one more next to them
    names, kinds, _ = run("ADD | field manager: Shira", "NONE", "NONE")
    assert names == ["Yossi", "Moran", "Avi", "Shira"] and kinds == []
    # picked, but the last question says the old fact still holds
    names, kinds, _ = run("UPDATE 1 | field manager: Shira", "2", "2", "NO", "field manager")
    assert names == ["Yossi", "Moran", "Avi", "Shira"] and kinds == ["not confirmed"]


def test_factlog_reads_the_last_line_of_a_reasoned_pick_and_a_plain_new_price():
    from sleepcycle.factlog import factlog, new_amount, which_fact

    class Says:
        def __init__(self, *replies):
            self.replies = list(replies)

        def generate_many(self, system, prompts, **kw):
            return [self.replies.pop(0) for _ in prompts]
    slots = [{"topic": "field manager", "value": v} for v in ("Yossi", "Moran", "Avi")]

    def pick(*r):
        return which_fact(Says(*r), slots, [0, 1, 2], "line", "field manager: Shira", "")
    assert pick("Since 2026 the mess is in ashdod.\nANSWER: 2", "It is fact 2.\nANSWER: fact 2") == 1
    assert pick("ANSWER: NONE", "One more.\n**ANSWER: NONE**") == "none"
    assert pick("ANSWER: 1", "ANSWER: 1") == "unclear"          # the first on the list, twice
    assert pick("The new line says 2 people", "2") == "unclear"  # cut off before its answer
    assert new_amount("180 shekels", "195 shekels") and not new_amount("180 shekels", "180 shekels")
    assert not new_amount("11:00", "11:15") and not new_amount("180 shekels", "3 vans")
    assert new_amount("1.5%", "1%") and not new_amount("Bluefin1", "Bluefin2")
    assert not new_amount("kestrel-02", "kestrel-03") and not new_amount("mon 7:30", "mon 8:00")

    def sheet_after(line, *replies):
        sheet = []
        factlog(Says(*replies), [Episode("m", "note: mattress price: 180 shekels"),
                                 Episode("d", "user: " + line)], seed="m", sheet=sheet)
        return [f["value"] for f in sheet]
    up = "UPDATE 1 | mattress price: 195 shekels"
    assert sheet_after("a mattress costs 195 shekels already", up, "YES") == ["195 shekels"]
    assert sheet_after("a big mattress costs 195 shekels", up, "NO", "big mattress") == ["180 shekels", "195 shekels"]


def test_factlog_asks_again_about_a_part_it_left_out():
    """Pilot v10: "the deposit went up" got SAME, and the old amount was practised every night."""
    from sleepcycle.factlog import factlog

    class Says:
        def __init__(self, *replies):
            self.replies = list(replies)

        def generate_many(self, system, prompts, **kw):
            return [self.replies.pop(0) for _ in prompts]

    def after(line, *replies, notes="note: deposit: 720 shekels a month"):
        judge, sheet = Says(*replies), []
        _, log = factlog(judge, [Episode("m", notes), Episode("d", line)], seed="m", sheet=sheet)
        assert judge.replies == []
        return [f"{f['topic']}: {f['value']}" for f in sheet], [r["kind"] for r in log]
    up = "UPDATE 1 | deposit: 750 shekels a month"
    line = "the deposit went up. from now on its 750 shekels a month per worker"
    assert after(line, "SAME 1", up, "YES") == (["deposit: 750 shekels a month"],
                                                ["asked again", "replaced"])
    facts, _ = after("the inspection is on march 10. theres place for 8 workers in the flat",
                     "ADD | places in the flat: 8 workers", "ADD | inspection: march 10")
    assert facts[1:] == ["places in the flat: 8 workers", "inspection: march 10"]
    assert after("the coffee machine is fixed now", "NONE", "NONE")[0] == [
        "deposit: 720 shekels a month"]
    # nothing is asked when every part is there, or when there is nothing to hold on to
    assert "asked again" not in after("the new code is 5520", "ADD | code: 5520")[1]
    assert after("thanks, have a good one", "NONE")[1] == []
    # a refused update does not keep the topic of the fact it could not replace
    facts, kinds = after("the monthly bus card is 225 shekels", "UPDATE 1 | deposit: 225 shekels",
                         "monthly bus card")
    assert facts == ["deposit: 720 shekels a month", "monthly bus card: 225 shekels"]
    assert kinds == ["no change cue"]


def test_contacts_take_the_name_that_fits_the_address():
    from sleepcycle.rulepractice import contacts
    known = contacts("From today Shira Azulay (shira.azulay@h.co.il) is the manager in Holon\n"
                     "Yossi Peretz is beit shemesh (yossi.peretz@h.co.il), Moran Levi ashdod "
                     "(moran.levi@h.co.il)\nEmail 2027-01-25 from Galit Mor <galit@mor-cpa.co.il>\n"
                     "leaks go to the Fix Team (help@h.co.il)")
    assert known == {"shira.azulay@h.co.il": "Shira Azulay", "yossi.peretz@h.co.il": "Yossi Peretz",
                     "moran.levi@h.co.il": "Moran Levi", "galit@mor-cpa.co.il": "Galit Mor",
                     "help@h.co.il": "Fix Team"}
    assert contacts("email Moran (moran.levi@h.co.il) a day before", known) == known


def test_factlog_does_not_rewrite_a_line_into_a_guessed_fact():
    from sleepcycle.factlog import factlog

    class Scripted:
        def __init__(self, replies):
            self.replies = list(replies)

        def generate_many(self, system, prompts, **kw):
            return [self.replies.pop(0) for _ in prompts]

    # run 9: the standup line was also logged as "handoff time: 11:15" (an UPDATE of the
    # handoff, refused for want of a change word). When the standup moved, the line must go,
    # not turn into a wrong handoff fact.
    eps = [Episode("e", "user: handoff = 11:00\nuser: standup is daily at 11:15\n"
                        "user: standup moves to 11:45 now")]
    new, log = factlog(Scripted(["ADD | handoff time: 11:00",
                                 "ADD | standup time: 11:15\nUPDATE 1 | handoff time: 11:15",
                                 "UPDATE 2 | standup time: 11:45", "YES"]), eps)
    assert new[0].text == "user: handoff = 11:00\nuser: standup moves to 11:45 now"
    assert [r["kind"] for r in log] == ["no change cue", "replaced"]


def test_factlog_guards_the_model_answers():
    from sleepcycle.factlog import MAX_UPDATES, factlog, parse_ops, render_sheet
    assert parse_ops("UPDATE 2 | Standup Time: 11:45\n- ADD | dog: Max\nSAME 1\nNONE\n"
                     "UPDATE | x: y\nADD 3\nchatter") == [
        ("UPDATE", 2, "standup time", "11:45"), ("ADD", None, "dog", "Max"), ("SAME", 1, None, None)]
    assert render_sheet([None, {"topic": "a", "value": "1"}]) == "2. a: 1"

    class Scripted:
        def __init__(self, replies):
            self.replies = list(replies)

        def generate_many(self, system, prompts, **kw):
            return [self.replies.pop(0) for _ in prompts]

    lines = [f"user: f{i} = v{i}" for i in range(5)]
    first = [f"ADD | f{i}: v{i}" for i in range(5)]
    # one line tries to retire every fact; only MAX_UPDATES go, the rest are refused and kept
    grab = "\n".join(f"UPDATE {i + 1} | f{i}: w" for i in range(5))
    new, log = factlog(Scripted(first + [grab] + ["YES"] * MAX_UPDATES),
                       [Episode("e", "\n".join(lines + ["user: all w now"]))])
    kinds = [r["kind"] for r in log]
    assert kinds.count("replaced") == MAX_UPDATES and kinds.count("refused") == 5 - MAX_UPDATES
    # an UPDATE naming no live fact becomes an ADD; a value not in the line is dropped
    new, log = factlog(Scripted(["ADD | a: 1", "UPDATE 9 | a: 2\nADD | b: 77"]),
                       [Episode("e", "user: a = 1\nuser: a is 2 now")])
    assert log == [{"kind": "unresolved change", "episode": "e", "line": "user: a is 2 now",
                    "facts": ["a: 2"]}]
    assert new[0].text == "user: a = 1\nuser: a is 2 now"


def test_organizer_check_counts_the_facts_that_must_survive():
    import importlib.util
    spec = importlib.util.spec_from_file_location("oc", "experiments/context_loss/organize_check.py")
    oc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(oc)
    keep = [{"fact": "main db", "re": r"bluefin_core\b"}, {"fact": "staging", "re": r"staging.*kestrel-02"}]
    assert oc.kept("user: Staging is kestrel-02\nuser: db is bluefin_core_staging", keep) == {
        "kept": 1, "of": 2, "missing": ["main db"]}


def test_organizer_check_command_line_passes_the_methods(monkeypatch):
    import importlib.util
    path = os.path.join(os.path.dirname(__file__), "..", "experiments", "context_loss",
                        "organize_check.py")
    spec = importlib.util.spec_from_file_location("organize_check", path)
    oc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(oc)
    seen = []
    monkeypatch.setattr(oc, "run_one", lambda *a: seen.append(a))
    oc.main(["--day", "d", "--out", "o", "--organizers", "m", "--methods", "organizer,factlog"])
    oc.main(["--day", "d", "--out", "o", "--organizers", "m"])
    assert seen == [("m", "d", "o", ["organizer", "factlog"]), ("m", "d", "o", ["organizer"])]
    assert set(oc.METHODS) == {"organizer", "factlog"}


def test_runner_picks_new_jobs_in_order_and_keeps_the_model_loaded():
    import importlib.util
    spec = importlib.util.spec_from_file_location("runner", "experiments/runner.py")
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    assert runner.pending(["02-b.json", "01-a.json", "notes.txt", "00-x.json"], {"00-x"}) == [
        "01-a.json", "02-b.json"]
    diff = "diff --git a/sleepcycle/backends.py b/sleepcycle/backends.py\n+x\ndiff --git a/t b/t\n"
    assert runner.touched(diff) == {"sleepcycle/backends.py", "t"}
    calls = []

    class Check:
        def run_one(self, name, day, out, methods, keep=False):
            calls.append((name, day, out, methods, keep))

    job = {"organizers": "m4,m8", "methods": "organizer,factlog", "day": "/d"}
    dropped = []
    same = dict(model_of=lambda n: "mistral", drop=dropped.append)
    assert runner.run_job(job, "/o", check=Check(), **same) == "ok"
    assert calls == [("m4", "/d", "/o", ["organizer", "factlog"], True),
                     ("m8", "/d", "/o", ["organizer", "factlog"], True)]
    assert dropped == []                            # 4-bit and 8-bit share the files
    # a job on another model deletes the old one first; a method error shows in the status
    class Broken:
        def run_one(self, name, day, out, methods, keep=False):
            return {"error": "CUDA out of memory"}

    status = runner.run_job({"organizers": "d", "day": "/d"}, "/o", check=Broken(),
                            model_of=lambda n: "dicta", drop=dropped.append)
    assert dropped == ["mistral"] and status == "error: d: CUDA out of memory"
    # a patch to a module the runner cannot reload in place restarts it
    assert runner.needs_restart({"sleepcycle/nrem.py"})
    assert runner.needs_restart({"sleepcycle/backends.py"})
    assert not runner.needs_restart({"sleepcycle/factlog.py", "experiments/context_loss/x.json"})


def test_the_8bit_organizer_loads_in_8bit_only():
    from sleepcycle.backends import organizer_generator
    from sleepcycle.config import DEFAULT, ORGANIZERS
    g8 = organizer_generator(DEFAULT, ORGANIZERS["mistral-small-3.1-24b-8bit"])
    g4 = organizer_generator(DEFAULT, ORGANIZERS["mistral-small-3.1-24b"])
    assert (g8.quant8, g8.quant4) == (True, False) and (g4.quant8, g4.quant4) == (False, True)
    assert g8.model_id == g4.model_id


def test_distilled_answers_do_not_cite_notes():
    from sleepcycle.consolidate import unsourced
    assert unsourced("According to the session notes, refunds over $500 need Dana.") == \
        "Refunds over $500 need Dana."
    assert unsourced("Based on the information provided in the session notes, the cap is 200.") == \
        "The cap is 200."
    assert unsourced("Based on the notes, invoices start with BF.") == "Invoices start with BF."
    assert unsourced("The main branch is trunk.") == "The main branch is trunk."
    assert unsourced("Lior signs off, as the session notes say.") is None
    assert unsourced("") is None


def test_changed_facts_get_practice_requests_and_gate_questions():
    from sleepcycle.consolidate import change_probes, change_requests, changed_facts
    replaced = [{"kind": "replaced", "episode": "e1", "old": "csv cap: 50,000 rows",
                 "new": "csv cap: 100,000 rows"},
                {"kind": "replaced", "episode": "e2", "old": "csv cap: 50,000 rows",
                 "new": "csv cap: 100,000 rows"},
                {"kind": "no change cue", "episode": "e1", "old": "a: 1", "new": "a: 2"}]
    changes = changed_facts(replaced)
    assert changes == [("e1", "csv cap: 50,000 rows", "csv cap: 100,000 rows")]

    class Writer:
        def generate_many(self, system, prompts, max_new_tokens=0, **kw):
            assert "Before: csv cap: 50,000 rows" in prompts[0] and "100,000" in prompts[0]
            return ['1. Split an 80,000-row export for me.\n- "Is the cap still 50,000?"\n'
                    'ok\n2) Export 90,000 rows.\n3. One more request here.']
    assert change_requests(Writer(), changes, n=3) == [
        ("e1", "Split an 80,000-row export for me."), ("e1", "Is the cap still 50,000?"),
        ("e1", "Export 90,000 rows.")]
    assert change_requests(Writer(), changes, n=0) == []
    (p,) = change_probes(changes)
    assert (p.episode_id, p.question, p.answer) == ("e1", "What is the csv cap now?", "100,000 rows")


def test_night_practises_a_changed_fact_and_gates_on_it(tmp_path):
    import dataclasses
    d = tmp_path / "day"
    d.mkdir()
    (d / "s1.md").write_text("codename = Bluefin\nlate fee = 1.5%\nstaging = kestrel-02\n")
    (d / "s2.md").write_text("database = Postgres\nlate fee = 1%\nreport day = Thursday\n")
    on, off = FakeTrainer(), FakeTrainer()
    rep_on = run_night(str(d), str(tmp_path / "on"), on, DEFAULT)
    cfg = dataclasses.replace(DEFAULT, sleep=dataclasses.replace(
        DEFAULT.sleep, change_practice=0, change_probes=False))
    rep_off = run_night(str(d), str(tmp_path / "off"), off, cfg)
    assert rep_on["holdout"] == rep_off["holdout"] + 1          # "What is the late fee now?"
    prompts = [json.loads(l)["prompt"] for l in (tmp_path / "on" / "kept.jsonl").read_text().splitlines()]
    assert "For the invoice, what is the late fee?" in prompts
    off_prompts = (tmp_path / "off" / "kept.jsonl").read_text()
    assert "For the invoice" not in off_prompts
    assert not any("still 1.5%" in q for q in prompts)       # unsupported answer: dropped
    trained = [c for m, _ in on.adapters.values() for p in m for c in p]
    assert not any("1.5%" in t for t in trained)


# ---------- long-term memory across nights: newest wins, replay what is used, fade the rest ----------

def test_longterm_update_pick_and_fade():
    from sleepcycle import longterm as lt
    F = lt.Fact
    store = [F("late fee", "1.5%", 1, 1), F("staging", "kestrel-02", 1, 1),
             F("printer", "room 4", 1, 1), F("codename", "Bluefin", 2, 2)]
    sheet = [{"topic": "staging", "value": "kestrel-02", "episode": lt.MEMORY_ID},
             {"topic": "printer", "value": "room 4", "episode": lt.MEMORY_ID},
             {"topic": "codename", "value": "Bluefin", "episode": lt.MEMORY_ID},
             {"topic": "late fee", "value": "1%", "episode": "s1"},          # changed today
             {"topic": "database", "value": "Postgres", "episode": "s1"}]     # new today
    new = lt.update(store, sheet, day=7, today_text="user: deploy to staging tonight")
    by = {f.topic: f for f in new}
    assert (by["late fee"].value, by["late fee"].added) == ("1%", 7)          # the old value is gone
    assert by["staging"].used == 7 and by["staging"].added == 1               # mentioned today
    assert by["printer"].used == 1 and by["codename"].used == 2
    picked, faded = lt.pick(new, day=7, fade_days=6, cap=10, miss=set())
    assert [f.topic for f in faded] == ["printer"]                          # unused for 6 days
    assert [f.topic for f in picked] == ["staging", "codename"]             # used today first
    miss = {[f.topic for f in new].index("codename")}
    assert [f.topic for f in lt.pick(new, 7, 6, 1, miss)[0]] == ["staging"]
    assert [f.topic for f in lt.pick(new, 3, 6, 1, miss)[0]] == ["codename"]  # cap 1: missed wins
    assert lt.episode(picked).text == "note: staging: kestrel-02\nnote: codename: Bluefin"


def test_factlog_seed_updates_a_fact_from_an_earlier_day():
    from sleepcycle import longterm as lt
    from sleepcycle.factlog import factlog
    mem = lt.episode([lt.Fact("late fee", "1.5%", 1, 1), lt.Fact("owner", "Ido", 1, 1)])
    calls = []

    class Spy(FakeGenerator):
        def generate_many(self, system, prompts, **kw):
            calls.extend(prompts)
            return super().generate_many(system, prompts, **kw)
    sheet = []
    new, log = factlog(Spy(), [mem, Episode("s1", "user: update late fee = 1%")],
                       seed=lt.MEMORY_ID, sheet=sheet)
    assert not any("note: owner" in c.split("<line>")[-1] for c in calls)  # memory: no model call
    assert [(r["kind"], r["old"], r["new"]) for r in log] == [("replaced", "late fee: 1.5%",
                                                               "late fee: 1%")]
    assert {(s["topic"], s["value"]) for s in sheet} == {("owner", "Ido"), ("late fee", "1%")}
    assert new[0].text == "note: owner: Ido"


def test_long_term_nights_replay_old_examples_of_remembered_facts_only(tmp_path):
    # 15-day run, night 2: without yesterday's examples no fresh adapter matched the agent at
    # bedtime, so nothing was learned after night 1.
    import dataclasses
    from sleepcycle.agent import Sleeper
    cfg = dataclasses.replace(DEFAULT, organizer=dataclasses.replace(DEFAULT.organizer,
                                                                     method="factlog"))
    trainer = FakeTrainer()
    sl = Sleeper(trainer, cfg, str(tmp_path / "naps"), memory=[])
    sl.nap("user: codename = Bluefin\nuser: late fee = 1.5%\nuser: staging = kestrel-02")
    old = list(sl.replay)
    assert old and any("Bluefin" in e["completion"] for e in old)
    n = len(trainer.calls)
    sl.nap("user: update late fee = 1%\nuser: report day = Friday")
    rep = json.loads((tmp_path / "naps" / "nap1" / "report.json").read_text())
    kept_before, kept_after = rep["longterm"]["replay_examples"]
    assert kept_before == len(old) and 0 < kept_after <= kept_before
    night2 = [c for c in trainer.calls[n:] if "round" in c[0] or "consolidated" in c[0]]
    trained = [x for k, (m, _) in trainer.adapters.items() if "nap1" in k for p in m for x in p]
    assert night2 and any("Bluefin" in x for x in trained)          # yesterday's examples
    assert not any("1.5%" in x for x in trained)                    # never the changed value


def test_a_night_on_which_everything_remembered_changed(tmp_path):
    import dataclasses
    from sleepcycle.agent import Sleeper
    cfg = dataclasses.replace(DEFAULT, organizer=dataclasses.replace(DEFAULT.organizer,
                                                                     method="factlog"))
    sl = Sleeper(FakeTrainer(), cfg, str(tmp_path / "naps"), memory=[])
    rows = [sl.nap("user: late fee = 1.5%\nuser: codename = Bluefin"),
            sl.nap("user: update late fee = 1%\nuser: update codename = Redfin")]
    assert all("error" not in r for r in rows), rows
    assert {f.value for f in sl.memory} == {"1%", "Redfin"}


def test_three_nights_keep_the_newest_value_and_replay_old_facts(tmp_path):
    import dataclasses
    from sleepcycle.agent import Sleeper
    cfg = dataclasses.replace(DEFAULT, organizer=dataclasses.replace(DEFAULT.organizer,
                                                                     method="factlog"))
    trainer = FakeTrainer()
    sl = Sleeper(trainer, cfg, str(tmp_path / "naps"), memory=[])
    days = ["user: codename = Bluefin\nuser: late fee = 1.5%\nuser: staging = kestrel-02",
            "user: database = Postgres\nuser: hello there",
            "user: update late fee = 1%\nuser: report day = Friday"]
    rows = [sl.nap(d) for d in days]
    assert all("error" not in r for r in rows), rows
    assert sl.day == 3
    store = {f.topic: f.value for f in sl.memory}
    assert store["late fee"] == "1%" and store["codename"] == "Bluefin"
    assert rows[0]["longterm"]["facts"] == 3 and rows[1]["longterm"]["replayed"] == 3
    night3 = tmp_path / "naps" / "nap2"
    assert "note: codename: Bluefin" in (night3 / "organized" / "0-memory.md").read_text()
    kept = (night3 / "kept.jsonl").read_text() if (night3 / "kept.jsonl").exists() else ""
    assert "1.5%" not in kept
    trained3 = [c for k, (m, _) in trainer.adapters.items() if "nap2" in k for p in m for c in p]
    assert trained3 and not any("1.5%" in t for t in trained3)
    assert any("Bluefin" in t for t in trained3)            # a day-1 fact is still trained on day 3


# ---------- general-knowledge drift (15-day run, night 9: MMLU 350 vs 369, p = 0.014) ----------

def test_replay_cap_spreads_old_examples_over_the_replayed_facts_in_priority_order():
    from sleepcycle.longterm import Fact
    from sleepcycle.night import cap_replay
    facts = [Fact(topic=t, value=v, added=0, used=0) for t, v in
             [("codename", "Bluefin"), ("late fee", "1%"), ("staging", "kestrel-02")]]
    replay = ([{"prompt": f"codename {i}", "completion": "Bluefin"} for i in range(5)]
              + [{"prompt": f"fee {i}", "completion": "1%"} for i in range(5)]
              + [{"prompt": "staging", "completion": "kestrel-02"}])
    text_of = lambda e: f"{e['prompt']} {e['completion']}"   # noqa: E731
    out = cap_replay(replay, facts, 4, text_of)
    assert len(out) == 4
    assert [e["prompt"] for e in out] == ["codename 3", "codename 4", "fee 4", "staging"]
    assert cap_replay(replay, facts, 50, text_of) == replay


def test_rehearsal_is_in_every_task_set_but_never_kept_or_in_comprehension(tmp_path):
    from sleepcycle import rehearse
    trainer = FakeTrainer()
    rep = run_night(_day(tmp_path), str(tmp_path / "out"), trainer, DEFAULT)
    n = DEFAULT.sleep.rehearse
    assert n and len(rehearse.PROMPTS) >= n
    for out_dir, _, srcs in trainer.calls:
        k = srcs.count("rehearsal")
        assert k == (0 if "comprehension" in out_dir else n), out_dir
    kept = [json.loads(l) for l in (tmp_path / "out" / "kept.jsonl").read_text().splitlines()]
    assert rep["slept"] and kept and not any(e.get("rehearsal") for e in kept)
    off = dataclasses.replace(DEFAULT, sleep=dataclasses.replace(DEFAULT.sleep, rehearse=0))
    (tmp_path / "b").mkdir()
    t2 = FakeTrainer()
    run_night(_day(tmp_path / "b"), str(tmp_path / "out2"), t2, off)
    assert not any("rehearsal" in c[2] for c in t2.calls)


def test_rehearsal_prompts_are_not_the_gate_or_the_report_card():
    from sleepcycle import gate, rehearse
    card = {q["question"] for q in quiz.load_key(os.path.join(
        os.path.dirname(EXP), "remember_yesterday", "retention_key.json"))}
    p = set(rehearse.PROMPTS)
    assert len(p) == len(rehearse.PROMPTS) == 100
    assert not p & set(gate.RETENTION_PROMPTS) and not p & card


class _TaggedTrainer(FakeTrainer):
    def generator_with(self, adapter):
        g = super().generator_with(adapter)
        g.adapter = adapter
        return g


def _drifting(monkeypatch, bad):
    """benchmark.score where adapters whose path contains `bad` pick B, everything else A."""
    from sleepcycle import benchmark

    def score(gen, items, **_):
        pick = "B" if bad and bad in str(getattr(gen, "adapter", "")) else "A"
        rows = [{"id": q["id"], "subject": q["subject"], "answer": pick, "pick": pick,
                 "correct": False} for q in items]
        return {"correct": 0, "total": len(rows), "accuracy": 0.0, "unparsed": 0, "rows": rows}
    monkeypatch.setattr(benchmark, "score", score)


def test_drift_check_rejects_a_candidate_whose_answers_moved_away_from_the_base(tmp_path,
                                                                                monkeypatch):
    _drifting(monkeypatch, "round")
    rep = run_night(_day(tmp_path), str(tmp_path / "out"), _TaggedTrainer(), DEFAULT)
    assert rep["drift"] == {"items": 8, "floor": DEFAULT.sleep.drift_floor}
    r0 = rep["rounds"][0]
    assert r0["recall"] == 1 and r0["retention"] >= 0.9      # would have passed before
    assert r0["drift"] == 0.0 and not r0["kept"]
    assert rep["consolidation"]["drift"] == 1.0                # the distilled one is fine


def test_the_final_retrain_on_all_examples_is_gated_too(tmp_path, monkeypatch):
    _drifting(monkeypatch, "consolidated_all")
    rep = run_night(_day(tmp_path), str(tmp_path / "out"), _TaggedTrainer(), DEFAULT)
    allr = rep["consolidation"]["all"]
    assert allr["drift"] == 0.0 and not allr["kept"]
    assert rep["consolidation"]["kept"] and rep["slept"]
    assert rep["adapter"].endswith(("consolidated", "adapter"))  # the gated one, not _all
    _drifting(monkeypatch, None)
    (tmp_path / "x").mkdir()
    rep2 = run_night(_day(tmp_path / "x"), str(tmp_path / "out2"), _TaggedTrainer(), DEFAULT)
    assert rep2["consolidation"]["all"]["kept"]


def test_drift_check_is_off_at_zero_items(tmp_path):
    off = dataclasses.replace(DEFAULT, sleep=dataclasses.replace(DEFAULT.sleep, drift_items=0))
    rep = run_night(_day(tmp_path), str(tmp_path / "out"), FakeTrainer(), off)
    assert rep["drift"] is None and rep["rounds"][0]["drift"] is None


# ---------- next-run changes from the 15-day run (days 1-11) ----------

def test_holdout_has_at_least_min_questions_but_never_more_than_max_share():
    ps = [nrem.Probe(f"e{i % 2}", f"q{i}?", f"a{i}") for i in range(60)]
    tr, ho = nrem.split_probes(ps, 0.25, 0)
    assert len(ho) == 16 and len(tr) == 44                  # old split: 8 + 8
    tr, ho = nrem.split_probes(ps, 0.25, 0, min_hold=20, max_frac=0.4)
    assert len(ho) == 20 and len(tr) == 40 and {p.episode_id for p in ho} == {"e0", "e1"}
    assert not {p.question for p in tr} & {p.question for p in ho}
    small = ps[:20]
    tr, ho = nrem.split_probes(small, 0.25, 0, min_hold=20, max_frac=0.4)
    assert len(ho) == 8                                      # 40% of 20, not 20


def test_gate_keeps_a_tie_only_when_asked_and_never_at_zero():
    assert not gate.accept(0.75, 0.75, 1.0, 0.9)
    assert gate.accept(0.75, 0.75, 1.0, 0.9, ties=True)
    assert not gate.accept(0.0, 0.0, 1.0, 0.9, ties=True)    # no evidence it learned anything
    assert not gate.accept(0.75, 0.75, 0.85, 0.9, ties=True)  # retention still rules
    assert not gate.accept(0.70, 0.75, 1.0, 0.9, ties=True)


def test_nrem_candidate_is_skipped_once_the_replay_is_large(tmp_path):
    replay = [{"system": nrem.MEMORY_SYSTEM, "prompt": f"What is old fact {i}?",
               "completion": f"value {i}", "source": "distill"} for i in range(40)]
    assert DEFAULT.sleep.nrem_candidate_max_replay == 0          # off by default (nights 12-14)
    cfg = dataclasses.replace(DEFAULT, sleep=dataclasses.replace(DEFAULT.sleep,
                                                                 nrem_candidate_max_replay=40))
    trainer = FakeTrainer()
    rep = run_night(_day(tmp_path), str(tmp_path / "out"), trainer, cfg, replay=replay)
    assert rep["nrem"]["skipped"] and not rep["nrem"]["kept"]
    assert not any(c[0].endswith("nrem") for c in trainer.calls)
    rounds = [c for c in trainer.calls if "round" in c[0]]
    assert rounds and "nrem" in rounds[0][2]                 # quiz pairs still in the rounds
    (tmp_path / "b").mkdir()
    t2 = FakeTrainer()
    rep2 = run_night(_day(tmp_path / "b"), str(tmp_path / "out2"), t2, cfg,
                     replay=replay[:39])
    assert "skipped" not in rep2["nrem"] and any(c[0].endswith("nrem") for c in t2.calls)


def test_old_facts_missed_at_bedtime_get_fresh_tasks(tmp_path):
    from sleepcycle.agent import Sleeper
    cfg = dataclasses.replace(DEFAULT, organizer=dataclasses.replace(DEFAULT.organizer,
                                                                     method="factlog"))
    trainer = FakeTrainer()
    sl = Sleeper(trainer, cfg, str(tmp_path / "naps"), memory=[])
    sl.nap("user: codename = Bluefin\nuser: staging = kestrel-02")
    n = len(trainer.calls)
    sl.nap("user: report day = Friday")
    rep = json.loads((tmp_path / "naps" / "nap1" / "report.json").read_text())
    pr = rep["practice"]
    assert pr["missed_facts"] >= 1 and pr["recall"] >= 1
    distilled = [x for k, (m, _) in trainer.adapters.items() if "nap1" in k and
                 "consolidated" in k for x, _ in m]
    assert any(q.startswith("For the report, what is the") for q in distilled)
    off = dataclasses.replace(cfg, sleep=dataclasses.replace(cfg.sleep, recall_practice=0))
    t2 = FakeTrainer()
    s2 = Sleeper(t2, off, str(tmp_path / "naps2"), memory=[])
    s2.nap("user: codename = Bluefin\nuser: staging = kestrel-02")
    s2.nap("user: report day = Friday")
    rep2 = json.loads((tmp_path / "naps2" / "nap1" / "report.json").read_text())
    assert rep2["practice"]["recall"] == 0
    assert n < len(trainer.calls)


def test_standing_rules_get_tasks_where_they_apply_and_plain_facts_do_not(tmp_path):
    cfg = dataclasses.replace(DEFAULT, organizer=dataclasses.replace(DEFAULT.organizer,
                                                                     method="factlog"))
    d = tmp_path / "day"
    d.mkdir()
    (d / "s1.md").write_text("user: status format = five bullets max\nuser: codename = Bluefin\n"
                             "user: launch = March 3\n")
    trainer = FakeTrainer()
    rep = run_night(str(d), str(tmp_path / "out"), trainer, cfg)
    pr = rep["practice"]
    assert pr["rules"] == ["status format: five bullets max"] and pr["rule_tasks"] >= 1
    taught = [x for k, (m, _) in trainer.adapters.items() if "consolidated" in k for x, _ in m]
    assert any("status format" in q for q in taught)
    assert not any("For the report, what is the codename" in q for q in taught)


def test_looping_sees_only_a_reply_that_repeats_itself():
    from sleepcycle.backends import looping
    assert looping(list(range(50)) * 4) and looping([7] * 200)
    assert looping(list(range(300)) + list(range(100)) * 4)          # a good start, then a loop
    assert not looping([7] * 100) and not looping(list(range(50)) * 3)
    assert not looping([i * i % 97 + i // 9 for i in range(600)])
    # a list of rows that differ by their number is not a loop
    assert not looping([t for i in range(60) for t in (1, 2, 1000 + i, 3, 4)])
