"""Default is read-only preflight. --execute-once is a separately authorized paid action."""

import argparse
import asyncio
import json
import subprocess
import sys
from pathlib import Path

from openrouter_local_api import ledger_lock
from openrouter_smoke_ledger import PersistentSmokeBudget

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/api"))


def synthetic_profile():
    from hashlib import sha256

    from app.services.opportunity_research import Profile

    fixture = json.loads(
        (ROOT / "evaluation/opportunity-research/v0/synthetic-smoke-profile.json").read_text(
            encoding="utf-8"
        )
    )
    assert sha256(fixture["content"].encode()).hexdigest() == fixture["content_sha256"]
    facts = {
        "territory": "Torino, Piemonte, Italia",
        "activity": "Impresa manifatturiera ipotetica che produce componenti meccanici",
        "size": "piccola impresa, con 12 addetti",
        "investment": (
            "acquisto e implementazione di un sistema ERP "
            "e formazione del personale al suo utilizzo"
        ),
        "amount": "40.000 EUR",
        "timing": "gennaio 2027",
    }
    assert all(value in fixture["content"] for value in facts.values())
    return Profile(
        facts=[
            dict(
                field=field,
                value=value,
                quote=value,
                nature="USER_DECLARED",
                message_id=fixture["message_id"],
            )
            for field, value in facts.items()
        ]
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--epoch", required=True)
    parser.add_argument("--expected-head", required=True)
    parser.add_argument("--execute-once", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    if head != args.expected_head:
        raise SystemExit("Candidate SHA mismatch")
    config = json.loads(args.config.read_text(encoding="utf-8-sig"))
    if config.get("AFOS_RESEARCH_DISCOVERY_PROVIDER") != "exa":
        raise SystemExit("Direct Exa must be selected explicitly")
    from app.adapters.exa_discovery import ExaWebDiscovery
    from app.services.llm_provider import ProviderFailure
    from app.services.opportunity_research import ResearchLimits

    timeout = int(config.get("AFOS_RESEARCH_PROVIDER_TIMEOUT_SECONDS", "100"))
    if timeout != 100:
        raise SystemExit("Expected agreed discovery timeout")
    profile = synthetic_profile()
    with ledger_lock(args.ledger):
        budget = PersistentSmokeBudget(args.ledger, args.epoch)
        key = config.get("EXA_API_KEY", "").strip()
        print(
            json.dumps(
                dict(
                    head=head,
                    exa_key_present=bool(key),
                    openrouter_posts=budget.requests,
                    exa_posts=budget.exa_posts,
                    searches=budget.searches,
                    execute=args.execute_once,
                )
            ),
            flush=True,
        )
        if not args.execute_once:
            return
        if not key or budget.exa_posts < 1 or budget.searches < 1 or args.output is None:
            raise SystemExit("Key, explicit budget and new output path required; no POST sent")
        if subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip():
            raise SystemExit("Candidate must be clean")
        # Exclusive output marker blocks repeating this protocol even after failure.
        with args.output.open("x", encoding="utf-8") as output:
            output.write('{"status":"started"}\n')
            output.flush()
            try:
                hits, audit = asyncio.run(
                    ExaWebDiscovery(key, timeout, budget=budget).discover(
                        profile, ResearchLimits(tool_calls=1, results=3, sources=3)
                    )
                )
                result = dict(status="completed", hit_count=len(hits), audit=audit)
            except ProviderFailure as error:
                result = dict(status="failed", code=error.code, audit=error.audit)
            # No URL, profile, source content or key in the local diagnostic artifact.
            output.write(json.dumps(result) + "\n")
            print(json.dumps(result))


if __name__ == "__main__":
    main()
