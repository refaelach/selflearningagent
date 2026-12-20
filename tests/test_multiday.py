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
