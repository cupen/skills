import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "skills/test-all/scripts/testall.py"


class Probe(unittest.TestCase):
    def test_specs_only_override_and_nested_repo_boundaries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "code"
            specs = root / "reference"
            specs.mkdir()
            (specs / "external.md").touch()
            (specs / ".env").write_text("PRIVATE=secret")
            for rel in ("nested/.git", "linked", "docs/specs"):
                (repo / rel).mkdir(parents=True)
            (repo / "linked/.git").write_text("gitdir: elsewhere")
            (repo / "docs/specs/local.md").touch()
            for name in ("linked", "nested"):
                (repo / name / "package.json").touch()

            def probe(*args):
                return subprocess.run([sys.executable, "-B", SCRIPT, "probe", "--dir", repo, *args],
                                      text=True, capture_output=True, env={**os.environ, "PATH": ""})

            local = probe()
            self.assertEqual(local.returncode, 0, local.stderr)
            self.assertIn("local.md", local.stdout)
            self.assertNotIn("package.json", local.stdout)
            external = probe("--specs", specs)
            self.assertEqual(external.returncode, 0, external.stderr)
            self.assertIn("external.md", external.stdout)
            self.assertNotIn("local.md", external.stdout)
            self.assertNotIn("PRIVATE", external.stdout)
            self.assertEqual(probe("--specs", root / "missing").returncode, 2)
