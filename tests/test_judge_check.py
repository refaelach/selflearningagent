import importlib.util
import os

from fakes import FakeGenerator

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "judge_check", os.path.join(ROOT, "experiments", "judge_check", "run.py"))
jc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(jc)


def test_check_set_is_balanced_and_well_formed():
    d = jc.load()
    assert set(d) == {"same_details", "same_question", "still_good", "grounded"}
    for kind, items in d.items():
        labels = [x["label"] for x in items]
        assert len(items) >= 10 and 0.3 <= sum(labels) / len(labels) <= 0.7, kind


def test_every_kind_runs_through_the_real_prompts():
    d = jc.load()
    for kind, items in d.items():
        said = jc.verdicts(FakeGenerator(), kind, items)
        assert len(said) == len(items) and all(isinstance(v, bool) for v in said)


def test_score_counts_both_error_kinds():
    items = [{"label": True}, {"label": False}, {"label": True}]
    r = jc.score(items, [True, True, False])
    assert r["agree"] == "1/3" and len(r["wrong_pass"]) == 1 and len(r["wrong_fail"]) == 1
