import importlib.util
import os

from sleepcycle import rem
from sleepcycle.config import DEFAULT

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "dream_noise", os.path.join(ROOT, "experiments", "dream_noise", "run.py"))
dn = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dn)


def test_levels_change_only_the_noise():
    for name, scale in dn.LEVELS:
        cfg = dn.level_config(DEFAULT, scale, 30)
        assert cfg.sleep.expert_scale == scale and cfg.sleep.dreams_per_round == 30
        assert cfg.sleep.expert_mode == ("noise" if scale else "off")
        assert cfg.train == DEFAULT.train
    assert DEFAULT.sleep.expert_scale == 0.002            # the engine's default is untouched


def test_fates_and_summary():
    a, b, c = (rem.Dream("e", q) for q in ("ask a", "ask b", "ask c"))
    assert dn.fates([a, b, c], [a, b], [a]) == ["passed", "not novel", "not real"]
    rows = [{"level": "none", "request": "ask a", "fate": "passed"},
            {"level": "1%", "request": "Ask A", "fate": "not real"},
            {"level": "1%", "request": "ask z", "fate": "not novel"}]
    s = dn.summarize(rows)
    assert s["none"] == {"dreams": 1, "real": 1, "novel": 1, "same_as_no_noise": 1}
    assert s["1%"] == {"dreams": 2, "real": 1, "novel": 0, "same_as_no_noise": 1}
