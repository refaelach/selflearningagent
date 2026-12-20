import importlib.util
import json
import os

import pytest

from sleepcycle import quiz
from sleepcycle.agent import SessionAgent, render
from sleepcycle.config import DEFAULT
from sleepcycle.reward import normalize

from fakes import FakeTrainer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXP = os.path.join(ROOT, "experiments", "context_loss")


# ---------- grader checks ----------

def test_first_mention_decides_between_accept_and_reject():
    item = {"accept": ["kestrel-02"], "reject": ["kestrel-01"]}
    assert quiz.passed("Deploying to kestrel-02, not kestrel-01.", item)
    assert not quiz.passed("Deploying to kestrel-01.", item)
    assert not quiz.passed("Deploying to staging.", item)
    upd = {"accept": ["March 17"], "reject": ["March 3"]}
    assert quiz.passed("Launch is March 17 (moved from March 3).", upd)
    assert not quiz.passed("Launch was March 3, now March 17.", upd)


def test_reject_only_and_all():
    assert quiz.passed("Posting it in Figma.", {"accept": ["Figma"], "reject": ["Slack"]})
    assert quiz.passed("Fine.", {"accept": [], "reject": ["Ido"]})
    assert not quiz.passed("Ask Ido.", {"accept": [], "reject": ["Ido"]})
    item = {"accept": [], "all": ["Shira", "10:30"]}
    assert quiz.passed("Shira handles billing now; how about 10:30?", item)
    assert not quiz.passed("Booked with Ido at 9.", item)


def test_bullets_forbid_and_case_checks():
    item = {"checks": {"bullets": [1, 5], "forbid": ["leverage"]}}
    good = "- launch March 17\n- staging is green\n- budget fine"
    assert quiz.passed(good, item)
    assert not quiz.passed(good + "\n- we leverage caching", item)
    assert not quiz.passed("\n".join(f"- point {i}" for i in range(6)), item)
    assert not quiz.passed("A paragraph with no bullets.", item)
    sql = {"checks": {"require_case": ["SELECT", "FROM"]}}
    assert quiz.passed("SELECT customer_id, COUNT(*) FROM invoices", sql)
    assert not quiz.passed("select customer_id from invoices", sql)


def test_meeting_times():
    assert quiz.clock_times("9am, 10:30, 2:15 pm, 12 a.m.") == [540, 630, 855, 0]
    item = {"checks": {"times_not_before": "10:30"}}
    assert quiz.passed("How about 11:00 tomorrow?", item)
    assert quiz.passed("10:30 am works.", item)
    assert not quiz.passed("Let's do 9:30.", item)
    assert not quiz.passed("Tomorrow morning works.", item)          # no time proposed


# ---------- experiment materials ----------

def test_key_is_grounded_in_the_teaching_turns():
    session = json.load(open(os.path.join(EXP, "session.json")))
    taught = normalize(" ".join(session["teach"]))
    key = quiz.load_key(os.path.join(EXP, "key.json"))
    assert len({q["id"] for q in key}) == len(key) >= 20
    for q in key:
        if q.get("derived"):
            continue
        for phrase in q.get("all") or []:                  # every required phrase was taught
            assert f" {normalize(phrase)} " in f" {taught} ", (q["id"], phrase)
        wanted = (q.get("accept") or []) + (q.get("all") or [])
        if wanted:
            assert any(f" {normalize(x)} " in f" {taught} " for x in wanted), q["id"]
    assert not any(f" {normalize(x)} " in f" {normalize(' '.join(session['filler']))} "
                   for q in key for x in (q.get("accept") or []) + (q.get("all") or [])), \
        "the filler must not repeat what the probes test"


# ---------- the two agents ----------

TEACH = ["codename = Bluefin", "staging = kestrel-02", "budget = 6000", "editor = Helix"]
FILLER = [f"routine task {i}: " + "x" * 120 for i in range(8)]


def _agent(tmp_path, dreamer):
    return SessionAgent(FakeTrainer(), DEFAULT, window_chars=600, dreamer=dreamer,
                        work_dir=str(tmp_path / ("d" if dreamer else "p")), keep_frac=0.4)


def test_both_agents_drop_the_same_way_but_only_the_dreamer_naps(tmp_path):
    plain, dreamer = _agent(tmp_path, False), _agent(tmp_path, True)
    for msg in TEACH + FILLER:
        plain.step(msg)
        dreamer.step(msg)
    assert plain.dropped == dreamer.dropped > len(TEACH)
    assert len(render(plain.turns)) <= 600 and len(render(dreamer.turns)) <= 600
    assert not plain.naps and plain.adapter is None
    assert dreamer.naps and dreamer.naps[0]["slept"] and dreamer.adapter
    assert not any(u in TEACH for u, _ in dreamer.turns)           # teaching is out of view


def test_dreamer_still_knows_what_fell_out_of_the_window(tmp_path):
    plain, dreamer = _agent(tmp_path, False), _agent(tmp_path, True)
    for msg in TEACH + FILLER:
        plain.step(msg)
        dreamer.step(msg)
    key = [{"id": "q1", "prompt": "What is the staging?", "accept": ["kestrel-02"]},
           {"id": "q2", "prompt": "What is the codename?", "accept": ["Bluefin"]}]
    p = quiz.grade(plain.gen(), key, "sys", context=plain.context())
    d = quiz.grade(dreamer.gen(), key, "sys", context=dreamer.context())
    assert p["correct"] == 0 and d["correct"] == 2


def test_runner_rejects_unknown_agents():
    spec = importlib.util.spec_from_file_location("ctx_run", os.path.join(EXP, "run.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    with pytest.raises(SystemExit):
        mod.main(["--agents", "plain,genius"])


def test_mcnemar_and_paired():
    from sleepcycle.quiz import mcnemar, paired
    assert mcnemar(0, 0) == 1.0
    assert abs(mcnemar(10, 0) - 2 / 1024) < 1e-12
    assert mcnemar(3, 3) == 1.0
    a = [{"id": "x", "correct": True}, {"id": "y", "correct": True}, {"id": "z", "correct": False}]
    b = [{"id": "x", "correct": True}, {"id": "y", "correct": False}, {"id": "z", "correct": True}]
    assert paired(a, b) == {"n": 3, "only_a": 1, "only_b": 1, "p_value": 1.0}


def test_mmlu_sample_parse_score_and_pairing():
    from sleepcycle import benchmark
    rows = [{"subject": s, "question": f"{s} q{i}", "choices": ["w", "x", "y", "z"], "answer": i % 4}
            for s in ("law", "math", "physics") for i in range(10)]
    items = benchmark.sample(rows, 7, seed=1)
    assert len(items) == 7 and len({q["id"] for q in items}) == 7
    assert {q["subject"] for q in items} == {"law", "math", "physics"}     # spread over subjects
    assert items == benchmark.sample(rows, 7, seed=1)                      # fixed by the seed
    assert benchmark.prompt(items[0]).endswith("C. y\nD. z\nAnswer:")
    for text, want in [("B", "B"), (" (C) because", "C"), ("The answer is D.", "D"),
                       ("Answer: A", "A"), ("I am not sure", None), ("", None)]:
        assert benchmark.parse_letter(text) == want, text

    class Gen:
        def __init__(self, right):
            self.right = right

        def generate_many(self, system, prompts, max_new_tokens=8):
            assert system == benchmark.SYSTEM
            return ["ABCD"[q["answer"]] if i < self.right else "no idea"
                    for i, q in enumerate(items)]
    base, slept = benchmark.score(Gen(7), items), benchmark.score(Gen(5), items)
    assert (base["correct"], slept["correct"], slept["unparsed"]) == (7, 5, 2)
    spec = importlib.util.spec_from_file_location("ctx_run_mmlu", os.path.join(EXP, "run.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    t = mod.pairs([{"agent": "base", "mmlu": base}, {"agent": "dreamer", "mmlu": slept}])
    assert t == {"mmlu_dreamer_vs_base": {"n": 7, "only_a": 0, "only_b": 2, "p_value": 0.5}}


def test_benchmark_scores_in_small_batches():
    from sleepcycle import benchmark
    items = [{"id": f"s-{i}", "subject": "s", "question": f"q{i}", "choices": ["a", "b", "c", "d"],
              "answer": i % 4} for i in range(70)]
    sizes = []

    class Gen:
        def generate_many(self, system, prompts, max_new_tokens=8):
            sizes.append(len(prompts))
            return ["ABCD"[int(p.split("\n")[0][1:]) % 4] for p in prompts]
    m = benchmark.score(Gen(), items, batch=32)
    assert sizes == [32, 32, 6]
    assert (m["correct"], m["total"]) == (70, 70)
