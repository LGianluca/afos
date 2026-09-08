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


def test_discovery_grant_preserves_spent_search_and_survives_resume(tmp_path):
    path = tmp_path / "budget.json"
    historical = {
        "sha": "epoch", "initial_posts": 4, "initial_searches": 1,
        "reservations": [{"at": str(i), "searches": int(i == 5)} for i in range(6)],
        "grants": [
            {"id": "plus2", "at": "first", "posts": 2, "searches": 0},
            {"id": "plus1", "at": "second", "posts": 1, "searches": 0},
        ],
    }
    path.write_text(json.dumps(historical))
    budget = Budget(path, "epoch")
    assert (budget.requests, budget.searches) == (1, 0)
    with pytest.raises(ValueError):
        budget.grant_discovery_retry("plus1")
    budget.grant_discovery_retry("discovery-plus2-plus1")
    granted = path.read_bytes()
    data = json.loads(granted)
    assert data["reservations"] == historical["reservations"]
    assert data["grants"][:2] == historical["grants"]
    assert data["initial_posts"] == 4 and data["initial_searches"] == 1
    resumed = Budget(path, "epoch")
    assert (resumed.requests, resumed.searches) == (3, 1)
    for action, grant_id in [
        (resumed.grant_two_posts, "plus2"), (resumed.grant_one_post, "plus1"),
        (resumed.grant_discovery_retry, "discovery-plus2-plus1"),
    ]:
        action(grant_id)
        assert path.read_bytes() == granted
    with pytest.raises(ValueError):
        resumed.grant_discovery_retry("unapproved-fourth")
    with pytest.raises(ProviderFailure):
        resumed.consume(2)
    assert path.read_bytes() == granted
    for searches in (0, 1, 0):
        resumed.consume(searches)
        resumed = Budget(path, "epoch")
    assert (resumed.requests, resumed.searches) == (0, 0)
    exhausted = path.read_bytes()
    resumed.grant_discovery_retry("discovery-plus2-plus1")
    with pytest.raises(ProviderFailure):
        resumed.consume(0)
    assert path.read_bytes() == exhausted


def test_discovery_grant_rejects_missing_predecessors(tmp_path):
    path = tmp_path / "budget.json"
    path.write_text(json.dumps({"sha": "epoch", "initial_posts": 4,
                               "initial_searches": 1, "reservations": []}))
    budget = Budget(path, "epoch")
    original = path.read_bytes()
    with pytest.raises(ValueError):
        budget.grant_discovery_retry("premature")
    assert path.read_bytes() == original
