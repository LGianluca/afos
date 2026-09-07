"""Local preparation cannot forward a key or silently restart the one live smoke."""
import json
import tempfile
import unittest
from pathlib import Path

from openrouter_local_api import DATABASE, MODEL, claim_smoke, configuration


class LocalSmokeTests(unittest.TestCase):
    def test_key_is_only_forwarded_by_explicit_live_start(self):
        data = {
            "AFOS_DATABASE_URL": DATABASE, "AFOS_LLM_MODEL": MODEL,
            "AFOS_RESEARCH_MODEL": MODEL, "AFOS_ENV": "local",
            "AFOS_RUNTIME_PROFILE": "research", "AFOS_LLM_PROVIDER": "openrouter",
            "AFOS_RESEARCH_PROVIDER": "openrouter", "AFOS_RESEARCH_TOOL_CALLS": "1",
            "AFOS_RESEARCH_RESULTS": "3", "AFOS_RESEARCH_SOURCES": "3",
            "AFOS_OPENROUTER_SMOKE_BUDGET": "5-posts-1-search",
            "OPENROUTER_API_KEY": "synthetic-key",
        }
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.json"
            path.write_text(json.dumps(data))
            self.assertNotIn("OPENROUTER_API_KEY", configuration(path))
            self.assertEqual(configuration(path)["AFOS_OPENROUTER_WEB_SEARCH"], "disabled")
            self.assertEqual(configuration(path, True)["AFOS_OPENROUTER_WEB_SEARCH"], "exa")
            self.assertEqual(configuration(path, True)["OPENROUTER_API_KEY"], "synthetic-key")
            for field, value in [
                ("AFOS_DATABASE_URL", "postgresql://vps.example.invalid"),
                ("AFOS_LLM_MODEL", "deepseek/deepseek-v4-flash-0731"),
                ("AFOS_OPENROUTER_SMOKE_BUDGET", ""),
                ("OPENROUTER_API_KEY", ""),
            ]:
                path.write_text(json.dumps(data | {field: value}))
                with self.assertRaises(ValueError):
                    configuration(path, True)

    def test_live_restart_does_not_reset_budget(self):
        with tempfile.TemporaryDirectory() as folder:
            marker = Path(folder) / "live-started"
            claim_smoke(marker)
            with self.assertRaises(FileExistsError):
                claim_smoke(marker)


if __name__ == "__main__":
    unittest.main()
