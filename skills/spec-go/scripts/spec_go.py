#!/usr/bin/env python3
"""在代码仓主工作树扫描、创建/恢复 change 工作树，核对交付证据。"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

sys.dont_write_bytecode = True
skills = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(skills / name / "scripts") for name in ("git-finish", "spec-new")]
try:
    import git_finish as gf
    import spec_store
except ImportError as exc:
    sys.exit(f"请在同一技能根安装 git-finish 和 spec-new：{exc}")


def planning(root):
    state = spec_store.probe(root)
    gf.require(state["mode"] in ("repo", "store") and not state["in_store"],
               f"请在已配置 OpenSpec 的代码仓运行：{state['mode']}")
    for finding in state["findings"]:
        gf.require(finding["severity"] != "error" and finding["code"] != "store_behind",
                   finding["message"])
    changes = Path(state["root"]["path"]).resolve() / "openspec" / "changes"
    if state["mode"] == "repo":
        gf.require(changes.is_relative_to(root), "仓内规划目录不在代码仓内")
    return changes, state["mode"]


def tasks(folder):
    path = folder / "tasks.md"
    result = {"total": 0, "done": 0, "pending": [], "gui": []}
    if not path.is_file():
        return result
    fence = None
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if fence:
            if re.fullmatch(rf"\s*{fence[0]}{{{len(fence)},}}\s*", line):
                fence = None
            continue
        marker = re.match(r"\s*(`{3,}|~{3,})", line)
        if marker:
            fence = marker[1]
            continue
        match = re.match(r"\s*(?:[-*+]|\d+[.)])\s+\[([ xX])\](?:\s+|$)(.*)", line)
        if not match:
            continue
        result["total"] += 1
        if match[1] != " ":
            result["done"] += 1
        else:
            key = "gui" if match[2].endswith("<!-- spec-go:gui -->") else "pending"
            result[key].append({"line": number, "task": match[2]})
    return result


def fingerprint(folder, specs_only=False):
    digest = hashlib.sha256()
    for path in sorted(folder.rglob("*")):
        if path.is_file() and not (specs_only and path == folder / "tasks.md"):
            digest.update(str(path.relative_to(folder)).encode() + b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def files(path, main):
    changed = gf.git(path, "diff", "--name-only", "-z", "--no-renames",
                     gf.git(path, "merge-base", "HEAD", main), "--")
    new = gf.git(path, "ls-files", "-z", "--others", "--exclude-standard")
    return sorted(set((changed + new).split("\0")) - {""})


class Project:
    def __init__(self, root, main, changes, mode):
        self.root, self.main, self.changes = root, main, changes
        self.local = mode == "repo"
        self.head = gf.head(root)
        self.directory = gf.common(root) / "spec-go"
        self.trees = gf.worktrees(root)
        self.receipts = gf.receipts(root)
        self.merges = {}
        for path in (self.receipts / "merges").glob("*.json"):
            record = gf.load(path)
            if gf.ancestor(self.root, record["merged"], self.head):
                self.merges[record["branch"]] = record

    def state(self, name):
        gf.require(re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name), f"无效 change 名：{name}")
        return self.directory / f"{name}.json"

    def inspect(self, name):
        state = gf.load(self.state(name))
        folder = self.changes / name
        gf.require(folder.is_dir() and not folder.is_symlink(), f"找不到 change：{name}")
        attempts = state.get("branches", [])
        merges = []
        for item in attempts:
            receipt = self.merges.get(item)
            if receipt:
                merges.append(receipt["merged"])
            else:
                break
        active = len(merges) < len(attempts)
        name_ref = attempts[-1] if attempts else f"spec-go/{name}"
        path = self.trees.get(name_ref)
        conflicts = []
        if active and path and self.local:
            folder = path / folder.relative_to(self.root)
        if state and state["planning"] != str(self.changes):
            conflicts.append("规划根已变化")
        if state and (state["specs"] != fingerprint(self.changes / name, specs_only=True)
                      or state["specs"] != fingerprint(folder, specs_only=True)):
            conflicts.append("规格已变化，重新评审并核实交付记录")
        if active and (not path or str(path) != state["path"] or name_ref in self.merges):
            conflicts.append("执行分支位置或历史已变，核查 worktree / rebase / 合入记录")
        if not state and (path or gf.git(self.root, "branch", "--list", name_ref)):
            conflicts.append("存在未登记的同名分支")
        for item in attempts[:len(merges)]:
            prior = self.trees.get(item)
            if prior and (not prior.is_dir() or gf.head(prior) != self.merges[item]["head"]
                          or gf.git(prior, "status", "--porcelain", "-uall")):
                conflicts.append(f"已合入的 {item} 有额外改动或工作树丢失")
        if not folder.is_dir():
            conflicts.append("worktree 未包含规划工件")
        progress = tasks(folder)
        if not progress["total"]:
            conflicts.append("缺少 tasks.md 或有效任务")
        if active and path and not path.is_dir():
            conflicts.append("工作树目录丢失")
        if not self.local and active and path and any(
                (path / "openspec" / part).exists() for part in ("specs", "changes")):
            conflicts.append("已使用独立 store，代码工作树中不应出现规划目录")
        if self.local and gf.git(self.root, "status", "--porcelain", "--", str(self.changes / name)):
            conflicts.append("主线规划尚未提交")
        if self.local and not gf.git(self.root, "ls-files", "--", str(self.changes / name / "tasks.md")):
            conflicts.append("主线未跟踪 tasks.md")
        if active and path and path.is_dir() and gf.ancestor(self.root, gf.head(path), self.head) \
                and gf.head(path) != state["base"]:
            conflicts.append("分支已在主线但缺少合入凭据，需人工核实")
        if conflicts:
            status = "BLOCKED"
        elif active:
            status = "RUNNING" if progress["pending"] else "IMPLEMENTED"
        elif merges:
            ready = state.get("ready", {})
            if (ready and gf.ancestor(self.root, ready["head"], self.head)
                    and ready["plan"] == fingerprint(folder)):
                status = "READY_TO_ARCHIVE"
            else:
                status = "MERGED"
        elif progress["done"] == progress["total"]:
            status = "UNCONFIRMED"
        else:
            status = "TODO"
        info = dict(name=name, status=status, branch=name_ref, worktree=str(path) if path else None,
                    folder=str(folder), tasks=progress, conflicts=conflicts, merges=merges,
                    log_dir=str(self.directory / "logs" / name))
        if active and path and not conflicts:
            info.update(files=files(path, self.main), head=gf.head(path))
        return info

    def prepare(self, name, repair):
        info = self.inspect(name)
        if info["status"] in ("RUNNING", "IMPLEMENTED"):
            gf.require(repair == bool(info["merges"]), "恢复模式不匹配")
            return info
        gf.require(info["status"] == ("MERGED" if repair else "TODO"),
                   f"不能创建工作树：{info['status']} {info['conflicts']}")
        state_path = self.state(name)
        previous = gf.load(state_path).get("branches", [])
        suffix = f"-fix-{len(previous)}" if repair else ""
        branch = f"spec-go/{name}" if not repair else f"spec-go-fix/{name}/{len(previous)}"
        path = self.root.with_name(f"{self.root.name}-spec-go-{name}{suffix}")
        gf.add_worktree(self.root, path, branch, self.head)
        gf.save(state_path, dict(planning=str(self.changes), branches=previous + [branch],
                                 specs=fingerprint(self.changes / name, specs_only=True),
                                 path=str(path), base=self.head))
        Path(info["log_dir"]).mkdir(parents=True, exist_ok=True)
        self.trees[branch] = path
        return self.inspect(name)

    def ready(self, name):
        info = self.inspect(name)
        gf.require(info["status"] == "MERGED", "缺少合入证据或仍有在飞工作")
        gf.require(info["tasks"]["total"] == info["tasks"]["done"], "仍有未完成任务")
        gf.clean(self.root, self.main, self.head)
        proof = gf.load(self.receipts / "verified.json")
        gf.require(proof.get("head") == self.head, "最终代码尚未通过 L2")
        if gf.git(self.root, "remote"):
            gf.require(gf.load(self.receipts / "published.json").get("head") == self.head,
                       "尚未登记该主线的推送结果")
        state_path = self.state(name)
        state = gf.load(state_path)
        state["ready"] = dict(head=self.head, plan=fingerprint(Path(info["folder"])), log=proof["log"])
        gf.save(state_path, state)
        return self.inspect(name)

    def check(self, name, allow_gui):
        info = self.inspect(name)
        gf.require(info["status"] in ("IMPLEMENTED", "MERGED"), f"不可收口：{info['status']}")
        gf.require(not info["tasks"]["pending"], "存在未完成的普通任务")
        gf.require(allow_gui or not info["tasks"]["gui"], "GUI 尚未验证")
        process = subprocess.run(["openspec", "validate", name, "--type", "change", "--no-interactive"],
                                 cwd=Path(info["folder"]).parents[2], capture_output=True, text=True)
        gf.require(not process.returncode, process.stderr or process.stdout)
        return info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", default="main")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("inspect").add_argument("name", nargs="?")
    prepare = commands.add_parser("prepare")
    prepare.add_argument("name")
    prepare.add_argument("--repair", action="store_true")
    check = commands.add_parser("check")
    check.add_argument("name")
    check.add_argument("--allow-gui", action="store_true")
    commands.add_parser("ready").add_argument("name")
    args = parser.parse_args()
    root = Path(gf.git(".", "rev-parse", "--show-toplevel")).resolve()
    gf.require(gf.branch(root) == args.main, f"请从检出 {args.main} 的工作树调用")
    project = Project(root, args.main, *planning(root))
    if args.action == "prepare":
        result = project.prepare(args.name, args.repair)
    elif args.action == "check":
        result = project.check(args.name, args.allow_gui)
    elif args.action == "ready":
        result = project.ready(args.name)
    else:
        names = [args.name] if args.name else sorted(
            p.name for p in project.changes.glob("*") if p.is_dir() and p.name != "archive"
            and not p.name.startswith("."))
        result = dict(main=project.head, mode="repo" if project.local else "store",
                      verified=gf.load(project.receipts / "verified.json").get("head") == project.head,
                      published=gf.load(project.receipts / "published.json").get("head") == project.head,
                      dirty=gf.git(root, "status", "--short", "-uall").splitlines(),
                      changes=[project.inspect(name) for name in names])
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, spec_store.Fail) as exc:
        sys.exit(f"spec-go: {exc}")
