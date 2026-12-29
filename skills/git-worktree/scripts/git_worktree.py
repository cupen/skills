#!/usr/bin/env python3
"""查看、规划、创建、同步和清理 Git 工作树。默认只预览。"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "git-finish/scripts"))
try:
    import git_finish as gf
except ImportError:
    sys.exit("请在同一技能根安装 git-finish")


MANAGED = "git-worktree.json"


def managed_trees(root):
    # 登记随 Git 的单棵工作树一起删除；目录临时离线时仍能核对 prune 范围。
    managed = set()
    for marker in (gf.common(root) / "worktrees").glob(f"*/{MANAGED}"):
        record = gf.load(marker)
        path = Path(record["path"])
        link = (marker.parent / "gitdir").read_text(encoding="utf-8").rstrip("\n")
        if (marker.parent / link).resolve() == (path / ".git").resolve():
            managed.add((path, record["branch"]))
    return managed


def resolve(root, ref):
    return gf.git(root, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}")


def add_plan(root, args):
    gf.check_unlocked(root)
    name = args.branch
    gf.require(not name.startswith("-"), "无效分支名")
    gf.require(gf.git(root, "check-ref-format", "--branch", name) == name, "请指定完整分支名")
    label = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", args.feature).strip(" .")
    gf.require(label, "缺少有效功能名")
    path = root.with_name(f"{root.name}-{label}")
    gf.require(not path.exists() and not path.is_symlink(), f"路径占用：{path}")
    gf.require(name not in gf.worktrees(root), f"分支已占用：{name}")
    refs = set(gf.git(root, "for-each-ref", "--format=%(refname)", "refs/heads",
                      "refs/remotes").splitlines())
    local = f"refs/heads/{name}"
    tracking = [f"refs/remotes/{remote}/{name}" for remote in gf.git(root, "remote").splitlines()
                if f"refs/remotes/{remote}/{name}" in refs]
    if local in refs:
        gf.require(gf.git(root, "rev-parse", "--symbolic-full-name", name) == local,
                   "分支名与其它引用冲突，请先消除歧义")
        mode, start = "local", local
    elif tracking:
        gf.require(len(tracking) == 1, "多个远端有同名分支，先明确跟踪关系")
        mode, start = "track", tracking[0]
    else:
        mode, start = "new", args.base or "HEAD"
    gf.require(not args.base or mode == "new", "已有分支不能指定新基点")
    sha = resolve(root, start)
    return dict(action="add", path=str(path), branch=name, mode=mode, start=start, head=sha)


def inventory(root, main, targets=()):
    entries = list(gf.worktree_entries(root))
    managed = managed_trees(root)
    integration = next((e for e in entries if e["branch"] == main), None)
    base = integration.get("HEAD") if integration else None
    if base and not base.strip("0"):
        base = None
    primary = Path(entries[0]["path"])
    rows = [dict(path=e["path"], branch=e["branch"], head=e.get("HEAD"),
                 managed=(Path(e["path"]), e["branch"]) in managed, excluded=[], actions=[])
            for e in entries]
    report = dict(main=main, base=base, primary=str(primary), worktrees=rows)
    explicit = choose(report, targets) if targets else []
    for e, row in zip(entries, rows):
        path, name, tip = Path(e["path"]), e["branch"], e.get("HEAD")
        reasons = row["excluded"]
        if path == primary:
            reasons.append("primary")
        if name == main:
            reasons.append("main")
        if not name:
            reasons.append("detached")
        if "locked" in e:
            reasons.append("locked")
        if not reasons and not row["managed"] and row not in explicit:
            reasons.append("unmanaged")
        if "prunable" in e or not path.is_dir():
            if not reasons and "prunable" in e and not path.exists() and not path.is_symlink():
                row["actions"].append("prune")
            reasons.append("missing")
            continue
        if "bare" in e or "locked" in e or "unmanaged" in reasons:
            continue
        if path.is_symlink() or gf.common(path) != gf.common(root):
            reasons.append("foreign")
            continue
        row["dirty"] = bool(gf.git(path, "--no-optional-locks", "status", "--porcelain", "-uall"))
        if not base or "locked" in integration or not tip or not tip.strip("0"):
            reasons.append("no-base")
            continue
        ahead, behind = gf.git(root, "rev-list", "--left-right", "--count", f"{tip}...{base}").split()
        row.update(ahead=int(ahead), behind=int(behind))
        if reasons:
            continue
        try:
            gf.git(root, "merge-base", tip, base)
            gf.check_idle(path)
        except ValueError as exc:
            reasons.append(f"blocked: {exc}")
            continue
        if row["dirty"] or row["ahead"]:
            row["actions"].append("finish")
        if not row["dirty"] and row["ahead"] and row["behind"]:
            row["actions"].append("update")
        if not row["dirty"] and not row["ahead"] and path != root:
            # git worktree remove 也会删除被忽略的文件（例如本地 .env）。
            if any(Path(other["path"]).is_relative_to(path) for other in entries if other != e):
                reasons.append("nested-worktree")
            elif gf.git(path, "ls-files", "--others", "--ignored", "--exclude-standard", "--directory"):
                reasons.append("ignored-files")
            else:
                row["actions"].append("clean")
    return report


def choose(report, targets):
    rows = report["worktrees"]
    if not targets:
        return rows
    selected = []
    prefix = Path(report["primary"]).name + "-"
    for target in targets:
        matches = [r for r in rows if target in (
            r["path"], r["branch"], Path(r["path"]).name,
            Path(r["path"]).name.removeprefix(prefix))]
        gf.require(target and len(matches) == 1, f"目标不存在或不唯一，请用绝对路径：{target}")
        gf.require(matches[0] not in selected, f"重复目标：{target}")
        selected.append(matches[0])
    return selected


def plan(root, args):
    if args.command == "add":
        return add_plan(root, args)
    if args.command == "list":
        return inventory(root, args.main)
    gf.check_unlocked(root)
    report = inventory(root, args.main, args.targets)
    action = args.action if args.command == "plan" else args.command
    rows = choose(report, args.targets)
    report.update(action=action, selected=[r for r in rows if action in r["actions"]])
    return report


def token(report):
    return hashlib.sha256(json.dumps(report, sort_keys=True).encode()).hexdigest()[:16]


def execute(root, args, report):
    gf.require(args.apply == token(report), "计划或现场已变化，请重新预览")
    if args.command == "add":
        path = Path(report["path"])
        start = report["head"] if report["mode"] == "new" else report["start"]
        gf.add_worktree(root, path, report["branch"], start, report["mode"])
        gf.clean(path, report["branch"], report["head"])
        directory = Path(gf.git(path, "rev-parse", "--absolute-git-dir"))
        gf.save(directory / MANAGED, dict(path=str(path), branch=report["branch"]))
        return report
    gf.require(len(report["selected"]) == 1 and len(args.targets) == 1,
               "每次仅对一个明确选中的候选执行，批量操作请按确认顺序逐项调用")
    row = report["selected"][0]
    path = Path(row["path"])
    if args.command == "prune":
        # 精确移除已失效的单项登记，绝不全局 prune。
        gf.require(not path.exists() and not path.is_symlink(), "目录已恢复，保留登记")
    else:
        main = gf.worktrees(root).get(args.main)
        gf.require(main, "缺少可用主线工作树")
        gf.clean(main, args.main, report["base"])
        gf.clean(path, row["branch"], row["head"])
        if args.command == "update":
            tip = gf.rebase(path, row["branch"], row["head"], report["base"])
            gf.clean(main, args.main, report["base"])
            return dict(action="update", path=str(path), before=row["head"], head=tip)
        gf.require(gf.ancestor(root, row["head"], report["base"]), "分支未合入主线")
    gf.git(root, "worktree", "remove", str(path))
    return dict(action=args.command, removed=str(path), retained_branch=row["branch"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", default="main")
    cmds = parser.add_subparsers(dest="command", required=True)
    cmds.add_parser("list")
    actions = ("update", "finish", "clean", "prune")
    preview = cmds.add_parser("plan")
    preview.add_argument("action", choices=actions)
    preview.add_argument("targets", nargs="*")
    for command in ("add", "update", "remove", "prune"):
        sub = cmds.add_parser(command)
        if command == "add":
            sub.add_argument("feature")
            sub.add_argument("branch")
            sub.add_argument("--base")
        else:
            sub.add_argument("targets", nargs=1)
        sub.add_argument("--apply", metavar="TOKEN", help="使用已确认的预览 token 执行")
    args = parser.parse_args()
    if args.command == "remove":
        args.command = "clean"
    root = Path(gf.git(".", "rev-parse", "--show-toplevel")).resolve()
    report = plan(root, args)
    if getattr(args, "apply", None):
        result = execute(root, args, report)
    else:
        result = {**report, "preview": True, "token": token(report)}
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError) as exc:
        sys.exit(f"git-worktree: {exc}")
