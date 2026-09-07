"""Resume an existing smoke ledger. Caller must hold the lifetime process file lock.

No constructor creates a ledger or resets reservations. Grants are explicit,
idempotent operational actions, never part of API startup.
"""
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock


class PersistentSmokeBudget:
    def __init__(self, path: Path, epoch_sha: str):
        self.path, self.epoch_sha = path, epoch_sha
        self._lock = Lock()
        self._read()

    def _read(self):
        data = json.loads(self.path.read_text(encoding="utf-8"))
        required = {"sha", "initial_posts", "initial_searches", "reservations"}
        if set(data) not in (required, required | {"grants"}):
            raise ValueError("invalid ledger")
        if (data["sha"] != self.epoch_sha
            or type(data["initial_posts"]) is not int
            or type(data["initial_searches"]) is not int
            or (data["initial_posts"], data["initial_searches"]) != (4, 1)):
            raise ValueError("invalid ledger epoch")
        grants = data.get("grants", [])
        if not isinstance(grants, list) or len(grants) > 1:
            raise ValueError("invalid grants")
        for grant in grants:
            if (set(grant) != {"id", "at", "posts", "searches"}
                or not isinstance(grant["id"], str) or not 1 <= len(grant["id"]) <= 100
                or not isinstance(grant["at"], str)
                or type(grant["posts"]) is not int or grant["posts"] != 2
                or type(grant["searches"]) is not int or grant["searches"] != 0):
                raise ValueError("invalid grant")
        events = data["reservations"]
        if not isinstance(events, list) or len(events) > 6:
            raise ValueError("invalid reservations")
        for event in events:
            if (set(event) != {"searches", "at"} or type(event["searches"]) is not int
                or not 0 <= event["searches"] <= 1 or not isinstance(event["at"], str)):
                raise ValueError("invalid reservation")
        self.requests = 4 + sum(g["posts"] for g in grants) - len(events)
        self.searches = 1 - sum(e["searches"] for e in events)
        if self.requests < 0 or self.searches < 0:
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
            data["grants"] = [{"id": grant_id, "at": datetime.now(UTC).isoformat(),
                               "posts": 2, "searches": 0}]
            self._write(data)

    def consume(self, searches: int):
        from app.services.llm_provider import ProviderFailure

        with self._lock:
            data = self._read()
            if (type(searches) is not int or searches < 0
                or self.requests < 1 or searches > self.searches):
                raise ProviderFailure("unavailable")
            data["reservations"].append({"at": datetime.now(UTC).isoformat(), "searches": searches})
            self._write(data)
