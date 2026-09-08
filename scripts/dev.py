"""Small, explicit development commands. No dependency discovery or implicit fetch."""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "apps/api"
# Patterns are repository-relative to apps/api/tests; see docs/agent/development-harness.md.
DOMAINS: dict[str, tuple[str, ...]] = {
    "rules": ("test_rule_*.py",),
    "editorial": ("test_editorial_*.py",),
    "publication": ("test_approval*.py", "test_publication*.py", "test_release*.py"),
    "evaluation": ("test_runtime_evaluation*.py", "test_governed_evaluation*.py",
                   "test_pre_eligibility*.py", "test_case_intake*.py",
                   "test_registry_backed_pre_eligibility.py"),
    "piemonte": ("test_piemonte*.py",),
    "iperammortamento": ("test_iperammortamento*.py",),
    "identity": ("test_authentication*.py", "test_user_authentication*.py",
                 "test_tenancy*.py"),
    "conversations": ("test_conversation*.py", "test_openrouter_smoke_ledger.py",
                      "test_smoke_profile_contract.py"),
    "projects": ("test_project*.py",),
    "intake": ("test_intake*.py",),
    "runtime": ("test_app_factory.py", "test_database*.py", "test_deployment_config.py",
                "test_backend_container_stack.py", "test_health.py", "test_readiness.py",
                "test_registry_bootstrap.py", "test_bootstrap_rule_pack_registry_cli.py",
                "test_pr67*.py", "test_governed_v2_operational_smoke.py"),
    "boundaries": ("test_api_*.py", "test_versioned_api_boundary.py",
                   "test_persistence_boundary.py", "test_governance_golden_hashes.py",
                   "test_warning_preflight.py"),
}


def select_tests(domains: list[str], root: Path = ROOT) -> list[str]:
    if not domains:
        raise ValueError("Specify at least one domain")
    selected: set[str] = set()
    for domain in domains:
        if domain not in DOMAINS:
            raise ValueError(f"Unknown domain: {domain}")
        matches: set[str] = set()
        for pattern in DOMAINS[domain]:
            files = {p for p in (root / "apps/api/tests").glob(pattern) if p.is_file()}
            if not files:
                raise ValueError(f"Empty selection for {domain}: {pattern}")
            matches.update(p.relative_to(root / "apps/api").as_posix() for p in files)
        selected.update(matches)
    if not selected:
        raise ValueError("Empty test selection")
    return sorted(selected)


def run(commands: list[tuple[Path, list[str]]], dry_run: bool) -> int:
    for cwd, command in commands:
        display = subprocess.list2cmdline(command) if os.name == "nt" else shlex.join(command)
        print(f"[{cwd.relative_to(ROOT).as_posix()}] {display}", flush=True)
        if dry_run:
            continue
        executable = shutil.which(command[0])
        if executable is None:
            print(f"Executable unavailable: {command[0]}", file=sys.stderr)
            return 127
        try:
            result = subprocess.run([executable, *command[1:]], cwd=cwd, check=False)
        except OSError:
            print(f"Could not launch: {command[0]}", file=sys.stderr)
            return 126
        if result.returncode:
            return result.returncode if result.returncode > 0 else 128 - result.returncode
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("status", "test-domain", "test-full", "pr-ready"):
        command = sub.add_parser(name)
        command.add_argument("--dry-run", action="store_true")
        if name == "test-domain":
            command.add_argument("domains", nargs="+", help=", ".join(DOMAINS))
        if name == "pr-ready":
            command.add_argument("--scope", nargs="+", required=True,
                                 choices=("harness", "api", "web", "docs"))
    args = parser.parse_args(argv)
    commands: list[tuple[Path, list[str]]] = []
    if args.action == "status":
        commands = [(ROOT, ["git", *flags]) for flags in (
            ["branch", "--show-current"], ["rev-parse", "HEAD"],
            ["status", "--short"],
            ["for-each-ref", "--format=%(refname:short) %(objectname)",
             "refs/heads", "refs/remotes", "refs/tags"],
        )]
    elif args.action in ("test-domain", "test-full"):
        try:
            tests = select_tests(args.domains) if args.action == "test-domain" else ["tests"]
        except ValueError as error:
            parser.error(str(error))
        print("Selected test files (full suite: tests directory):\n" + "\n".join(tests))
        commands = [(API, [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *tests])]
    else:
        print("Gates: selected static checks only; API full suite + PostgreSQL, web "
              "typecheck/build/BFF/mutations required in PR CI. Human review required; "
              "merge/deploy require separate authorization.")
        commands.append((ROOT, ["git", "diff", "--check"]))
        commands.append((ROOT, ["git", "diff", "--cached", "--check"]))
        if "harness" in args.scope:
            commands.append((ROOT, [sys.executable, "-m", "ruff", "check", "--config",
                                    "apps/api/pyproject.toml", "scripts"]))
        if "api" in args.scope:
            commands.append((API, [sys.executable, "-m", "ruff", "check", "."]))
        if "web" in args.scope:
            commands.append((ROOT / "apps/web", ["npm", "run", "typecheck"]))
    return run(commands, args.dry_run)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130) from None
