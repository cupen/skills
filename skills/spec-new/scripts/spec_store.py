#!/usr/bin/env python3
"""openspec 规划根（store）生命周期工具（单文件、纯标准库、跨平台，无 shell 依赖）。

子命令:
  detect [--json]                                    解析规划根: store / repo / none，附 store 漂移与风险项
  init [--id ID] [--mode worktree|repo] [--yes]      新建 store + 写指针 + 忽略规则
  migrate [--id ID] [--mode worktree|repo] [--yes]   把仓内 openspec/ 迁进 store
  register [--id ID] [--path DIR] [--replace] [--yes]  新 clone / 新机器挂载已有 store
  doctor [--json]                                    自检，退出码即结论（0 无 error / 1 有 error）
  commit --change NAME [--message MSG] [--yes]       只提交 store 里某个 change 目录
  worktrees [--json]                                 核对 spec store 的挂载和锁定状态

规划内容放 store，代码仓只留 openspec/config.yaml 的 store: 指针：多 worktree / 多 agent 并行时
切分支不丢稿、彼此看得见。store 默认是主仓 .spec/<id> 里的 linked worktree（orphan spec 分支），
也可以是独立仓（--mode repo）。写操作默认只出计划，加 --yes 才执行。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

STORE_MARKER = ".openspec-store/store.yaml"
POINTER_REL = "openspec/config.yaml"
SPEC_DIR = ".spec"
DEFAULT_BRANCH = "spec"
LOCK_REASON = "OpenSpec planning store"
IGNORE_LINE = ".spec/"
KEBAB_ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
STORE_SOURCES = ("declared", "global_default", "store")
SEVERITY_RANK = {"error": 0, "warning": 1, "info": 2}
MODE_LABEL = {
    "store": "store（规划内容已脱离代码分支）",
    "repo": "repo（规划内容在代码仓工作树里）",
    "none": "none（还没接 openspec）",
    "other": "other（规划根既不是 store 也不在当前仓库）",
}


class Fail(Exception):
    """可预期的失败：打印后以退出码 2 结束。"""


class Step:
    def __init__(self, desc, run, rollback=None):
        self.desc, self.run, self.rollback = desc, run, rollback


def sh(cmd, cwd=None):
    try:
        proc = subprocess.run(
            [str(part) for part in cmd],
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError as exc:
        raise Fail(f"找不到可执行文件：{cmd[0]}（openspec / git 需要在 PATH 里）") from exc
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def git(*args, cwd=None, allow_fail=False):
    rc, out, err = sh(["git", *args], cwd=cwd)
    if rc and not allow_fail:
        raise Fail(f"git {' '.join(str(a) for a in args)} 失败：{err or out}")
    return rc, out, err


def openspec(*args, cwd=None):
    rc, out, err = sh(["openspec", *args, "--json"], cwd=cwd)
    try:
        data = json.loads(out) if out else {}
    except json.JSONDecodeError as exc:
        raise Fail(f"openspec {' '.join(args)} --json 无法解析：{out or err}") from exc
    return rc, data, err


def require_repo(cwd):
    rc, out, _ = git("rev-parse", "--show-toplevel", cwd=cwd, allow_fail=True)
    if rc or not out:
        raise Fail(f"{cwd} 不是 git 仓库")
    return Path(out).resolve()


def git_common_dir(cwd):
    _, out, _ = git("rev-parse", "--git-common-dir", cwd=cwd)
    path = Path(out)
    return (path if path.is_absolute() else Path(cwd) / path).resolve()


def same_path(left, right):
    return os.path.realpath(left) == os.path.realpath(right)


def is_within(path, base):
    target, root = os.path.realpath(path), os.path.realpath(base)
    try:
        return os.path.commonpath([target, root]) == root
    except ValueError:
        return False


def read_key(path, key):
    """只认顶层单行 `key: value`（store.yaml 的 id、config.yaml 的 store）。"""
    file = Path(path)
    if not file.is_file():
        return None
    pattern = re.compile(rf"^{re.escape(key)}:\s*(.+?)\s*$")
    for line in file.read_text(encoding="utf-8", errors="replace").splitlines():
        match = pattern.match(line)
        if match:
            return match.group(1).strip("'\"")
    return None


def top_level_keys(path):
    file = Path(path)
    if not file.is_file():
        return []
    keys = []
    for line in file.read_text(encoding="utf-8", errors="replace").splitlines():
        match = re.match(r"^([A-Za-z_][\w.-]*):", line)
        if match:
            keys.append(match.group(1))
    return keys


def index_dirty(cwd):
    rc, _, _ = git("diff", "--cached", "--quiet", cwd=cwd, allow_fail=True)
    return rc != 0


def head_sha(cwd):
    _, out, _ = git("rev-parse", "--short", "HEAD", cwd=cwd, allow_fail=True)
    return out or None


def current_branch(cwd):
    _, out, _ = git("rev-parse", "--abbrev-ref", "HEAD", cwd=cwd, allow_fail=True)
    return out or None


def is_ignored(repo, rel):
    rc, _, _ = git("check-ignore", "-q", rel, cwd=repo, allow_fail=True)
    return rc == 0


def git_state(path):
    state = {"branch": None, "upstream": None, "behind": None, "ahead": None, "dirty": None}
    rc, out, _ = git("rev-parse", "--abbrev-ref", "HEAD", cwd=path, allow_fail=True)
    if rc == 0:
        state["branch"] = out
    rc, out, _ = git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}", cwd=path, allow_fail=True)
    if rc == 0:
        state["upstream"] = out
        rc, out, _ = git("rev-list", "--count", "HEAD..@{u}", cwd=path, allow_fail=True)
        if rc == 0:
            state["behind"] = int(out or 0)
        rc, out, _ = git("rev-list", "--count", "@{u}..HEAD", cwd=path, allow_fail=True)
        if rc == 0:
            state["ahead"] = int(out or 0)
    rc, out, _ = git("status", "--porcelain", cwd=path, allow_fail=True)
    if rc == 0:
        state["dirty"] = bool(out)
    return state


def store_list():
    rc, data, err = openspec("store", "list")
    if rc:
        raise Fail(f"openspec store list 失败：{err}")
    return data.get("stores") or []


def worktree_list(cwd):
    # 一起安装时共享 NUL 分隔解析；单独安装 spec-new 仍可管理 store。
    shared = Path(__file__).resolve().parents[2] / "git-finish/scripts"
    if (shared / "git_finish.py").is_file():
        sys.path.insert(0, str(shared))
        try:
            from git_finish import worktree_entries
            return list(worktree_entries(cwd))
        except ValueError as exc:
            raise Fail(str(exc)) from exc
        finally:
            sys.path.pop(0)
    rc, out, _ = git("worktree", "list", "--porcelain", cwd=cwd, allow_fail=True)
    if rc:
        return []
    entries, current = [], {}
    for line in [*out.splitlines(), ""]:
        if not line:
            if current:
                entries.append(current)
                current = {}
            continue
        key, _, value = line.partition(" ")
        if key == "worktree":
            current["path"] = value
        elif key == "branch":
            current["branch"] = value.replace("refs/heads/", "", 1)
        elif key in ("detached", "locked"):
            current[key] = value or True
    return entries


def probe(cwd):
    repo = require_repo(cwd)
    _, ctx, _ = openspec("context", cwd=cwd)
    root = ctx.get("root") or None
    root_path = Path(root["path"]) if root else None
    source = (root or {}).get("source")
    marker = root_path is not None and (root_path / STORE_MARKER).is_file()
    if root and (source in STORE_SOURCES or marker):
        mode = "store"
    elif root and source == "nearest" and is_within(root_path, repo):
        mode = "repo"
    elif root:
        mode = "other"
    else:
        mode = "none"

    registered = store_list()
    store = None
    in_store = False
    if mode == "store":
        in_store = same_path(root_path, repo)
        store = {
            "id": (root or {}).get("store_id") or read_key(root_path / STORE_MARKER, "id"),
            "path": str(root_path),
            "registered": any(same_path(entry["root"], root_path) for entry in registered),
        }
        store.update(git_state(root_path))

    planning = [
        str(item.relative_to(repo))
        for item in (repo / "openspec" / "specs", repo / "openspec" / "changes")
        if item.is_dir()
    ]
    info = {
        "path": str(repo),
        "branch": current_branch(repo),
        "pointer": read_key(repo / POINTER_REL, "store"),
        "pointer_keys": top_level_keys(repo / POINTER_REL),
        "planning_shape": planning,
        "store_ignored": None,
    }
    if store and not in_store and is_within(store["path"], repo):
        info["store_ignored"] = is_ignored(repo, os.path.relpath(store["path"], repo))
    return {
        "mode": mode,
        "in_store": in_store,
        "root": root,
        "store": store,
        "registered_stores": [{"id": entry.get("id"), "root": entry.get("root")} for entry in registered],
        "repo": info,
        "findings": build_findings(mode, source, store, info, in_store, registered),
    }


def build_findings(mode, source, store, info, in_store, registered):
    findings = []

    def add(severity, code, message, fix=None):
        entry = {"severity": severity, "code": code, "message": message}
        if fix:
            entry["fix"] = fix
        findings.append(entry)

    def store_health():
        if store["behind"]:
            add("warning", "store_behind",
                f"store 落后上游 {store['behind']} 个提交：现在读到的是旧规划。",
                f"git -C {store['path']} pull --ff-only")
        if store["dirty"]:
            add("info", "store_dirty", "store 里有未提交改动。", "python3 <脚本> commit --change <name> --yes")
        if not store["registered"]:
            add("info", "store_not_registered",
                "store 目录没在本机注册表里（只有在 store 内部才解析得到）。", "python3 <脚本> register --yes")

    if in_store:
        add("info", "inside_store",
            "当前就在 spec store 工作树里：这里只有规划内容，没有代码。")
        store_health()
        return findings

    if info["pointer"] and info["planning_shape"]:
        add("error", "root_pointer_ignored",
            f"代码仓里还留着规划目录 {', '.join(info['planning_shape'])}：openspec 会忽略 store 指针、退回仓内模式。",
            "删掉这些目录（含空目录），指针才生效")
    if mode == "none":
        if info["pointer"]:
            add("warning", "pointer_store_not_registered",
                f"代码仓指针指向 store {info['pointer']}，但本机没注册它：规划根解析不到。",
                "python3 <脚本> register --yes")
        elif registered:
            ids = ", ".join(str(entry.get("id")) for entry in registered)
            add("warning", "no_root_with_registered_stores",
                f"本机注册了 store（{ids}），但当前目录 / 分支没有指针：规划根解析不到。",
                "把 store: <id> 写进 openspec/config.yaml 并提交（新 clone 用 register --yes）")
        else:
            add("info", "no_openspec_root", "项目还没接 openspec。",
                "要规划内容脱离代码分支：python3 <脚本> init --yes；只要普通仓内 openspec：openspec init")
    elif mode == "repo":
        add("warning", "planning_in_code_repo",
            f"规划内容在代码仓工作树里（{info['path']}）：切分支 / 多 worktree / 多 agent 会丢稿、互相看不见。",
            "python3 <脚本> migrate --yes")
    elif mode == "other":
        add("warning", "root_outside_repo", "规划根既不是 store 也不在当前仓库里。", "确认是不是跑错了目录")

    if mode != "store":
        return findings

    inert = [key for key in info["pointer_keys"] if key != "store"]
    if inert:
        add("warning", "pointer_declarations_inert",
            f"指针仓 openspec/config.yaml 里的 {', '.join(inert)} 不生效，只有 store: 生效。",
            f"把这些键搬到 store 的 openspec/config.yaml：{store['path']}/openspec/config.yaml")
    if info["pointer"] is None and source == "global_default":
        add("info", "pointer_missing_on_branch",
            "当前分支没有 store 指针，靠全局 defaultStore 兜底；换机器 / 换分支会失效。",
            "把 store: <id> 写进 openspec/config.yaml 并提交")
    if info["store_ignored"] is False:
        add("warning", "store_not_ignored",
            "store 目录没被忽略：git add 会把它当嵌套仓库（gitlink）加进去。",
            "init / migrate / register 会自动写忽略规则；手工补就写进 .gitignore 与 .git/info/exclude")
    store_health()
    return findings


def emit(payload, json_mode, lines):
    if json_mode:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for line in lines:
            print(line)


def finding_lines(findings):
    lines = []
    for item in sorted(findings, key=lambda f: SEVERITY_RANK.get(f["severity"], 9)):
        fix = f"　修：{item['fix']}" if item.get("fix") else ""
        lines.append(f"[{item['severity']}] {item['code']}：{item['message']}{fix}")
    return lines


def state_lines(state):
    lines = [f"规划根：{MODE_LABEL[state['mode']]}"]
    store = state["store"]
    if store:
        behind = "?" if store["behind"] is None else store["behind"]
        lines.append(
            f"store：{store['id']} @ {store['path']}（分支 {store['branch']}，落后上游 {behind}，"
            f"未提交改动 {'有' if store['dirty'] else '无'}，注册 {'是' if store['registered'] else '否'}）"
        )
    repo = state["repo"]
    if state["in_store"]:
        lines.append(f"当前工作树：{repo['path']}（分支 {repo['branch']}）—— 就是 store 本身")
    else:
        lines.append(f"代码仓：{repo['path']}（分支 {repo['branch']}，指针 {repo['pointer'] or '无'}）")
    return lines + finding_lines(state["findings"])


def execute(steps, yes, json_mode, safe_prefix=None):
    """打印计划；--yes 才执行。

    safe_prefix 之前的步骤失败才回滚（默认全部可回滚）；越过这条线的步骤失败一律保留现场——
    迁移一旦开始搬文件，回滚 store 会把已迁入的规划内容一起删掉。
    """
    plan = [step.desc for step in steps]
    if not yes:
        emit({"executed": False, "plan": plan}, json_mode,
             ["计划（确认无误后加 --yes 执行）：", *[f"  {i}. {desc}" for i, desc in enumerate(plan, 1)]])
        return
    limit = len(steps) if safe_prefix is None else safe_prefix
    done = []
    for index, step in enumerate(steps):
        try:
            step.run()
        except Fail as exc:
            if index < limit:
                for finished in reversed([item for item in done if item.rollback]):
                    try:
                        finished.rollback()
                    except Fail:
                        pass
                raise Fail(f"{step.desc} —— {exc}（已回滚）") from exc
            raise Fail(f"{step.desc} —— {exc}（未回滚：现场保留，修掉原因后重跑本命令）") from exc
        done.append(step)
    emit({"executed": True, "plan": plan}, json_mode, ["已执行：", *[f"  {i}. {desc}" for i, desc in enumerate(plan, 1)]])


def ignore_line_for(repo, path):
    """仓内 store 的忽略行：默认 .spec/ 整体，其它位置只忽略 store 自己那一层。"""
    rel = Path(os.path.relpath(path, repo))
    if rel.parts and rel.parts[0] == SPEC_DIR:
        return IGNORE_LINE
    return rel.as_posix().rstrip("/") + "/"


def ensure_ignore(repo, cwd, line):
    """双写忽略规则：.gitignore 入库，info/exclude 保护老分支与其它 worktree。"""
    for target in (repo / ".gitignore", git_common_dir(cwd) / "info" / "exclude"):
        lines = target.read_text(encoding="utf-8").splitlines() if target.is_file() else []
        if any(item.strip() in (line, line.rstrip("/")) for item in lines):
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as handle:
            if lines and lines[-1].strip():
                handle.write("\n")
            handle.write(line + "\n")


def commit_repo(repo, paths, message):
    if index_dirty(repo):
        raise Fail("代码仓已有暂存改动，先提交或 git reset，避免混进本次提交")
    usable = []
    for item in paths:
        _, tracked, _ = git("ls-files", "--", item, cwd=repo, allow_fail=True)
        if (repo / item).exists() or tracked:
            usable.append(item)
    if not usable:
        return None
    git("add", "-A", "--", *usable, cwd=repo)
    rc, _, _ = git("diff", "--cached", "--quiet", cwd=repo, allow_fail=True)
    if rc == 0:
        return None
    git("commit", "-m", message, cwd=repo)
    return head_sha(repo)


def store_ready(path, store_id):
    if not (path / STORE_MARKER).is_file() or read_key(path / STORE_MARKER, "id") != store_id:
        return False
    return any(entry.get("id") == store_id and same_path(entry["root"], path) for entry in store_list())


def build_store_steps(repo, store_id, mode, path, branch, remote_url):
    """建 store 并提交骨架；锁定是最后一步，不在迁移开始后回滚。"""
    created = {"worktree": False, "branch": False, "dir": False}

    def cleanup():
        for entry in store_list():
            if entry.get("id") == store_id and same_path(entry["root"], path):
                openspec("store", "unregister", store_id)
        if created["worktree"]:
            git("worktree", "remove", "--force", str(path), cwd=repo, allow_fail=True)
        if created["branch"]:
            git("branch", "-D", branch, cwd=repo, allow_fail=True)
        if created["dir"] and path.is_dir():
            shutil.rmtree(path, ignore_errors=True)

    if mode == "worktree":
        if not head_sha(repo):
            raise Fail("仓库还没有任何提交，先提交一次再建 store worktree")
        rc, _, _ = git("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", cwd=repo, allow_fail=True)
        if rc == 0:
            raise Fail(f"分支 {branch} 已存在；换 --branch，或用 register 挂载已有 spec 分支")
        if path.exists() and any(path.iterdir()):
            raise Fail(f"{path} 已存在且非空")
        setup_args = ["store", "setup", store_id, "--path", str(path), "--no-init-git"]

        def add_worktree():
            git("worktree", "add", "--detach", str(path), cwd=repo)
            created["worktree"] = True

        def orphan():
            git("checkout", "--orphan", branch, cwd=path)
            created["branch"] = True

        def clear():
            git("rm", "-rqf", "--ignore-unmatch", ".", cwd=path)
            leftovers = [item.name for item in path.iterdir() if item.name != ".git"]
            if leftovers:
                raise Fail(f"清空后还剩 {leftovers}，store setup 要求目录里只有 .git")

        def empty_commit():
            git("commit", "--allow-empty", "-m", "chore(spec): init", cwd=path)

        steps = [
            Step(f"git worktree add --detach {path}", add_worktree, cleanup),
            Step(f"git -C {path} checkout --orphan {branch}", orphan),
            Step(f"git -C {path} rm -rf .（清空到只剩 .git）", clear),
            Step(f"git -C {path} commit --allow-empty -m 'chore(spec): init'", empty_commit),
        ]
    else:
        if path.exists() and any(path.iterdir()):
            raise Fail(f"{path} 已存在且非空")
        setup_args = ["store", "setup", store_id, "--path", str(path)]
        if remote_url:
            setup_args += ["--remote", remote_url]
        created["dir"] = not path.exists()
        steps = []

    def setup():
        rc, data, err = openspec(*setup_args, cwd=repo)
        errors = [item for item in data.get("status", []) if item.get("severity") == "error"]
        if rc or errors or not data.get("store"):
            detail = "; ".join(item.get("message", "") for item in errors) or err or f"exit {rc}"
            raise Fail(f"openspec store setup：{detail}")

    def commit_skeleton():
        git("add", "-A", cwd=path)
        rc, _, _ = git("diff", "--cached", "--quiet", cwd=path, allow_fail=True)
        if rc == 0:
            return
        git("commit", "-m", "chore(spec): 初始化 spec store", cwd=path)

    steps += [
        Step(f"openspec {' '.join(setup_args)}", setup, cleanup if mode == "repo" else None),
        Step(f"git -C {path} add -A && commit -m 'chore(spec): 初始化 spec store'", commit_skeleton),
    ]
    if mode == "worktree":
        steps.append(Step(f"git worktree lock --reason '{LOCK_REASON}' {path}",
                          lambda: git("worktree", "lock", "--reason", LOCK_REASON, str(path), cwd=repo)))
    return steps


def pointer_steps(repo, cwd, store_id, path, message, stage_paths=None):
    inside = is_within(path, repo)
    line = ignore_line_for(repo, path) if inside else None

    def write_pointer():
        config = repo / POINTER_REL
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(f"store: {store_id}\n", encoding="utf-8")

    paths = stage_paths or ([POINTER_REL] + ([".gitignore"] if inside else []))
    steps = [Step(f"写指针 {POINTER_REL}（只含 store: {store_id}）", write_pointer)]
    if inside:
        steps.append(Step(f"忽略规则双写：.gitignore 与 .git/info/exclude 追加 {line}",
                          lambda: ensure_ignore(repo, cwd, line)))
    steps.append(Step(f"代码仓提交：{message}", lambda: commit_repo(repo, paths, message)))
    return steps


def resolve_id(raw, repo):
    store_id = raw or to_kebab(repo.name)
    if not KEBAB_ID.match(store_id):
        raise Fail(f"store id {store_id!r} 不合法：只能是小写字母、数字和单个连字符（kebab-case）")
    return store_id


def to_kebab(value):
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", value)
    text = re.sub(r"([A-Z])([A-Z][a-z])", r"\1-\2", text)
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower() or "spec"


def resolve_target(args, repo, store_id):
    if args.path:
        return Path(args.path).expanduser().resolve()
    if args.mode == "worktree":
        return (repo / SPEC_DIR / store_id).resolve()
    return (Path.home() / "openspec" / store_id).resolve()


def plan_moves(src, dst, top=True):
    moves, conflicts = [], []
    for entry in sorted(src.iterdir()):
        if top and entry.name == "config.yaml":
            continue
        target = dst / entry.name
        if not target.exists():
            moves.append((entry, target))
        elif entry.is_dir() and target.is_dir():
            sub_moves, sub_conflicts = plan_moves(entry, target, top=False)
            moves += sub_moves
            conflicts += sub_conflicts
        else:
            conflicts.append(f"{entry} ↔ {target}")
    return moves, conflicts


def prune_empty_dirs(root):
    """自底向上删空目录（保留 root 本身）：残留空目录会让 openspec 把指针当空气。"""
    dirs = sorted((item for item in root.rglob("*") if item.is_dir()),
                  key=lambda item: len(item.parts), reverse=True)
    for item in dirs:
        if not any(item.iterdir()):
            item.rmdir()


def report(cwd, json_mode, extra=None):
    state = probe(cwd)
    payload = {**state, **(extra or {})}
    lines = state_lines(state)
    errors = [item for item in state["findings"] if item["severity"] == "error"]
    emit(payload, json_mode, lines)
    return 1 if errors else 0


def cmd_detect(args, cwd, json_mode):
    return report(cwd, json_mode)


def cmd_init(args, cwd, json_mode):
    repo = require_repo(cwd)
    state = probe(cwd)
    if state["mode"] == "store":
        raise Fail("已经接了 store，不需要 init")
    if state["mode"] == "repo":
        raise Fail("代码仓里已有 openspec 规划内容：用 migrate 迁进 store")
    if (repo / POINTER_REL).exists():
        raise Fail(f"{POINTER_REL} 已存在，先确认里面是什么（或用 migrate）")
    store_id = resolve_id(args.id, repo)
    path = resolve_target(args, repo, store_id)
    if store_ready(path, store_id):
        raise Fail(f"store {store_id} 已就绪（{path}）；要挂到别的仓库用 register")
    if any(entry.get("id") == store_id for entry in store_list()):
        raise Fail(f"store id {store_id} 已在本机注册；换 --id，或先 openspec store unregister {store_id}")
    build = build_store_steps(repo, store_id, args.mode, path, args.branch, args.remote_url)
    steps = build + pointer_steps(repo, cwd, store_id, path, f"chore(spec): 规划根指向 store {store_id}")
    execute(steps, args.yes, json_mode, safe_prefix=len(build))
    if not args.yes:
        return 0
    return report(cwd, json_mode, {"store_id": store_id, "next": "在代码仓根目录跑 openspec init（只装集成，不碰规划）"})


def cmd_migrate(args, cwd, json_mode):
    repo = require_repo(cwd)
    state = probe(cwd)
    if state["mode"] == "none":
        raise Fail("代码仓里没有 openspec 规划内容可迁（先 openspec init，或直接用 init 建 store）")
    if state["mode"] == "other":
        raise Fail("规划根既不是 store 也不在当前仓库里，先确认现场")
    moved = []
    store_build, post = [], []
    if state["mode"] == "store":
        # 上次迁移卡在代码仓侧提交：store 已就绪，这里只补收尾。
        _, pending, _ = git("status", "--porcelain", "--", "openspec", cwd=repo, allow_fail=True)
        if not pending:
            raise Fail("已经在 store 模式，无需迁移")
        store_id = state["store"]["id"]
        path = Path(state["store"]["path"])
    else:
        src = repo / "openspec"
        legacy_config = src / "config.yaml"
        if read_key(legacy_config, "store"):
            raise Fail("仓内 config.yaml 已有 store: 指针，但规划目录还在（指针被忽略）；先手工确认现场")
        if index_dirty(repo):
            raise Fail("代码仓已有暂存改动，先提交或 git reset，避免混进本次提交")
        store_id = resolve_id(args.id, repo)
        path = resolve_target(args, repo, store_id)
        if not store_ready(path, store_id):
            store_build = build_store_steps(repo, store_id, args.mode, path, args.branch, args.remote_url)
        if any(entry.get("id") == store_id and not same_path(entry["root"], path) for entry in store_list()):
            raise Fail(f"store id {store_id} 已注册在别处；换 --id，或先 openspec store unregister {store_id}")

        def move():
            dst = path / "openspec"
            moves, conflicts = plan_moves(src, dst)
            if conflicts:
                raise Fail("store 里已有同名文件，迁移中止（未搬动任何文件）：" + "; ".join(conflicts))
            for source, target in moves:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(source), str(target))
                moved.append(str(source.relative_to(repo)))
            if top_level_keys(legacy_config):
                dst.joinpath("config.yaml").write_text(
                    legacy_config.read_text(encoding="utf-8", errors="replace"), encoding="utf-8")
            prune_empty_dirs(src)

        def commit_store():
            git("add", "-A", cwd=path)
            rc, _, _ = git("diff", "--cached", "--quiet", cwd=path, allow_fail=True)
            if rc == 0:
                return
            git("commit", "-m", "chore(spec): 迁入既有 specs 与 changes", cwd=path)

        post = [
            Step(f"把 openspec/ 下除 config.yaml 外的全部内容搬进 {path}/openspec（逐项合并，同名冲突即中止）", move),
            Step(f"git -C {path} add -A && commit -m 'chore(spec): 迁入既有 specs 与 changes'", commit_store),
        ]

    steps = store_build + post + pointer_steps(
        repo, cwd, store_id, path, f"chore(spec): 规划内容迁入 store {store_id}",
        stage_paths=["openspec", ".gitignore"])
    execute(steps, args.yes, json_mode, safe_prefix=len(store_build))
    if not args.yes:
        return 0
    leftovers = stale_planning(repo, path)
    extra = {"store_id": store_id, "moved": moved, "stale_planning": leftovers}
    code = report(cwd, json_mode, extra)
    if leftovers and not json_mode:
        print("其它分支 / worktree 还带着规划形状（切过去会退回仓内模式，历史不动）：")
        for item in leftovers:
            print(f"  - {item}")
    return code


def stale_planning(repo, store_path):
    """迁移后仍带 openspec/{specs,changes} 的本地分支与 worktree（store 自己的分支与工作树除外）。"""
    store_branch = git_state(store_path)["branch"] if (store_path / STORE_MARKER).is_file() else None
    stale = []
    _, out, _ = git("for-each-ref", "--format=%(refname:short)", "refs/heads", cwd=repo, allow_fail=True)
    for branch in out.split():
        if branch == store_branch:
            continue
        rc, tree, _ = git("ls-tree", "-r", "--name-only", branch, "--", "openspec/specs", "openspec/changes",
                          cwd=repo, allow_fail=True)
        if rc == 0 and tree:
            stale.append(f"分支 {branch}")
    for entry in worktree_list(repo):
        worktree = Path(entry["path"])
        if (worktree / STORE_MARKER).is_file():
            continue
        if any((worktree / "openspec" / name).is_dir() for name in ("specs", "changes")):
            stale.append(f"worktree {worktree}")
    return stale


def cmd_register(args, cwd, json_mode):
    repo = require_repo(cwd)
    registered = store_list()
    if args.path:
        path = Path(args.path).expanduser().resolve()
        if not (path / STORE_MARKER).is_file():
            raise Fail(f"{path} 不是 store（缺 {STORE_MARKER}）")
        store_id = read_key(path / STORE_MARKER, "id")
    else:
        store_id = args.id or read_key(repo / POINTER_REL, "store")
        if not store_id:
            raise Fail("拿不到 store id：传 --id，或让代码仓 openspec/config.yaml 里有 store: 指针")
        path = (repo / SPEC_DIR / store_id).resolve()

    steps = []
    if not (path / STORE_MARKER).is_file():
        if args.path:
            raise Fail(f"{path} 不是 store（缺 {STORE_MARKER}）")
        steps.append(Step(f"git fetch {args.remote} {args.branch}", lambda: fetch(repo, args.remote, args.branch)))
        steps.append(Step(f"git worktree add --lock --reason '{LOCK_REASON}' {path} {args.branch}",
                          lambda: add_worktree(repo, path, args.branch, args.remote)))
    existing = [entry for entry in registered if entry.get("id") == store_id]
    if existing and not same_path(existing[0]["root"], path):
        if not args.replace:
            raise Fail(f"store {store_id} 已注册在 {existing[0]['root']}；确认要换成本地 {path} 就加 --replace")
        steps.append(Step(f"openspec store unregister {store_id}",
                          lambda: openspec("store", "unregister", store_id)))
    steps.append(Step(f"openspec store register {path}", lambda: register_store(path)))
    if is_within(path, repo):
        line = ignore_line_for(repo, path)
        steps.append(Step(f"忽略规则：.gitignore 与 .git/info/exclude 追加 {line}",
                          lambda: ensure_ignore(repo, cwd, line)))
    execute(steps, args.yes, json_mode, safe_prefix=0)
    if not args.yes:
        return 0
    return report(cwd, json_mode, {"store_id": store_id})


def fetch(repo, remote, branch):
    _, out, _ = git("remote", cwd=repo, allow_fail=True)
    if remote in out.split():
        git("fetch", remote, branch, cwd=repo)


def add_worktree(repo, path, branch, remote):
    if path.exists() and any(path.iterdir()):
        raise Fail(f"{path} 已存在且非空")
    rc, _, _ = git("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", cwd=repo, allow_fail=True)
    if rc == 0:
        git("worktree", "add", "--lock", "--reason", LOCK_REASON, str(path), branch, cwd=repo)
        return
    rc, _, _ = git("rev-parse", "--verify", "--quiet", f"refs/remotes/{remote}/{branch}", cwd=repo, allow_fail=True)
    if rc == 0:
        git("worktree", "add", "--lock", "--reason", LOCK_REASON,
            "-b", branch, str(path), f"{remote}/{branch}", cwd=repo)
        return
    raise Fail(f"既没有本地分支 {branch}，也没有 {remote}/{branch}：先确认 spec 分支已经推送")


def register_store(path):
    rc, data, err = openspec("store", "register", str(path), "--yes")
    errors = [item for item in data.get("status", []) if item.get("severity") == "error"]
    if rc or errors or not data.get("store"):
        detail = "; ".join(item.get("message", "") for item in errors) or err or f"exit {rc}"
        raise Fail(f"openspec store register：{detail}")


def cmd_doctor(args, cwd, json_mode):
    state = probe(cwd)
    findings = list(state["findings"])
    seen = {(item["code"], item["message"]) for item in findings}

    def absorb(entries, prefix=""):
        for entry in entries or []:
            code = entry.get("code", "diagnostic")
            message = f"{prefix}{entry.get('message', '')}"
            if (code, message) in seen:
                continue
            seen.add((code, message))
            item = {"severity": entry.get("severity", "info"), "code": code, "message": message}
            if entry.get("fix"):
                item["fix"] = entry["fix"]
            findings.append(item)

    try:
        _, data, _ = openspec("store", "doctor")
        absorb(data.get("status"))
        for store in data.get("stores", []):
            absorb(store.get("status"), f"store {store.get('id')}：")
    except Fail:
        pass
    try:
        _, data, _ = openspec("doctor")
        absorb(data.get("status"))
        absorb((data.get("root") or {}).get("status"))
        absorb((data.get("store") or {}).get("status"))
    except Fail:
        pass

    state["findings"] = findings
    errors = [item for item in findings if item["severity"] == "error"]
    emit(state, json_mode, state_lines(state))
    return 1 if errors else 0


def cmd_commit(args, cwd, json_mode):
    state = probe(cwd)
    if state["mode"] != "store":
        raise Fail(f"当前规划根不是 store（mode={state['mode']}），没有 store 侧提交可做")
    store = Path(state["store"]["path"])
    rel = f"openspec/changes/{args.change}"
    if not (store / rel).is_dir():
        raise Fail(f"store 里没有 {rel}")
    message = args.message or f"chore(spec): 更新 {args.change} 规划"
    _, pending, _ = git("status", "--porcelain", "--", rel, cwd=store, allow_fail=True)
    if not pending:
        emit({"committed": False, "store": str(store), "change": args.change}, json_mode,
             [f"{rel} 没有改动，无需提交"])
        return 0

    def commit():
        if index_dirty(store):
            raise Fail("store 已有暂存改动，先提交或 git reset（别把别的 agent 的半成品一起提交）")
        git("add", "--", rel, cwd=store)
        rc, _, _ = git("diff", "--cached", "--quiet", cwd=store, allow_fail=True)
        if rc == 0:
            raise Fail(f"{rel} 没有改动，无需提交")
        git("commit", "-m", message, cwd=store)

    execute([Step(f"git -C {store} add {rel} && commit -m '{message}'", commit)], args.yes, json_mode)
    if not args.yes:
        return 0
    payload = {"committed": True, "store": str(store), "change": args.change,
               "commit": head_sha(store), "message": message}
    emit(payload, json_mode, [f"store 侧已提交 {payload['commit']}：{message}", f"store：{store}"])
    return 0


def cmd_worktrees(args, cwd, json_mode):
    repo = require_repo(cwd)
    registered = {os.path.realpath(entry["root"]): entry.get("id") for entry in store_list()}
    entries, seen = [], set()
    for item in worktree_list(repo):
        path = Path(item["path"])
        real = os.path.realpath(path)
        store_id = read_key(path / STORE_MARKER, "id") or registered.get(real)
        if store_id is None:
            continue
        seen.add(real)
        entries.append({"path": str(path), "branch": item.get("branch"), "store_id": store_id,
                        "registered": real in registered, "worktree": True, "locked": "locked" in item})
    for real, store_id in registered.items():
        if real not in seen:
            entries.append({"path": real, "branch": None, "store_id": store_id,
                            "registered": True, "worktree": False})
    lines = [f"{entry['path']}（store {entry['store_id']}，分支 {entry['branch'] or '—'}，"
             f"锁定 {entry.get('locked', '—')}）" for entry in entries]
    emit({"stores": entries}, json_mode, lines or ["没有 spec store worktree"])
    return 0


def add_common(parser):
    parser.add_argument("--dir", default=argparse.SUPPRESS, help="在哪个目录执行（默认当前目录）")
    parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="输出 JSON")


def add_target(parser):
    parser.add_argument("--id", help="store id（kebab-case；默认取仓库名）")
    parser.add_argument("--mode", choices=("worktree", "repo"), default="worktree",
                        help="worktree=主仓 .spec/<id> 里的 spec 分支 worktree（默认）；repo=独立仓")
    parser.add_argument("--path", help="store 目录（默认 worktree: <repo>/.spec/<id>；repo: ~/openspec/<id>）")
    parser.add_argument("--branch", default=DEFAULT_BRANCH, help=f"spec 分支名（默认 {DEFAULT_BRANCH}）")
    parser.add_argument("--remote-url", help="repo 模式记进 store.yaml 的 canonical 远端")


def build_parser():
    parser = argparse.ArgumentParser(prog="spec_store.py", description="openspec 规划根（store）生命周期工具")
    parser.add_argument("--dir", default=".", help="在哪个目录执行（默认当前目录）")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    sub = parser.add_subparsers(dest="command", required=True)

    detect = sub.add_parser("detect", help="解析规划根: store / repo / none，附风险项")
    add_common(detect)

    init = sub.add_parser("init", help="新建 store + 写指针 + 忽略规则")
    add_common(init)
    add_target(init)
    init.add_argument("--yes", action="store_true", help="执行（默认只出计划）")

    migrate = sub.add_parser("migrate", help="把仓内 openspec/ 迁进 store")
    add_common(migrate)
    add_target(migrate)
    migrate.add_argument("--yes", action="store_true", help="执行（默认只出计划）")

    register = sub.add_parser("register", help="新 clone / 新机器挂载已有 store")
    add_common(register)
    register.add_argument("--id", help="store id（默认取代码仓 openspec/config.yaml 的 store: 指针）")
    register.add_argument("--path", help="已有 store 目录（给了就不再建 worktree）")
    register.add_argument("--branch", default=DEFAULT_BRANCH, help=f"spec 分支名（默认 {DEFAULT_BRANCH}）")
    register.add_argument("--remote", default="origin", help="远端名（默认 origin）")
    register.add_argument("--replace", action="store_true", help="本机已注册在别处时，先注销再注册")
    register.add_argument("--yes", action="store_true", help="执行（默认只出计划）")

    doctor = sub.add_parser("doctor", help="自检，退出码即结论（0 无 error / 1 有 error）")
    add_common(doctor)

    commit = sub.add_parser("commit", help="只提交 store 里某个 change 目录")
    add_common(commit)
    commit.add_argument("--change", required=True, help="change 目录名")
    commit.add_argument("--message", help="提交信息（默认 chore(spec): 更新 <change> 规划）")
    commit.add_argument("--yes", action="store_true", help="执行（默认只出计划）")

    worktrees = sub.add_parser("worktrees", help="核对 spec store 的挂载和锁定状态")
    add_common(worktrees)
    return parser


HANDLERS = {
    "detect": cmd_detect,
    "init": cmd_init,
    "migrate": cmd_migrate,
    "register": cmd_register,
    "doctor": cmd_doctor,
    "commit": cmd_commit,
    "worktrees": cmd_worktrees,
}


def main(argv=None):
    args = build_parser().parse_args(argv)
    cwd = Path(getattr(args, "dir", ".") or ".").expanduser().resolve()
    if not cwd.is_dir():
        print(f"错误：目录不存在 {cwd}", file=sys.stderr)
        return 2
    json_mode = bool(getattr(args, "json", False))
    try:
        return HANDLERS[args.command](args, cwd, json_mode)
    except Fail as exc:
        if json_mode:
            print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2))
        else:
            print(f"错误：{exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        message = f"文件系统操作失败：{exc}"
        if json_mode:
            print(json.dumps({"error": message}, ensure_ascii=False, indent=2))
        else:
            print(f"错误：{message}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
