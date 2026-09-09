"""Resume an existing smoke ledger. Caller must hold the lifetime process file lock.

No constructor creates a ledger or resets reservations. Grants are explicit,
idempotent operational actions, never part of API startup.
"""

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from uuid import uuid4


class PersistentSmokeBudget:
    def __init__(self, path: Path, epoch_sha: str):
        self.path, self.epoch_sha = path, epoch_sha
        self._lock = Lock()
        self._read()

    def _read(self):
        data = json.loads(self.path.read_text(encoding="utf-8"))
        required = {"sha", "initial_posts", "initial_searches", "reservations"}
        if not required <= set(data) or set(data) - required - {"grants", "services"}:
            raise ValueError("invalid ledger")
        if (
            data["sha"] != self.epoch_sha
            or type(data["initial_posts"]) is not int
            or type(data["initial_searches"]) is not int
            or (data["initial_posts"], data["initial_searches"]) != (4, 1)
        ):
            raise ValueError("invalid ledger epoch")
        grants = data.get("grants", [])
        if not isinstance(grants, list) or len(grants) > 4:
            raise ValueError("invalid grants")
        for index, grant in enumerate(grants):
            if (
                set(grant) != {"id", "at", "posts", "searches"}
                or not isinstance(grant["id"], str)
                or not 1 <= len(grant["id"]) <= 100
                or not isinstance(grant["at"], str)
                or type(grant["posts"]) is not int
                or grant["posts"] != (2, 1, 2, 0)[index]
                or type(grant["searches"]) is not int
                or grant["searches"] != (0, 0, 1, 1)[index]
            ):
                raise ValueError("invalid grant")
            if index == 3 and grant["id"] != "isolated-discovery-20260908-plus1-search":
                raise ValueError("unknown historical grant")
        if len({grant["id"] for grant in grants}) != len(grants):
            raise ValueError("duplicate grant")
        events = data["reservations"]
        if not isinstance(events, list) or len(events) > 9:
            raise ValueError("invalid reservations")
        for event in events:
            if (
                set(event) != {"searches", "at"}
                or type(event["searches"]) is not int
                or not 0 <= event["searches"] <= 1
                or not isinstance(event["at"], str)
            ):
                raise ValueError("invalid reservation")
        self.requests = 4 + sum(g["posts"] for g in grants) - len(events)
        self.searches = 1 + sum(g["searches"] for g in grants) - sum(e["searches"] for e in events)
        self.exa_posts = 0
        services = data.get("services", {"grants": [], "reservations": [], "observations": []})
        if not isinstance(services, dict) or set(services) != {
            "grants",
            "reservations",
            "observations",
        }:
            raise ValueError("invalid service ledger")
        for records in services.values():
            if not isinstance(records, list) or len(records) > 1000:
                raise ValueError("invalid service records")
        ids = set()
        for grant in services["grants"]:
            if (
                not isinstance(grant, dict)
                or set(grant) != {"id", "at", "openrouter_posts", "exa_posts", "searches"}
                or not isinstance(grant["id"], str)
                or not 1 <= len(grant["id"]) <= 100
                or grant["id"] in ids
                or not isinstance(grant["at"], str)
                or any(
                    type(grant[k]) is not int or not 0 <= grant[k] <= 100
                    for k in ("openrouter_posts", "exa_posts", "searches")
                )
            ):
                raise ValueError("invalid service grant")
            ids.add(grant["id"])
            self.requests += grant["openrouter_posts"]
            self.exa_posts += grant["exa_posts"]
            self.searches += grant["searches"]
        ids = set()
        for event in services["reservations"]:
            if (
                not isinstance(event, dict)
                or set(event) != {"id", "at", "service", "searches"}
                or not isinstance(event["id"], str)
                or not 1 <= len(event["id"]) <= 100
                or event["id"] in ids
                or not isinstance(event["at"], str)
                or event["service"] not in {"openrouter", "exa"}
                or type(event["searches"]) is not int
                or not 0 <= event["searches"] <= 1
                or (event["service"] == "exa" and event["searches"] != 1)
            ):
                raise ValueError("invalid service reservation")
            ids.add(event["id"])
            self.requests -= int(event["service"] == "openrouter")
            self.exa_posts -= int(event["service"] == "exa")
            self.searches -= event["searches"]
        observed = set()
        for event in services["observations"]:
            if (
                not isinstance(event, dict)
                or set(event) != {"reservation_id", "at", "audit"}
                or event["reservation_id"] not in ids
                or event["reservation_id"] in observed
                or not isinstance(event["at"], str)
                or self._observation(event["audit"]) != event["audit"]
            ):
                raise ValueError("invalid service observation")
            observed.add(event["reservation_id"])
        if self.requests < 0 or self.searches < 0 or self.exa_posts < 0:
            raise ValueError("overspent ledger")
        return data

    def _write(self, data):
        temporary = self.path.with_suffix(".tmp")
        with temporary.open("w", encoding="utf-8") as output:
            json.dump(data, output, sort_keys=True)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, self.path)
        self._read()

    def grant_two_posts(self, grant_id: str):
        if not isinstance(grant_id, str) or not 1 <= len(grant_id) <= 100:
            raise ValueError("invalid grant id")
        with self._lock:
            data = self._read()
            grants = data.get("grants", [])
            if grants:
                if grants[0]["id"] != grant_id:
                    raise ValueError("grant already recorded")
                return
            data["grants"] = [
                {"id": grant_id, "at": datetime.now(UTC).isoformat(), "posts": 2, "searches": 0}
            ]
            self._write(data)

    def grant_one_post(self, grant_id: str):
        """Record the separately authorized +1 after the original +2, never on startup."""
        if not isinstance(grant_id, str) or not 1 <= len(grant_id) <= 100:
            raise ValueError("invalid grant id")
        with self._lock:
            data = self._read()
            grants = data.get("grants", [])
            if len(grants) >= 2:
                if grants[1]["id"] != grant_id:
                    raise ValueError("grant already recorded")
                return
            if len(grants) != 1 or grants[0]["id"] == grant_id:
                raise ValueError("invalid grant sequence")
            grants.append(
                {"id": grant_id, "at": datetime.now(UTC).isoformat(), "posts": 1, "searches": 0}
            )
            self._write(data)

    def grant_discovery_retry(self, grant_id: str):
        """Record the authorized third grant (+2 POST/+1 search), never on startup."""
        if not isinstance(grant_id, str) or not 1 <= len(grant_id) <= 100:
            raise ValueError("invalid grant id")
        with self._lock:
            data = self._read()
            grants = data.get("grants", [])
            if len(grants) >= 3:
                if grants[2]["id"] != grant_id:
                    raise ValueError("grant already recorded")
                return
            if len(grants) != 2 or grant_id in {g["id"] for g in grants}:
                raise ValueError("invalid grant sequence")
            grants.append(
                {"id": grant_id, "at": datetime.now(UTC).isoformat(), "posts": 2, "searches": 1}
            )
            self._write(data)

    def consume(self, searches: int):
        return self._reserve("openrouter", searches)

    def blocked(self, intent: str) -> bool:
        """Read current balance without a reservation, grant or external request."""
        with self._lock:
            self._read()
            return self.requests < (2 if intent == "opportunity_research" else 1) or (
                intent == "opportunity_research" and (self.exa_posts < 1 or self.searches < 1)
            )

    def reserve_exa(self):
        return self._reserve("exa", 1)

    def grant_services(
        self, grant_id: str, *, openrouter_posts: int, exa_posts: int, searches: int
    ):
        """Explicit operator action only. Never called by startup or probe."""
        quantities = dict(openrouter_posts=openrouter_posts, exa_posts=exa_posts, searches=searches)
        if (
            not isinstance(grant_id, str)
            or not 1 <= len(grant_id) <= 100
            or any(type(v) is not int or not 0 <= v <= 100 for v in quantities.values())
            or not any(quantities.values())
        ):
            raise ValueError("invalid explicit grant")
        with self._lock:
            data = self._read()
            if grant_id in {g["id"] for g in data.get("grants", [])}:
                raise ValueError("historical grant id")
            services = data.setdefault(
                "services", {"grants": [], "reservations": [], "observations": []}
            )
            existing = [g for g in services["grants"] if g["id"] == grant_id]
            if existing:
                if any(existing[0][k] != v for k, v in quantities.items()):
                    raise ValueError("conflicting grant")
                return
            services["grants"].append(
                {"id": grant_id, "at": datetime.now(UTC).isoformat(), **quantities}
            )
            self._write(data)

    def _reserve(self, service: str, searches: int):
        from app.services.llm_provider import ProviderFailure

        with self._lock:
            data = self._read()
            if (
                type(searches) is not int
                or not 0 <= searches <= 1
                or (self.requests if service == "openrouter" else self.exa_posts) < 1
                or searches > self.searches
            ):
                raise ProviderFailure("budget_exhausted")
            services = data.setdefault(
                "services", {"grants": [], "reservations": [], "observations": []}
            )
            reservation = str(uuid4())
            services["reservations"].append(
                {
                    "id": reservation,
                    "at": datetime.now(UTC).isoformat(),
                    "service": service,
                    "searches": searches,
                }
            )
            self._write(data)
            return reservation

    @staticmethod
    def _observation(audit):
        from app.adapters.openrouter import cost

        if not isinstance(audit, dict):
            raise ValueError("invalid observation")
        result = {}
        for key in (
            "http_status",
            "http_requests",
            "duration_ms",
            "search_requests",
            "web_search_requests",
            "input_tokens",
            "output_tokens",
        ):
            value = audit.get(key)
            if value is None or type(value) is int and 0 <= value <= 2_147_483_647:
                result[key] = value
        for key in ("remote_search_attested", "response_complete"):
            result[key] = audit.get(key) if type(audit.get(key)) is bool else None
        for key in ("cost_usd", "estimated_cost_usd"):
            result[key] = cost(audit.get(key))
        return result

    def observe(self, reservation: str, audit: dict):
        """Append bounded remote evidence; reservations are never refunded or rewritten."""
        observation = self._observation(audit)
        with self._lock:
            data = self._read()
            services = data.get("services", {})
            if reservation not in {r["id"] for r in services.get("reservations", [])}:
                raise ValueError("unknown reservation")
            existing = [r for r in services["observations"] if r["reservation_id"] == reservation]
            if existing:
                if existing[0]["audit"] != observation:
                    raise ValueError("conflicting observation")
                return
            services["observations"].append(
                {
                    "reservation_id": reservation,
                    "at": datetime.now(UTC).isoformat(),
                    "audit": observation,
                }
            )
            self._write(data)
