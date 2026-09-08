"""Smoke B web preflight/launcher: explicit timeouts, no provider credentials or grants."""
import argparse
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def web_environment(config: dict, inherited: dict) -> dict[str, str]:
    required = {
        "AFOS_API_BASE_URL": "http://127.0.0.1:8000",
        "AFOS_BFF_ATTEMPT_TIMEOUT_SECONDS": "140",
        "AFOS_BFF_RESEARCH_ATTEMPT_TIMEOUT_SECONDS": "370",
    }
    for key, value in required.items():
        if key in config and config[key] != value:
            raise ValueError(f"Incompatible smoke B setting: {key}")
    # BFF values must reach the WEB process, not just the API's config mapping.
    allowed = {"PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP",
               "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME"}
    return {k: v for k, v in inherited.items() if k.upper() in allowed} | required


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--start-web", action="store_true")
    args = parser.parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8-sig"))
        if not isinstance(config, dict):
            raise ValueError("Invalid smoke B configuration")
        environment = web_environment(config, dict(os.environ))
    except (OSError, ValueError):
        raise SystemExit("Smoke B configuration invalid or timeouts incompatible") from None
    print(json.dumps({"bff_research_timeout_seconds": 370, "bff_chat_timeout_seconds": 140,
                      "mode": "start-web" if args.start_web else "preflight"}))
    if args.start_web:
        subprocess.run(["npm.cmd" if os.name == "nt" else "npm", "start"],
                       cwd=ROOT / "apps/web", env=environment, check=True)


if __name__ == "__main__":
    main()
