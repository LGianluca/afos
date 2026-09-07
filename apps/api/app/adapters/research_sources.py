"""Acquisition subprocess: no application credentials, bounded lifetime and output."""

import asyncio
import json
import os
import sys
from datetime import UTC, datetime

from app.services.opportunity_research import ResearchLimits, SearchHit, Source


class IsolatedSourceReader:
    def __init__(self, official_domains: dict[str, str] | None = None):
        self.official_domains = official_domains or {}
        self._slots = asyncio.Semaphore(2)

    async def read(self, hit: SearchHit, source_id: str, limits: ResearchLimits) -> Source:
        base = dict(
            source_id=source_id,
            requested_url=hit.url,
            final_url=hit.url,
            title=hit.title,
            acquired_at=datetime.now(UTC),
        )
        process = None
        try:
            async with asyncio.timeout(limits.source_seconds):
                async with self._slots:
                    # An allowlist avoids passing API keys, database URLs or proxy settings.
                    env = {
                        k: os.environ[k]
                        for k in ("SYSTEMROOT", "WINDIR", "PATH")
                        if k in os.environ
                    }
                    process = await asyncio.create_subprocess_exec(
                        sys.executable,
                        "-m",
                        "app.adapters.research_source_worker",
                        stdin=asyncio.subprocess.PIPE,
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.DEVNULL,
                        env=env,
                    )
                    payload = json.dumps(
                        {
                            "url": hit.url,
                            "limits": limits.__dict__,
                            "official_domains": self.official_domains,
                        }
                    ).encode()
                    output, _ = await process.communicate(payload)
                    if process.returncode or len(output) > 400000:
                        raise ValueError("source worker failed")
                    return Source(**(base | json.loads(output)))
        except asyncio.CancelledError:
            raise
        except TimeoutError:
            return Source(
                **base, status="ERROR", limitation="Tempo di acquisizione/parsing esaurito."
            )
        except Exception:
            return Source(**base, status="ERROR", limitation="Acquisizione non completata.")
        finally:
            if process is not None and process.returncode is None:
                process.kill()
                await process.wait()
