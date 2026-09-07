import importlib.util
import json
from pathlib import Path

import pytest

from app.services.llm_provider import ProviderFailure

spec = importlib.util.spec_from_file_location(
    "smoke_ledger", Path(__file__).parents[3] / "scripts/openrouter_smoke_ledger.py",
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
Budget = module.PersistentSmokeBudget


def test_explicit_grant_preserves_history_resume_and_exhaustion(tmp_path):
    path = tmp_path / "budget.json"
    historical = [{"at": str(i), "searches": 0} for i in range(3)]
    path.write_text(json.dumps({"sha": "epoch", "initial_posts": 4,
                               "initial_searches": 1, "reservations": historical}))
    budget = Budget(path, "epoch")
    assert (budget.requests, budget.searches) == (1, 1)
    budget.grant_two_posts("approved-research-smoke")
    granted = path.read_bytes()
    budget.grant_two_posts("approved-research-smoke")
    assert path.read_bytes() == granted
    assert json.loads(granted)["reservations"] == historical
    resumed = Budget(path, "epoch")
    assert (resumed.requests, resumed.searches) == (3, 1)
    for searches in (0, 1, 0):
        resumed.consume(searches)
        resumed = Budget(path, "epoch")
    assert (resumed.requests, resumed.searches) == (0, 0)
    with pytest.raises(ProviderFailure):
        resumed.consume(0)
    with pytest.raises(ValueError):
        resumed.grant_two_posts("another-grant")


def test_missing_or_invalid_ledger_never_resets(tmp_path):
    path = tmp_path / "missing.json"
    with pytest.raises(FileNotFoundError):
        Budget(path, "epoch")
    assert not path.exists()
    path.write_text('{}')
    with pytest.raises(ValueError):
        Budget(path, "epoch")
    assert path.read_text() == '{}'


def test_second_one_post_grant_preserves_history_and_is_idempotent(tmp_path):
    path = tmp_path / "budget.json"
    historical = {
        "sha": "epoch", "initial_posts": 4, "initial_searches": 1,
        "reservations": [{"at": str(i), "searches": 0} for i in range(4)],
        "grants": [{"id": "original-plus2", "at": "original-time", "posts": 2, "searches": 0}],
    }
    path.write_text(json.dumps(historical))
    budget = Budget(path, "epoch")
    assert (budget.requests, budget.searches) == (2, 1)
    with pytest.raises(ValueError):
        budget.grant_one_post("original-plus2")
    budget.grant_one_post("approved-retry-plus1")
    granted = path.read_bytes()
    budget.grant_one_post("approved-retry-plus1")
    assert path.read_bytes() == granted
    data = json.loads(granted)
    assert data["reservations"] == historical["reservations"]
    assert data["grants"][0] == historical["grants"][0]
    assert data["grants"][1]["posts"] == 1 and data["initial_posts"] == 4
    resumed = Budget(path, "epoch")
    assert (resumed.requests, resumed.searches) == (3, 1)
    for searches in (0, 1, 0):
        resumed.consume(searches)
        resumed = Budget(path, "epoch")
    assert (resumed.requests, resumed.searches) == (0, 0)
    with pytest.raises(ProviderFailure):
        resumed.consume(0)
    with pytest.raises(ValueError):
        resumed.grant_one_post("unapproved-third-grant")
