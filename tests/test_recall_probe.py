import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "experiments", "recall_probe"))

import probe  # noqa: E402

QS = json.load(open(os.path.join(ROOT, "experiments", "recall_probe", "questions.json")))
TEACH = json.load(open(os.path.join(ROOT, "experiments", "context_loss", "session.json")))["teach"]


def test_every_question_is_answered_by_what_the_user_said():
    for q in QS:
        scores = {probe.score(q, line) for line in TEACH}
        if q["kind"] == "fact":
            assert "hit" in scores, q["id"]
        else:
            assert scores & {"new", "both"}, q["id"]
            assert scores & {"old", "both"}, q["id"]


def test_score_tells_old_from_new():
    fee = next(q for q in QS if q["id"] == "u_late_fee")
    assert probe.score(fee, "It is 1% per month.") == "new"
    assert probe.score(fee, "1.5% per month after 30 days.") == "old"
    assert probe.score(fee, "It was 1.5%, now 1%.") == "both"
    assert probe.score(fee, "No idea.") == "miss"
    budget = next(q for q in QS if q["id"] == "u_budget")
    assert probe.score(budget, "The cap is $6,000 a month.") == "new"
    assert probe.score(budget, "$4,800 per month") == "old"


def test_summary_and_arm_parsing():
    rows = [{"kind": "fact", "score": "hit"}, {"kind": "fact", "score": "miss"},
            {"kind": "update", "score": "new"}, {"kind": "update", "score": "old"}]
    s = probe.summarize(rows)
    assert s["facts"] == "1/2" and s["updates_new"] == "1/2" and s["updates_old"] == "1/2"
    assert s["total"] == "2/4"
    assert probe.parse_arm("base=") == ("base", None)
    assert probe.parse_arm("slept=/x/a") == ("slept", "/x/a")


def test_sweep_arms_change_only_the_training_settings():
    import sweep
    from sleepcycle.config import DEFAULT
    for name, (lr, targets) in sweep.ARMS.items():
        cfg = sweep.arm_config(DEFAULT, lr, targets)
        assert cfg.train.learning_rate == lr and cfg.train.lora_targets == tuple(targets)
        assert cfg.train.train_steps == DEFAULT.train.train_steps and cfg.sleep == DEFAULT.sleep
    assert DEFAULT.train.learning_rate == 5e-6                     # the default is untouched
