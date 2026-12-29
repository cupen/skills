import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SKILLS = Path(__file__).resolve().parents[1] / "skills"
sys.path.insert(0, str(SKILLS / "spec-go/scripts"))
import spec_go as sg  # noqa: E402

gf = sg.gf
PASS = "git status --porcelain"
FAIL = "git rev-parse --verify refs/heads/nonexistent"


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                         OPENSPEC_TELEMETRY="0", CI="true")
        env.start()
        self.addCleanup(env.stop)
        self.root = Path(tmp.name).resolve() / "code repo"
        self.root.mkdir()
        self.init(self.root)
        self.changes = self.root / "openspec/changes"
        self.change = self.changes / "demo"
        self.change.mkdir(parents=True)
        (self.change / "tasks.md").write_text("  - [ ] test\n```\n- [x] example\n```\n")
        self.base = self.commit(self.root)

    def init(self, path):
        gf.git(path, "init", "-b", "main")
        gf.git(path, "config", "user.name", "Local Test")
        gf.git(path, "config", "user.email", "test@example.invalid")

    def commit(self, path):
        gf.git(path, "add", ".")
        gf.git(path, "commit", "-m", "test")
        return gf.head(path)

    def project(self):
        return sg.Project(self.root, "main", self.changes,
                          "repo" if self.changes.is_relative_to(self.root) else "store")

    def cli(self, cwd, *args, error=False, script=gf.__file__):
        result = subprocess.run([sys.executable, "-B", script, *args], cwd=cwd,
                                text=True, capture_output=True, timeout=30)
        if error:
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def integrate(self, path, check=PASS, error=False):
        return self.cli(path, "integrate", "--expected", gf.head(path), "--check", check, error=error)

    def prepare(self, gui=False):
        info = self.project().prepare("demo", False)
        self.assertEqual(info["tasks"]["total"], 1)
        path = Path(info["worktree"])
        (path / "new file").write_text("implementation")
        (Path(info["folder"]) / "tasks.md").write_text(
            "- [X] test\n" + ("- [ ] browser <!-- spec-go:gui -->\n" if gui else ""))
        return path

    @unittest.skipUnless(shutil.which("openspec"), "requires OpenSpec CLI")
    def test_real_openspec_repo(self):
        spec = self.change / "specs/demo"
        spec.mkdir(parents=True)
        (spec / "spec.md").write_text(
            "## ADDED Requirements\n\n### Requirement: Output\n"
            "The command SHALL display a result.\n\n#### Scenario: Success\n"
            "- **WHEN** called\n- **THEN** it displays a result\n")
        (self.change / "proposal.md").write_text(
            "## Why\n\nShow the result of a command.\n\n## What Changes\n\n- Display a result.\n")
        self.commit(self.root)
        result = self.cli(self.root, "inspect", script=sg.__file__)
        self.assertEqual(result["mode"], "repo")
        self.assertEqual(result["changes"][0]["status"], "TODO")
        self.prepare(gui=True)
        self.assertIn("GUI", self.cli(self.root, "check", "demo", script=sg.__file__, error=True))
        checked = self.cli(self.root, "check", "demo", "--allow-gui", script=sg.__file__)
        self.assertEqual(checked["status"], "IMPLEMENTED")

    def test_standalone_reuses_verified_tree(self):
        path = self.prepare()
        tip = self.commit(path)
        result = self.cli(path, "integrate", "--expected", tip, "--check", PASS, "--final")
        proof = gf.load(gf.receipts(path) / "verified.json")
        self.assertEqual(proof["head"], result["merged"])
        self.assertEqual(proof["tree"], gf.git(self.root, "rev-parse", "HEAD^{tree}"))
        self.assertEqual(gf.git(self.root, "log", "-1", "--format=%s"), "Merge branch 'spec-go/demo'")

    def test_commit_only_named_files(self):
        (self.root / "mine").write_text("mine")
        (self.root / "other").write_text("other")
        args = ["commit", "--message", "test: scoped", "--path", "mine", "--expected"]
        self.cli(self.root, *args, self.base)
        self.assertEqual(gf.git(self.root, "status", "--short"), "?? other")
        gf.git(self.root, "add", "other")
        (self.root / "mine").write_text("more")
        self.assertIn("暂存", self.cli(self.root, *args, gf.head(self.root), error=True))
        self.assertEqual(gf.git(self.root, "diff", "--cached", "--name-only"), "other")

    def test_resume_and_gui_repair(self):
        path = self.prepare(gui=True)
        resumed = self.project().prepare("demo", False)
        self.assertEqual(resumed["status"], "IMPLEMENTED")
        self.assertEqual(resumed["worktree"], str(path))
        self.assertEqual(len(resumed["tasks"]["gui"]), 1)
        self.assertIn("new file", resumed["files"])
        self.commit(path)
        self.assertIn("new file", self.project().inspect("demo")["files"])
        self.assertIn("L1", self.integrate(path, FAIL, error=True))
        self.assertEqual(self.project().inspect("demo")["status"], "IMPLEMENTED")
        merge = self.integrate(path)
        self.assertEqual(merge["merged"], gf.head(self.root))
        self.assertEqual(self.project().inspect("demo")["status"], "MERGED")
        with self.assertRaisesRegex(ValueError, "未完成"):
            self.project().ready("demo")
        repair = self.project().prepare("demo", True)
        self.assertEqual(repair["head"], merge["merged"])
        (Path(repair["folder"]) / "tasks.md").write_text("- [x] test\n- [x] browser\n")
        fix = Path(repair["worktree"])
        self.commit(fix)
        self.integrate(fix)
        with self.assertRaisesRegex(ValueError, "L2"):
            self.project().ready("demo")
        self.cli(self.root, "verify", "--expected", gf.head(self.root), "--check", PASS)
        self.assertEqual(self.project().ready("demo")["status"], "READY_TO_ARCHIVE")

    def test_store_checks_are_not_merge_evidence(self):
        store = self.root.parent / "store"
        store.mkdir()
        self.init(store)
        self.changes = store / "openspec/changes"
        self.changes.parent.mkdir()
        (self.root / "openspec/changes").rename(self.changes)
        self.commit(self.root)
        self.commit(store)
        path = self.prepare()
        wrong = path / "openspec/specs"
        wrong.mkdir(parents=True)
        self.assertEqual(self.project().inspect("demo")["status"], "BLOCKED")
        wrong.rmdir()
        self.commit(store)
        self.commit(path)
        self.assertEqual(self.project().inspect("demo")["status"], "IMPLEMENTED")
        self.assertIn("L1", self.integrate(path, FAIL, error=True))
        self.assertEqual(self.project().inspect("demo")["status"], "IMPLEMENTED")
        self.integrate(path)
        self.assertEqual(self.project().inspect("demo")["status"], "MERGED")

    def test_new_store_is_locked_but_spec_writes_still_work(self):
        store = sg.spec_store
        path = self.root / ".spec/demo"
        steps = store.build_store_steps(self.root, "demo", "worktree", path, "spec", None)

        def setup(*args, **kwargs):
            marker = path / store.STORE_MARKER
            marker.parent.mkdir()
            marker.write_text("id: demo\n")
            return 0, {"store": {"id": "demo"}}, ""

        with patch.object(store, "openspec", side_effect=setup), patch.object(store, "emit"):
            store.execute(steps, False, True)
            self.assertFalse(path.exists())
            store.execute(steps, True, True)
        entry = next(e for e in gf.worktree_entries(self.root) if e["branch"] == "spec")
        self.assertEqual(entry["locked"], store.LOCK_REASON)
        with self.assertRaisesRegex(ValueError, "锁定"):
            gf.clean(path, "spec")
        (path / "draft").touch()
        self.commit(path)
        self.assertEqual(gf.head(self.root), self.base)

    def test_register_locks_only_new_mounts(self):
        store = sg.spec_store
        path = self.root.parent / "old"
        gf.git(self.root, "worktree", "add", "-b", "old", str(path))
        marker = path / store.STORE_MARKER
        marker.parent.mkdir()
        marker.write_text("id: old\n")
        args = SimpleNamespace(path=str(path), yes=True)
        with patch.object(store, "store_list", return_value=[]), patch.object(store, "register_store"), \
                patch.object(store, "emit"), patch.object(store, "report"):
            store.cmd_register(args, self.root, True)
        gf.git(self.root, "branch", "new")
        store.add_worktree(self.root, self.root.parent / "new", "new", "origin")
        entries = {e["branch"]: e for e in gf.worktree_entries(self.root)}
        self.assertNotIn("locked", entries["old"])
        self.assertEqual(entries["new"]["locked"], store.LOCK_REASON)

    def test_store_setup_failure_leaves_other_registration_alone(self):
        store = sg.spec_store
        path = self.root / ".spec/demo"
        steps = store.build_store_steps(self.root, "demo", "worktree", path, "spec", None)
        elsewhere = {"id": "demo", "root": str(self.root.parent / "other")}
        with patch.object(store, "openspec", return_value=(1, {}, "failed")) as cli, \
                patch.object(store, "store_list", return_value=[elsewhere]) as listing:
            with self.assertRaisesRegex(store.Fail, "failed"):
                store.execute(steps, True, True)
        cli.assert_called_once()
        listing.assert_called_once()
        self.assertFalse(path.exists())
        self.assertEqual(gf.worktrees(self.root), {"main": self.root})
        self.assertEqual(gf.git(self.root, "branch", "--list", "spec"), "")

    def test_unknown_completion_and_occupied_branch(self):
        (self.change / "tasks.md").write_text("- [x] done")
        self.commit(self.root)
        self.assertEqual(self.project().inspect("demo")["status"], "UNCONFIRMED")
        gf.git(self.root, "branch", "spec-go/demo")
        self.assertEqual(self.project().inspect("demo")["status"], "BLOCKED")

    def test_drift_after_merge(self):
        path = self.prepare()
        self.commit(path)
        self.integrate(path)
        self.cli(self.root, "verify", "--expected", gf.head(self.root), "--check", PASS)
        self.project().ready("demo")
        (path / "forgotten").write_text("unmerged")
        self.assertEqual(self.project().inspect("demo")["status"], "BLOCKED")

    def test_planning_changed_during_run(self):
        self.prepare()
        (self.change / "proposal.md").write_text("new requirements")
        self.commit(self.root)
        self.assertEqual(self.project().inspect("demo")["status"], "BLOCKED")

    def test_dirty_main_and_moving_base(self):
        path = self.prepare()
        self.commit(path)
        (self.root / "user").write_text("unrelated")
        self.assertIn("不干净", self.integrate(path, error=True))
        self.assertEqual(gf.head(self.root), self.base)
        self.commit(self.root)
        check = 'git -C "../code repo" commit --allow-empty -m concurrent'
        self.assertIn("基线已变", self.integrate(path, check, error=True))
        self.assertFalse((self.root / "new file").exists())

    def test_conflict_requires_resolution_then_fresh_gate(self):
        path = self.prepare()
        self.commit(path)
        (self.root / "new file").write_text("upstream")
        base = self.commit(self.root)
        self.integrate(path, error=True)
        self.assertEqual(gf.head(self.root), base)
        self.assertEqual(self.project().inspect("demo")["status"], "BLOCKED")
        (path / "new file").write_text("resolved")
        gf.git(path, "add", "new file")
        gf.git(path, "-c", "core.editor=true", "rebase", "--continue")
        self.assertIn("L1", self.integrate(path, FAIL, error=True))
        self.assertEqual(gf.head(self.root), base)
        result = self.integrate(path)
        self.assertEqual(result["base"], base)
        self.assertEqual((self.root / "new file").read_text(), "resolved")

    def test_parallel_branches_rebase_in_order(self):
        first = self.prepare()
        self.commit(first)
        other = self.changes / "second"
        other.mkdir()
        (other / "tasks.md").write_text("- [ ] second")
        self.commit(self.root)
        second = Path(self.project().prepare("second", False)["worktree"])
        (second / "openspec/changes/second/tasks.md").write_text("- [x] second")
        original = self.commit(second)
        a = self.integrate(first)
        b = self.integrate(second)
        self.assertEqual(b["base"], a["merged"])
        self.assertNotEqual(b["head"], original)
        self.assertEqual(self.project().inspect("demo")["status"], "MERGED")
        self.assertEqual(self.project().inspect("second")["status"], "MERGED")

    def test_scoped_publish(self):
        bare = self.root.parent / "remote.git"
        gf.git(self.root, "init", "--bare", "-b", "main", str(bare))
        gf.git(self.root, "remote", "add", "origin", str(bare))
        gf.git(self.root, "push", "origin", "main")
        self.assertEqual(self.cli(self.root, "sync")["remote"], self.base)
        path = self.prepare()
        self.commit(path)
        sha = self.integrate(path)["merged"]
        publish = ["publish", "--expected", sha, "--base", self.base, "--include", sha]
        verify = ["verify", "--expected", sha, "--check"]
        self.assertIn("L2", self.cli(self.root, *publish, error=True))
        self.cli(self.root, *verify, PASS)
        self.cli(self.root, *verify, FAIL, error=True)
        self.assertIn("L2", self.cli(self.root, *publish, error=True))
        self.cli(self.root, *verify, PASS)
        with self.assertRaisesRegex(ValueError, "推送"):
            self.project().ready("demo")
        self.cli(self.root, *publish[:-2], error=True)
        self.assertIn("范围外", self.cli(self.root, *publish[:-1], self.base, error=True))
        self.assertEqual(gf.head(bare), self.base)
        self.cli(self.root, *publish)
        self.assertEqual(gf.head(bare), sha)
        self.assertEqual(self.project().ready("demo")["status"], "READY_TO_ARCHIVE")


if __name__ == "__main__":
    unittest.main()
