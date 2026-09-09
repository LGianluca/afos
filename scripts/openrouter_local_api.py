"""Explicit local launcher. Default startup never forwards an inference key."""

import argparse
import json
import os
import sys
from contextlib import contextmanager, nullcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATABASE = "postgresql+psycopg://afos_openrouter_dev@127.0.0.1:55439/afos_openrouter_dev"
MODEL = "deepseek/deepseek-v4-flash"


def configuration(path: Path, live: bool = False) -> dict[str, str]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or any(not isinstance(v, str) for v in data.values()):
        raise ValueError("Invalid local configuration")
    if data.get("AFOS_DATABASE_URL") != DATABASE:
        raise ValueError("Only the isolated smoke database is allowed")
    for key in ("AFOS_LLM_MODEL", "AFOS_RESEARCH_MODEL"):
        if data.get(key) != MODEL:
            raise ValueError("Only the approved DeepSeek 0423 model is allowed")
    required = {
        "AFOS_ENV": "local",
        "AFOS_RUNTIME_PROFILE": "research",
        "AFOS_LLM_PROVIDER": "openrouter",
        "AFOS_RESEARCH_PROVIDER": "openrouter",
        "AFOS_RESEARCH_TOOL_CALLS": "1",
        "AFOS_RESEARCH_RESULTS": "3",
        "AFOS_RESEARCH_SOURCES": "3",
        "AFOS_OPENROUTER_SMOKE_BUDGET": "5-posts-1-search",
    }
    if any(data.get(k) != v for k, v in required.items()):
        raise ValueError("Unexpected smoke configuration")
    key_present = bool(data.get("OPENROUTER_API_KEY", "").strip())
    if live and not key_present:
        raise ValueError("OpenRouter key absent")
    if not live:
        data.pop("OPENROUTER_API_KEY", None)
        data.pop("EXA_API_KEY", None)
    discovery = data.get("AFOS_RESEARCH_DISCOVERY_PROVIDER", "openrouter")
    if discovery not in {"openrouter", "exa"}:
        raise ValueError("Invalid discovery service")
    if live and discovery == "exa" and not data.get("EXA_API_KEY", "").strip():
        raise ValueError("Exa key absent")
    data["AFOS_OPENROUTER_WEB_SEARCH"] = "exa" if live and discovery == "openrouter" else "disabled"
    return data


@contextmanager
def ledger_lock(path: Path):
    """Hold the existing smoke owner lock for the whole process; never initialize state."""
    with path.with_name("owner.lock").open("r+b") as handle:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def claim_smoke(marker: Path) -> None:
    marker.parent.mkdir(parents=True, exist_ok=True)
    with marker.open("x", encoding="utf-8") as output:
        output.write("Live smoke claimed; do not reset without a new budget agreement.\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["api", "migrate", "bootstrap"])
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--enable-live", action="store_true")
    parser.add_argument("--ledger", type=Path)
    parser.add_argument("--epoch")
    parser.add_argument("--synthetic-research-capture", type=Path)
    args = parser.parse_args()
    if args.enable_live and args.action != "api":
        parser.error("--enable-live only applies to api")
    if args.synthetic_research_capture and (
        args.action != "api" or not args.enable_live or not args.ledger
    ):
        parser.error("Synthetic capture requires explicit live API and existing ledger")
    try:
        data = configuration(args.config, args.enable_live)
        if bool(args.ledger) != bool(args.epoch):
            raise ValueError("Ledger and epoch required together")
        if (
            args.enable_live
            and data.get("AFOS_RESEARCH_DISCOVERY_PROVIDER") == "exa"
            and not args.ledger
        ):
            raise ValueError("Direct Exa smoke requires persistent ledger")
        if args.enable_live and not args.ledger:
            claim_smoke(ROOT / "artifacts/openrouter-smoke/live-started")
    except (OSError, ValueError):
        raise SystemExit(
            "Local configuration invalid, key absent, or smoke already claimed"
        ) from None
    for name in list(os.environ):
        if name.startswith("AFOS_") or name in {
            "OPENAI_API_KEY",
            "OPENROUTER_API_KEY",
            "EXA_API_KEY",
        }:
            del os.environ[name]
    os.environ.update(data)
    sys.path.insert(0, str(ROOT / "apps/api"))
    os.chdir(ROOT / "apps/api")
    if args.action == "api":
        import uvicorn
        from app.main import create_configured_app

        def run(budget=None):
            capture = nullcontext()
            if args.synthetic_research_capture:
                from synthetic_research_capture import capture_synthetic_research

                capture = capture_synthetic_research(args.synthetic_research_capture, data)
            with capture:
                uvicorn.run(
                    create_configured_app(data, smoke_budget=budget),
                    host="127.0.0.1",
                    port=8000,
                    log_config=str(ROOT / "infra/config/openrouter-logging.json"),
                )

        if args.ledger:
            from openrouter_smoke_ledger import PersistentSmokeBudget

            with ledger_lock(args.ledger):
                run(PersistentSmokeBudget(args.ledger, args.epoch))
        else:
            run()
    elif args.action == "migrate":
        from app.cli.migrate import main as migrate

        raise SystemExit(migrate())
    else:
        from app.cli.bootstrap_tenant import main as bootstrap

        raise SystemExit(bootstrap())


if __name__ == "__main__":
    main()
