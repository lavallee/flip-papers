"""Opt in with FLIP_TEST_COMMAND to exercise real Flip using a synthetic transport."""
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


@unittest.skipUnless(os.environ.get("FLIP_TEST_COMMAND"), "set FLIP_TEST_COMMAND for Flip integration")
class FlipIntegration(unittest.TestCase):
    def test_metadata_custody_and_unchanged_changed_rechecks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            home.mkdir()
            fixture = root / "provider.json"
            original = {"DOI": "10.1234/example", "title": ["Synthetic paper"]}
            fixture.write_text(json.dumps(original))
            helper = Path(__file__).parent / "fixture_capture.py"
            lane = shlex.join([sys.executable, str(helper)]) + " {url} {dest} " + shlex.quote(str(fixture))
            (home / "config.toml").write_text("[fetchers.web]\npapers = " + json.dumps(lane) + "\n")
            env = dict(os.environ, FLIP_HOME=str(home), FLIP_ACTOR="agent:papers-test")
            env.pop("FLIP_NOTEBOOK", None)
            env["PYTHONPATH"] = os.pathsep.join(str(Path(p).resolve()) for p in env.get("PYTHONPATH", "").split(os.pathsep) if p)
            command = shlex.split(env["FLIP_TEST_COMMAND"])
            def run(*args):
                return subprocess.run(command + list(args), cwd=root, env=env, text=True,
                                      capture_output=True, check=True).stdout
            run("new", "test", "--dest", str(root / "notebook"), "--kind", "ledger")
            env["FLIP_NOTEBOOK"] = str(root / "notebook")
            output = run("add-source", "https://doi.org/10.1234/example", "--via", "papers")
            self.assertIn("sources/raw/A1/record.json", output)
            raw = root / "notebook/sources/raw/A1/record.json"
            saved = raw.read_bytes()
            self.assertEqual(json.loads(saved)["record"]["status"], "metadata-only")
            self.assertIn("unchanged", run("source", "recheck", "A1", "--via", "papers"))
            fixture.write_text(json.dumps(dict(original, title=["Corrected synthetic title"])))
            self.assertIn("changed", run("source", "recheck", "A1", "--via", "papers"))
            self.assertEqual(raw.read_bytes(), saved)
            self.assertNotIn("ERROR", run("doctor"))
            # The same real Flip pipeline also preserves full-text bytes and uses
            # the PDF as its sole primary, excluding changing capture receipts.
            fixture.write_text(json.dumps(dict(original, _pdf="%PDF-1.7\nsynthetic fixture\n%%EOF\n")))
            output = run("add-source", "https://doi.org/10.1234/example", "--via", "papers")
            self.assertIn("sources/raw/A2/paper.pdf", output)
            pdf = root / "notebook/sources/raw/A2/paper.pdf"
            pdf_saved = pdf.read_bytes()
            self.assertIn("unchanged", run("source", "recheck", "A2", "--via", "papers"))
            fixture.write_text(json.dumps(dict(original, _pdf="%PDF-1.7\nchanged fixture\n%%EOF\n")))
            self.assertIn("changed", run("source", "recheck", "A2", "--via", "papers"))
            self.assertEqual(pdf.read_bytes(), pdf_saved)
