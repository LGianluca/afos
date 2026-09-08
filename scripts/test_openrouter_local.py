"""Local preparation cannot forward a key or silently restart the one live smoke."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from openrouter_local_api import DATABASE, MODEL, claim_smoke, configuration


class LocalSmokeTests(unittest.TestCase):
    def test_probe_preflight_is_read_only_and_zero_budget_blocks_execution(self):
        from exa_discovery_probe import main

        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            config, ledger = directory / "config.json", directory / "budget.json"
            config.write_text(json.dumps({"AFOS_RESEARCH_DISCOVERY_PROVIDER": "exa",
                                          "EXA_API_KEY": "synthetic-secret"}))
            ledger.write_text(json.dumps({"sha": "epoch", "initial_posts": 4,
                "initial_searches": 1,
                "reservations": [{"at": str(i), "searches": int(i == 0)} for i in range(4)]}))
            (directory / "owner.lock").write_bytes(b"0")
            original = ledger.read_bytes()
            args = ["probe", "--config", str(config), "--ledger", str(ledger),
                    "--epoch", "epoch", "--expected-head", "candidate"]
            captured = io.StringIO()
            with (
                patch("sys.argv", args),
                patch("subprocess.check_output", return_value="candidate"),
                redirect_stdout(captured),
            ):
                main()
            self.assertNotIn("synthetic-secret", captured.getvalue())
            self.assertEqual(ledger.read_bytes(), original)
            output = directory / "result.jsonl"
            with patch("sys.argv", args + ["--execute-once", "--output", str(output)]), \
                    patch("subprocess.check_output", return_value="candidate"), \
                    redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
                main()
            self.assertFalse(output.exists())
            self.assertEqual(ledger.read_bytes(), original)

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

    def test_exa_credentials_are_separate_and_never_forwarded_in_default_mode(self):
        data = {
            "AFOS_DATABASE_URL": DATABASE, "AFOS_LLM_MODEL": MODEL,
            "AFOS_RESEARCH_MODEL": MODEL, "AFOS_ENV": "local",
            "AFOS_RUNTIME_PROFILE": "research", "AFOS_LLM_PROVIDER": "openrouter",
            "AFOS_RESEARCH_PROVIDER": "openrouter", "AFOS_RESEARCH_TOOL_CALLS": "1",
            "AFOS_RESEARCH_RESULTS": "3", "AFOS_RESEARCH_SOURCES": "3",
            "AFOS_OPENROUTER_SMOKE_BUDGET": "5-posts-1-search",
            "OPENROUTER_API_KEY": "synthetic-or", "EXA_API_KEY": "synthetic-exa",
            "AFOS_RESEARCH_DISCOVERY_PROVIDER": "exa",
        }
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.json"
            path.write_text(json.dumps(data))
            self.assertNotIn("EXA_API_KEY", configuration(path))
            live = configuration(path, True)
            self.assertEqual(live["EXA_API_KEY"], "synthetic-exa")
            self.assertEqual(live["AFOS_OPENROUTER_WEB_SEARCH"], "disabled")
            path.write_text(json.dumps(data | {"EXA_API_KEY": ""}))
            with self.assertRaises(ValueError):
                configuration(path, True)


if __name__ == "__main__":
    unittest.main()
