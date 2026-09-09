"""Offline tests for the BFF process environment; never starts a service."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from smoke_b_web import main, web_environment


class SmokeBWebTests(unittest.TestCase):
    def test_explicit_timeouts_and_no_inherited_provider_credentials(self):
        env = web_environment({}, {"PATH": "synthetic-path", "EXA_API_KEY": "secret",
            "OPENROUTER_API_KEY": "secret", "AFOS_BFF_RESEARCH_ATTEMPT_TIMEOUT_SECONDS": "65"})
        self.assertEqual(env["AFOS_BFF_RESEARCH_ATTEMPT_TIMEOUT_SECONDS"], "370")
        self.assertEqual(env["AFOS_BFF_ATTEMPT_TIMEOUT_SECONDS"], "140")
        self.assertNotIn("EXA_API_KEY", env)
        self.assertNotIn("OPENROUTER_API_KEY", env)

    def test_incompatible_explicit_configuration_is_rejected(self):
        for value in ("65", "380", "invalid", 370, None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                web_environment({"AFOS_BFF_RESEARCH_ATTEMPT_TIMEOUT_SECONDS": value}, {})

    def test_preflight_and_launcher_use_same_environment(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(json.dumps({"AFOS_BFF_RESEARCH_ATTEMPT_TIMEOUT_SECONDS": "370"}))
            args = ["smoke_b_web", "--config", str(path)]
            with patch("sys.argv", args), patch("subprocess.run") as run:
                main()
                run.assert_not_called()
            with patch("sys.argv", args + ["--start-web"]), patch("subprocess.run") as run:
                main()
                self.assertEqual(run.call_args.kwargs["env"][
                    "AFOS_BFF_RESEARCH_ATTEMPT_TIMEOUT_SECONDS"], "370")
