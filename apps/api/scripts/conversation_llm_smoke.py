"""Explicit live, synthetic conversation smoke against an already configured API.

Not collected by pytest. Session token is supplied in the environment, never printed.
"""

import argparse
import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from uuid import UUID, uuid4


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-live", action="store_true")
    args = parser.parse_args()
    names = (
        "AFOS_SMOKE_API_BASE_URL",
        "AFOS_SMOKE_SESSION_TOKEN",
        "AFOS_SMOKE_ORGANIZATION_ID",
        "AFOS_SMOKE_WORKSPACE_ID",
    )
    missing = [name for name in names if not os.environ.get(name)]
    if missing:
        print("Missing configuration: " + ", ".join(missing))
        return 2
    if not args.confirm_live:
        print("Use --confirm-live to create synthetic records and make one paid provider request.")
        return 2
    base = os.environ[names[0]].rstrip("/")
    parsed = urlparse(base)
    if (
        parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or (
            parsed.scheme != "https"
            and not (parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"})
        )
    ):
        print("Invalid smoke API URL")
        return 2
    org, ws = (str(UUID(os.environ[name])) for name in names[2:])
    prefix = f"/v1/organizations/{org}/workspaces/{ws}"

    def request(path: str, payload: dict | None = None):
        request = Request(
            base + prefix + path,
            data=(json.dumps(payload).encode() if payload else None),
            headers={
                "Cookie": "afos_session=" + os.environ[names[1]],
                "Content-Type": "application/json",
            },
        )
        with urlopen(request, timeout=70) as response:
            return json.load(response)

    try:
        conversation = request("/conversations", {"idempotency_key": str(uuid4())})
        path = "/conversations/" + conversation["conversation_id"]
        if not request(path + "/turns")["generation_available"]:
            print(
                "Generation unavailable: configure AFOS_LLM_PROVIDER, AFOS_LLM_MODEL, "
                "OPENAI_API_KEY on the API server."
            )
            return 2
        turn = request(
            path + "/turns",
            {
                "idempotency_key": str(uuid4()),
                "content": "Test sintetico AFOS. Rispondi con un breve saluto in italiano.",
            },
        )
        result = request(
            path + "/turns/" + turn["turn_id"] + "/attempts", {"idempotency_key": str(uuid4())}
        )
        messages = request(path + "/messages")["items"]
        passed = result["status"] == "SUCCEEDED" and [m["role"] for m in messages] == [
            "user",
            "assistant",
        ]
        print(
            json.dumps(
                {
                    "passed": passed,
                    "conversation_id": conversation["conversation_id"],
                    "project_id": conversation["project_id"],
                    "turn_id": turn["turn_id"],
                    "status": result["status"],
                }
            )
        )
        return 0 if passed else 1
    except (HTTPError, URLError, ValueError, KeyError):
        print("Smoke failed; inspect sanitized server turn/attempt metadata.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
