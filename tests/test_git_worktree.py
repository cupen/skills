import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "skills/git-worktree/scripts/git_worktree.py"
sys.path.insert(0, str(SCRIPT.parent))
import git_worktree as wt  # noqa: E402

git = wt.gf.git


class Worktrees(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "code repo"
        self.root.mkdir()
        env = patch.dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", CI="true")
        env.start()
        self.addCleanup(env.stop)
        git(self.root, "init", "-b", "main")
        git(self.root, "config", "user.name", "Test")
        git(self.root, "config", "user.email", "test@example.invalid")
        (self.root / ".gitignore").write_text(".env\n")
        git(self.root, "add", ".gitignore")
        git(self.root, "commit", "-m", "init")
        self.base = wt.gf.head(self.root)

    def cli(self, *args, error=False):
        proc = subprocess.run([sys.executable, "-B", SCRIPT, *args], cwd=self.root,
                              capture_output=True, text=True, timeout=20)
        if error:
            self.assertNotEqual(proc.returncode, 0)
            self.assertNotIn("Traceback", proc.stderr)
            return proc.stderr
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def apply(self, *args):
        report = self.cli(*args)
        self.assertTrue(report["preview"])
        return self.cli(*args, "--apply", report["token"])

    def add(self, name):
        return Path(self.apply("add", name, f"feat/{name}")["path"])

    def test_preview_local_and_tracking(self):
        report = self.cli("add", "login/2", "feat/login")
        self.assertFalse(Path(report["path"]).exists())
        self.assertEqual(Path(report["path"]).name, "code repo-login-2")
        git(self.root, "branch", "feat/login")
        self.assertIn("变化", self.cli("add", "login/2", "feat/login", "--apply",
                                      report["token"], error=True))
        self.assertEqual(self.apply("add", "login/2", "feat/login")["mode"], "local")
        self.assertIn("分支已占用", self.cli("add", "duplicate", "feat/login", error=True))
        remote = self.root.parent / "remote.git"
        git(self.root, "init", "--bare", str(remote))
        git(self.root, "remote", "add", "origin", str(remote))
        git(self.root, "push", "origin", "HEAD:refs/heads/feat/pay")
        tracked = self.apply("add", "pay", "feat/pay")
        self.assertEqual(tracked["mode"], "track")
        self.assertEqual(git(tracked["path"], "rev-parse", "--abbrev-ref", "@{u}"), "origin/feat/pay")

    def test_update_and_finish_scope(self):
        path = self.add("login")
        git(path, "commit", "--allow-empty", "-m", "feature")
        git(self.root, "commit", "--allow-empty", "-m", "main")
        before = wt.gf.head(path)
        plan = self.cli("plan", "update", "login")
        self.assertEqual(plan["selected"][0]["ahead"], 1)
        self.assertEqual(wt.gf.head(path), before)
        (path / "user").write_text("dirty")
        self.assertIn("变化", self.cli("update", "login", "--apply", plan["token"], error=True))
        self.assertEqual(self.cli("plan", "update")["selected"], [])
        self.assertEqual(self.cli("plan", "finish")["selected"][0]["branch"], "feat/login")
        git(path, "add", "user")
        git(path, "commit", "-m", "finish work")
        base = wt.gf.head(self.root)
        result = self.apply("update", "feat/login")
        self.assertTrue(wt.gf.ancestor(path, base, result["head"]))
        self.assertEqual(wt.gf.head(self.root), base)
        self.assertEqual(self.cli("plan", "clean")["selected"], [])

    def test_explicit_selection_is_not_adoption(self):
        path = self.root.parent / "other"
        git(self.root, "worktree", "add", "-b", "outside", str(path))
        self.assertEqual(self.cli("plan", "clean")["selected"], [])
        selected = self.cli("plan", "clean", "outside")["selected"]
        self.assertFalse(selected[0]["managed"])
        git(path, "commit", "--allow-empty", "-m", "feature")
        git(self.root, "commit", "--allow-empty", "-m", "upstream")
        for action in ("finish", "update"):
            self.assertEqual(self.cli("plan", action)["selected"], [])
            self.assertEqual(len(self.cli("plan", action, "outside")["selected"]), 1)
        self.apply("update", str(path))
        self.assertEqual(self.cli("plan", "finish")["selected"], [])
        path.rename(self.root.parent / "offline")
        self.assertEqual(self.cli("plan", "prune")["selected"], [])
        self.assertEqual(len(self.cli("plan", "prune", "outside")["selected"]), 1)

    def test_management_bound_to_registration_and_branch(self):
        path = self.add("docs")
        git(path, "switch", "-c", "replacement")
        self.assertEqual(self.cli("plan", "clean")["selected"], [])
        git(path, "switch", "feat/docs")
        self.assertTrue(self.cli("plan", "clean")["selected"][0]["managed"])
        git(self.root, "worktree", "remove", str(path))
        git(self.root, "worktree", "add", str(path), "feat/docs")
        self.assertEqual(self.cli("plan", "clean")["selected"], [])

    def test_locked_and_detached_protected_even_when_named(self):
        path = self.add("locked")
        detached = self.root.parent / "detached"
        git(self.root, "worktree", "add", "--detach", str(detached))
        before = self.cli("remove", str(path))
        git(self.root, "worktree", "lock", "--reason", "busy", str(path))
        plan = self.cli("plan", "clean", str(path), str(detached))
        self.assertEqual(plan["selected"], [])
        self.assertIn("变化", self.cli("remove", str(path), "--apply", before["token"], error=True))
        self.assertTrue(path.exists())
        args = ["integrate", "--expected", self.base, "--check", "git status"]
        with self.assertRaisesRegex(ValueError, "锁定"):
            wt.gf.clean(path, "feat/locked")
        (path / "mine").write_text("data")
        for command in (args, ["commit", "--expected", self.base, "--message", "test", "--path", "mine"]):
            proc = subprocess.run([sys.executable, "-B", wt.gf.__file__, *command],
                                  cwd=path, text=True, capture_output=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("锁定", proc.stderr)
        self.assertEqual(git(path, "status", "--short"), "?? mine")

    def test_git_only_installation(self):
        isolated = self.root.parent / "skills"
        for script in (SCRIPT, Path(wt.gf.__file__)):
            dest = isolated / script.parent.parent.name / "scripts"
            dest.mkdir(parents=True)
            shutil.copy(script, dest)
        tools = self.root.parent / "bin"
        tools.mkdir()
        (tools / "git").symlink_to(shutil.which("git"))
        with patch.dict(os.environ, PATH=str(tools)), patch.object(
                sys.modules[__name__], "SCRIPT", isolated / "git-worktree/scripts" / SCRIPT.name):
            path = self.add("isolated")
            self.assertEqual(self.cli("plan", "clean")["selected"][0]["path"], str(path))

    def test_clean_refuses_ignored_files_and_keeps_branch(self):
        path = self.add("docs")
        other = self.add("other")
        (other / ".env").write_text("local")
        plan = self.cli("plan", "clean")
        self.assertEqual([row["path"] for row in plan["selected"]], [str(path)])
        self.apply("remove", "docs")
        self.assertFalse(path.exists())
        self.assertTrue((other / ".env").exists())
        self.assertEqual(wt.resolve(self.root, "refs/heads/feat/docs"), self.base)

    def test_prune_only_confirmed_stale_record(self):
        for name in ("a", "b"):
            path = self.add(name)
            path.rename(path.with_name("offline-" + name))
        self.assertEqual(len(self.cli("plan", "prune")["selected"]), 2)
        self.apply("prune", "a")
        remaining = self.cli("plan", "prune")["selected"]
        self.assertEqual([row["branch"] for row in remaining], ["feat/b"])

    def test_primary_and_main_are_both_protected(self):
        git(self.root, "switch", "-c", "feature")
        git(self.root, "commit", "--allow-empty", "-m", "primary work")
        main = self.root.parent / "integration"
        git(self.root, "worktree", "add", str(main), "main")
        report = self.cli("list")
        self.assertEqual(report["base"], self.base)
        rows = {r["branch"]: r for r in report["worktrees"]}
        self.assertIn("primary", rows["feature"]["excluded"])
        self.assertIn("main", rows["main"]["excluded"])
        self.assertFalse(any(r["actions"] for r in rows.values()))

    def test_conflict_keeps_main_and_can_resume(self):
        path = self.add("conflict")
        for folder, text in [(path, "branch"), (self.root, "upstream")]:
            (folder / "shared").write_text(text)
            git(folder, "add", "shared")
            git(folder, "commit", "-m", text)
        base = wt.gf.head(self.root)
        plan = self.cli("update", "conflict")
        self.cli("update", "conflict", "--apply", plan["token"], error=True)
        self.assertEqual(wt.gf.head(self.root), base)
        self.assertEqual(self.cli("plan", "finish")["selected"], [])
        (path / "shared").write_text("resolved")
        git(path, "add", "shared")
        git(path, "-c", "core.editor=true", "rebase", "--continue")
        self.assertEqual(self.cli("plan", "update")["selected"], [])
        self.assertEqual(self.cli("plan", "finish")["selected"][0]["path"], str(path))


if __name__ == "__main__":
    unittest.main()
