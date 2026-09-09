import importlib.util
import json
from pathlib import Path

import pytest

from app.services.llm_provider import ProviderFailure

spec = importlib.util.spec_from_file_location(
    "smoke_ledger",
    Path(__file__).parents[3] / "scripts/openrouter_smoke_ledger.py",
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
Budget = module.PersistentSmokeBudget


def test_explicit_grant_preserves_history_resume_and_exhaustion(tmp_path):
    path = tmp_path / "budget.json"
    historical = [{"at": str(i), "searches": 0} for i in range(3)]
    path.write_text(
        json.dumps(
            {"sha": "epoch", "initial_posts": 4, "initial_searches": 1, "reservations": historical}
        )
    )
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
    path.write_text("{}")
    with pytest.raises(ValueError):
        Budget(path, "epoch")
    assert path.read_text() == "{}"


def test_availability_reads_current_ledger_without_reserving(tmp_path):
    path, _ = exhausted_ledger(tmp_path)
    budget = Budget(path, "epoch")
    assert budget.blocked("conversation") and budget.blocked("opportunity_research")
    # Another authorized operator object updates only the synthetic test ledger.
    operator = Budget(path, "epoch")
    operator.grant_services("synthetic-ready", openrouter_posts=1, exa_posts=0, searches=0)
    snapshot = path.read_bytes()
    assert not budget.blocked("conversation") and budget.blocked("opportunity_research")
    assert path.read_bytes() == snapshot


def test_second_one_post_grant_preserves_history_and_is_idempotent(tmp_path):
    path = tmp_path / "budget.json"
    historical = {
        "sha": "epoch",
        "initial_posts": 4,
        "initial_searches": 1,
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
        "sha": "epoch",
        "initial_posts": 4,
        "initial_searches": 1,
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
        (resumed.grant_two_posts, "plus2"),
        (resumed.grant_one_post, "plus1"),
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
    path.write_text(
        json.dumps({"sha": "epoch", "initial_posts": 4, "initial_searches": 1, "reservations": []})
    )
    budget = Budget(path, "epoch")
    original = path.read_bytes()
    with pytest.raises(ValueError):
        budget.grant_discovery_retry("premature")
    assert path.read_bytes() == original


def exhausted_ledger(tmp_path):
    path = tmp_path / "budget.json"
    data = {
        "sha": "epoch",
        "initial_posts": 4,
        "initial_searches": 1,
        "reservations": [{"at": str(i), "searches": int(i in (5, 7, 8))} for i in range(9)],
        "grants": [
            {"id": identifier, "at": "historical", "posts": posts, "searches": searches}
            for identifier, posts, searches in [
                ("first", 2, 0),
                ("second", 1, 0),
                ("third", 2, 1),
                ("isolated-discovery-20260908-plus1-search", 0, 1),
            ]
        ],
    }
    path.write_text(json.dumps(data))
    return path, data


def test_multi_service_history_zero_budget_and_restart(tmp_path):
    path, historical = exhausted_ledger(tmp_path)
    before = path.read_bytes()
    budget = Budget(path, "epoch")
    assert (budget.requests, budget.exa_posts, budget.searches) == (0, 0, 0)
    for reserve in (lambda: budget.consume(0), budget.reserve_exa):
        with pytest.raises(ProviderFailure):
            reserve()
    assert path.read_bytes() == before
    # Synthetic authorization only, never touches the real smoke ledger.
    budget.grant_services("fixture", openrouter_posts=2, exa_posts=1, searches=1)
    granted = path.read_bytes()
    budget.grant_services("fixture", openrouter_posts=2, exa_posts=1, searches=1)
    assert path.read_bytes() == granted
    with pytest.raises(ValueError):
        budget.grant_services("fixture", openrouter_posts=3, exa_posts=1, searches=1)
    a, b, c = budget.consume(0), budget.reserve_exa(), budget.consume(0)
    budget.observe(
        b,
        {
            "http_status": 200,
            "http_requests": 1,
            "remote_search_attested": True,
            "search_requests": 1,
            "estimated_cost_usd": "0.007",
            "request_id": "secret",
            "content": "private",
        },
    )
    budget.observe(a, {"http_status": 429, "http_requests": 1})
    resumed = Budget(path, "epoch")
    assert (resumed.requests, resumed.exa_posts, resumed.searches) == (0, 0, 0)
    data = json.loads(path.read_text())
    assert all(data[k] == v for k, v in historical.items())
    assert [r["service"] for r in data["services"]["reservations"]] == [
        "openrouter",
        "exa",
        "openrouter",
    ]
    assert c not in {r["reservation_id"] for r in data["services"]["observations"]}
    observed = data["services"]["observations"][0]["audit"]
    assert observed["cost_usd"] is None and observed["estimated_cost_usd"] == "0.007"
    assert "secret" not in json.dumps(data) and "private" not in json.dumps(data)


def test_reservation_survives_crash_without_claiming_remote_consumption(tmp_path):
    path, _ = exhausted_ledger(tmp_path)
    budget = Budget(path, "epoch")
    budget.grant_services("fixture", openrouter_posts=0, exa_posts=1, searches=1)
    budget.reserve_exa()
    assert Budget(path, "epoch").exa_posts == 0
    assert json.loads(path.read_text())["services"]["observations"] == []
    with pytest.raises(ProviderFailure):
        Budget(path, "epoch").reserve_exa()
