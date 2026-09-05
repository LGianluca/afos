"""Harness checks only; no application imports, pytest collection or network."""

import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import dev


class HarnessTests(unittest.TestCase):
    def test_domains_cover_current_files_and_deduplicate(self) -> None:
        selected = dev.select_tests(list(dev.DOMAINS))
        actual = sorted(p.relative_to(dev.API).as_posix()
                        for p in (dev.API / "tests").glob("test_*.py"))
        self.assertEqual(selected, actual)
        self.assertEqual(dev.select_tests(["rules", "rules"]), dev.select_tests(["rules"]))
        for domain in dev.DOMAINS:
            self.assertTrue(dev.select_tests([domain]))

    def test_invalid_and_empty_selection(self) -> None:
        for domains in ([], ["unknown"], ["rules", "unknown"]):
            with self.assertRaises(ValueError):
                dev.select_tests(domains)
        with tempfile.TemporaryDirectory() as directory, self.assertRaises(ValueError):
            dev.select_tests(["rules"], Path(directory))
        for args in (["test-domain"], ["test-domain", "unknown"]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                dev.main(args)
            self.assertEqual(error.exception.code, 2)

    def test_dry_run_never_spawns(self) -> None:
        with patch.object(dev.subprocess, "run", side_effect=AssertionError("spawn")):
            for args in (["status"], ["test-domain", "rules"], ["test-full"],
                         ["pr-ready", "--scope", "harness", "api", "web"]):
                with contextlib.redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(dev.main([*args, "--dry-run"]), 0)
                self.assertTrue(output.getvalue())
                if args[0] == "test-domain":
                    self.assertIn("tests/test_rule_engine.py", output.getvalue())

    def test_failure_propagates_and_stops(self) -> None:
        commands = [(dev.ROOT, [sys.executable, "-c", "raise SystemExit(7)"]),
                    (dev.ROOT, ["must-not-run"])]
        self.assertEqual(dev.run(commands, False), 7)
        with patch.object(dev, "run", return_value=5):
            self.assertEqual(dev.main(["test-domain", "rules"]), 5)
        with patch.object(dev.subprocess, "run", return_value=subprocess.CompletedProcess([], -15)):
            self.assertEqual(dev.run(commands, False), 143)

    def test_launch_errors(self) -> None:
        commands = [(dev.ROOT, [sys.executable])]
        with patch.object(dev.shutil, "which", return_value=None):
            self.assertEqual(dev.run(commands, False), 127)
        with patch.object(dev.subprocess, "run", side_effect=OSError):
            self.assertEqual(dev.run(commands, False), 126)


if __name__ == "__main__":
    unittest.main()
