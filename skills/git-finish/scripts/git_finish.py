#!/usr/bin/env python3
"""Git 收尾的确定性步骤。提交归属、门禁选择与冲突裁决由调用者负责。"""
import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile


def require(ok, message):
    if not ok:
        raise ValueError(message)


def git(root, *args):
    proc = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    require(not proc.returncode, proc.stderr.strip() or proc.stdout.strip() or str(args))
    return proc.stdout.rstrip("\n")


def common(root):
    return Path(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir"))


def branch(root):
    return git(root, "symbolic-ref", "--short", "HEAD")


def head(root):
    return git(root, "rev-parse", "HEAD")


def ancestor(root, old, new):
    return subprocess.run(["git", "merge-base", "--is-ancestor", old, new],
                          cwd=root, capture_output=True).returncode == 0


def worktree_entries(root):
    """保留 detached、锁定及失效记录；路径可能包含空白或换行。"""
    for record in git(root, "worktree", "list", "--porcelain", "-z").split("\0\0"):
        if not record:
            continue
        fields = {}
        for line in record.split("\0"):
            key, _, value = line.partition(" ")
            fields[key] = value or True
        fields["path"] = fields.pop("worktree")
        fields["branch"] = fields.get("branch", "").removeprefix("refs/heads/")
        yield fields


def worktrees(root):
    return {entry["branch"]: Path(entry["path"]) for entry in worktree_entries(root)
            if entry["branch"]}


def check_unlocked(root):
    # Git 的 worktree lock 本身不阻止 commit / rebase。
    git_dir = Path(git(root, "rev-parse", "--absolute-git-dir"))
    require(not (git_dir / "locked").exists(), f"工作树已锁定：{root}")


def add_worktree(root, path, name, start, mode="new"):
    check_unlocked(root)
    require(not path.exists() and not path.is_symlink(), f"路径占用：{path}")
    require(name not in worktrees(root), f"分支已占用：{name}")
    if mode == "local":
        git(root, "worktree", "add", str(path), name)
    elif mode == "track":
        git(root, "worktree", "add", "--track", "-b", name, str(path), start)
    else:
        require(mode == "new", "未知创建模式")
        git(root, "worktree", "add", "--no-track", "-b", name, str(path), start)


def rebase(root, name, expected, base):
    clean(root, name, expected)
    git(root, "merge-base", expected, base)
    git(root, "rebase", "--no-autostash", "--no-update-refs", base)
    return clean(root, name)


def check_idle(root):
    git_dir = Path(git(root, "rev-parse", "--absolute-git-dir"))
    for marker in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply",
                   "sequencer", "BISECT_START"):
        require(not (git_dir / marker).exists(), f"先处理 {marker}")


def clean(root, name, expected=None):
    check_unlocked(root)
    require(branch(root) == name, f"须在 {name} 的 worktree 操作")
    require(not git(root, "status", "--porcelain", "-uall"), f"{root} 不干净，保留现场")
    check_idle(root)
    sha = head(root)
    require(expected is None or sha == expected, f"{name} 基线已变，重新核对并验收")
    return sha


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(f.name, path)
    return data


def load(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def receipts(root):
    return common(root) / "git-finish"


def commit(root, args):
    check_unlocked(root)
    check_idle(root)
    require(head(root) == args.expected and branch(root), "提交前基线已变")
    require(not git(root, "diff", "--cached", "--name-only"), "已有暂存改动，先核实归属")
    for path in args.path:
        file = root / path
        require(not Path(path).is_absolute() and ".." not in Path(path).parts
                and file.parent.resolve().is_relative_to(root) and not file.is_dir(),
                f"只允许仓内单个文件：{path}")
    # 不让 Git 将路径中的 *、: 等解释为匹配表达式。
    git(root, "--literal-pathspecs", "add", "--", *args.path)
    check_unlocked(root)
    require(head(root) == args.expected, "提交前基线已变，保留暂存区")
    git(root, "--literal-pathspecs", "commit", "--only", "-m", args.message, "--", *args.path)
    return {"head": head(root), "paths": args.path}


def gate(root, name, sha, checks, level):
    clean(root, name, sha)
    logs = receipts(root) / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=logs, prefix=f"{level}-{sha[:10]}-",
                                     suffix=".log", delete=False) as log:
        for check in checks:
            argv = shlex.split(check)
            require(argv, "门禁命令为空")
            log.write(f"$ {check}\n".encode())
            log.flush()
            result = subprocess.run(argv, cwd=root, stdout=log, stderr=subprocess.STDOUT)
            require(not result.returncode, f"{level} 失败：{check}；日志 {log.name}")
            clean(root, name, sha)
    return {"head": sha, "tree": git(root, "rev-parse", "HEAD^{tree}"),
            "checks": checks, "log": log.name}


def sync(root, args):
    before = clean(root, args.main)
    if not git(root, "remote"):
        return {"head": before, "remote": None}
    require(args.remote in git(root, "remote").splitlines(), "须指定已配置的远端名")
    git(root, "fetch", args.remote, f"refs/heads/{args.main}")
    remote = git(root, "rev-parse", "FETCH_HEAD")
    clean(root, args.main, before)
    if not ancestor(root, remote, before):
        if ancestor(root, before, remote):
            git(root, "merge", "--ff-only", remote)
        else:
            require(args.allow_rewrite, "本地主线已与远端分叉，停下核对提交归属")
            git(root, "merge-base", before, remote)
            git(root, "rebase", "--no-autostash", "--no-update-refs", "--rebase-merges", remote)
    return {"remote": remote, "head": clean(root, args.main),
            "outgoing": git(root, "log", "--oneline", f"{remote}..HEAD").splitlines()}


def integrate(root, args):
    name = branch(root)
    require(name != args.main, "在待合入分支运行 integrate")
    main = worktrees(root).get(args.main)
    require(main, f"没有检出 {args.main} 的 worktree")
    base = clean(main, args.main)
    tip = clean(root, name, args.expected)
    require(not ancestor(root, tip, base), "分支已合入或没有新提交")
    tip = rebase(root, name, tip, base)
    require(tip != base and ancestor(root, base, tip), "没有可合入的新提交或基线错误")
    result = gate(root, name, tip, args.check, "L2" if args.final else "L1")
    clean(main, args.main, base)
    clean(root, name, tip)
    mode = "--ff-only" if args.ff_only else "--no-ff"
    require(git(main, "rev-parse", "--symbolic-full-name", name) == f"refs/heads/{name}",
            "分支名存在歧义，请核实名为该分支的其他引用")
    git(main, "merge", "--no-autostash", mode, "--no-edit", name)
    merged = clean(main, args.main)
    parents = git(main, "show", "-s", "--format=%P", merged).split()
    require((merged == tip if args.ff_only else parents == [base, tip])
            and git(main, "rev-parse", "HEAD^{tree}") == result["tree"],
            "合入结果与验收对象不一致，停止推送并检查现场")
    result.update(branch=name, base=base, merged=merged)
    save(receipts(root) / "merges" / f"{merged}.json", result)
    if args.final:
        save(receipts(root) / "verified.json", {**result, "head": merged})
    return result


def publish(root, args):
    sha = clean(root, args.main, args.expected)
    directory = receipts(root)
    require(load(directory / "verified.json").get("head") == sha, "该提交没有通过 L2")
    require(args.remote in git(root, "remote").splitlines(), "须指定已配置的远端名")
    require(git(root, "remote", "get-url", "--push", "--all", args.remote)
            == git(root, "remote", "get-url", args.remote), "推送目标和同步目标不一致，需人工核对")
    require(ancestor(root, args.base, sha), "推送范围起点不是当前主线祖先")
    if args.include:
        # 从当前顶点倒推，不允许夹带未交接的本地提交。
        cursor = sha
        pending = set(args.include)
        while cursor != args.base:
            receipt = load(directory / "merges" / f"{cursor}.json")
            require(cursor in pending and receipt.get("merged") == cursor, f"范围外提交 {cursor}")
            pending.remove(cursor)
            cursor = receipt["base"]
        require(not pending, "交接清单与推送范围不一致")
    ref = f"refs/heads/{args.main}"
    remote = git(root, "ls-remote", "--exit-code", args.remote, ref).split()[0]
    require(remote in (args.base, sha), "远端基线已变，重新同步、验收")
    clean(root, args.main, sha)
    if remote != sha:
        git(root, "push", "--no-follow-tags", args.remote, f"{sha}:{ref}")
    return save(directory / "published.json", {"head": sha, "remote": args.remote})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", default="main")
    parser.add_argument("--remote", default="origin")
    cmds = parser.add_subparsers(dest="action", required=True)
    stage = cmds.add_parser("commit", help="按已核对的仓库相对文件名提交")
    stage.add_argument("--expected", required=True)
    stage.add_argument("--message", required=True)
    stage.add_argument("--path", action="append", required=True)
    cmds.add_parser("sync").add_argument("--allow-rewrite", action="store_true",
                                        help="允许重放已确认归属的本地主线提交")
    for action in ("integrate", "verify", "publish"):
        sub = cmds.add_parser(action)
        sub.add_argument("--expected", required=True, help="操作前确认过的完整 HEAD")
        if action != "publish":
            sub.add_argument("--check", action="append", required=True,
                             help="可重复；按 argv 执行，不解释管道或 shell 运算符")
        if action == "integrate":
            sub.add_argument("--ff-only", action="store_true")
            sub.add_argument("--final", action="store_true", help="独立收尾：分支上执行的是完整最终门禁")
        if action == "publish":
            sub.add_argument("--base", required=True, help="已核对的远端 SHA")
            scope = sub.add_mutually_exclusive_group(required=True)
            scope.add_argument("--include", action="append", help="限定允许发布的合入 SHA，可重复")
            scope.add_argument("--standalone", action="store_true", help="独立收尾，已人工核对整个范围")
    args = parser.parse_args()
    root = Path(git(".", "rev-parse", "--show-toplevel"))
    git(root, "check-ref-format", "--branch", args.main)
    require(not args.remote.startswith("-"), "无效远端")
    if args.action == "verify":
        clean(root, args.main, args.expected)
        save(receipts(root) / "verified.json", {"pending": args.expected})
        result = gate(root, args.main, args.expected, args.check, "L2")
        save(receipts(root) / "verified.json", result)
    else:
        result = {"commit": commit, "sync": sync, "integrate": integrate, "publish": publish}[args.action](root, args)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as exc:
        sys.exit(f"git-finish: {exc}")
