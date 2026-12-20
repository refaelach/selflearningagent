import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pytest


@pytest.fixture(autouse=True)
def _offline_drift_items(monkeypatch):
    """The night's drift check loads MMLU validation questions; tests have no network."""
    from sleepcycle import benchmark, night
    fake = [{"id": f"s-{i}", "subject": "s", "question": f"Q{i}?",
             "choices": ["a", "b", "c", "d"], "answer": 0} for i in range(8)]
    monkeypatch.setattr(benchmark, "load_mmlu", lambda n, seed=0, split="test": fake[:n])
    night._DRIFT.clear()
    yield
    night._DRIFT.clear()
