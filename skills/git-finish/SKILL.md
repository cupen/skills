---
name: git-finish
description: "Explicit invocation ONLY: /git-finish or ask by name; never auto-trigger on 收尾 / 收工 / wrap up alone. Git 收尾: conventional commits, rebase onto latest main then merge --no-ff into main（保留分支历史）, re-verify, push, summarize."
metadata:
  author: "cupen <xcupen@gmail.com>"
  version: "0.6.0"
---

# Git 工作目录收尾（git-finish）

目标：把本次工作提交、验收、集成（rebase + `--no-ff` merge）、推送并总结。显式调用仅授权处理本次确认归属的工作。调用方要求只合入时绝不推送。

统一用 `python3 <本技能目录>/scripts/git_finish.py`（下称 `F`）。非默认分支或远端，在子命令前加 `--main <分支> --remote <远端>`。脚本输出 JSON，失败停下检查；凭据和日志写在 Git 公共目录 `git-finish/`，不入库。`--expected` 一律填**操作前已核对的完整提交 SHA**。`--check '单条命令'` 可重复，按 argv 顺序运行，不解释 shell 管道；复杂门禁调用仓库脚本。

**批次交接模式**（仅明确交接时使用）：

- 批次开始：在干净主线 `F sync`，记下 `remote`（推送起点）、`head` 与 `outgoing`。主线不干净可以延后到首次合入前。不重写已记录的合入，不自动处理分叉；未归属的待推提交请用户处理。
- 每个分支：在其工作树只提交交接范围，执行第 3 步 `integrate`，用局部门禁（L1），**不加 `--final`、不推送**。按顺序返回每个 `merged` SHA。批内不反复同步远端。
- 最终交接：主线不做第 1 步、不重写基线；只跑第 3 步 `verify`（L2）和第 4 步限定范围的 `publish`。无远端只验收。失败交回编排者，不能降级到无范围的独立收尾。

## 0. 摸清现场

```bash
git status --short                          # 改动与未跟踪文件
git branch --show-current                   # 当前分支
git log --oneline -5                        # 最近提交（提交风格）
git rev-parse --git-dir --git-common-dir    # 两者不同 = 在 worktree 里
git symbolic-ref --short refs/remotes/origin/HEAD   # 远端主分支（origin/main），本地瞬时；报错再退回 git remote show origin（走网络）
```

- 看仓库的 AGENTS.md / CLAUDE.md / README / CI 配置，确认**提交信息规范**（conventional commits、语言）与**验证命令**（第 3 步门禁）。
- worktree 中 main 通常由主 worktree 持有，合入 main 须在检出 main 的 worktree 执行（`git worktree list` 确认）。
- 远端名与主分支名下文统称 `origin` / `main`，实际不同时按第 0 步结果替换。没有远端（`git remote` 为空）→ 第 2 步不 fetch、以本地 main 为基线，第 4 步跳过推送，总结里注明未推送。
- 当前或目标工作树已锁定、存在未完成操作、待合入分支与主线无共同祖先时停下。Git 锁本身不阻止提交或 rebase，本流程主动尊重锁，不绕过或自动解锁。

## 1. 提交已完成的工作

- 核对已暂存、未暂存与未跟踪文件，只按路径提交确认归属的改动。构建产物、依赖目录、秘密文件、用户原有和其他会话的改动**不提交**。暂存区归属不明或同文件改动难分则先停；不自动 stash、清理或顺手另提交。
- 空暂存区用 `F commit --expected <当前 SHA> --message '<提交信息>' --path '<仓库相对文件名>'`，每个文件重复一次 `--path`，重命名列新旧路径。已有暂存项时不自动改写暂存区，确认全属本次且范围准确后才可按已暂存内容提交。
- 按逻辑层拆分 conventional commits（语言随仓库风格），通常 1–4 个：后端、内核/服务、前端、文档各成一体。拆分便于 review 与回滚，但不为拆而拆。
- 提交信息**默认只有主题行**：`<type>(<scope>): <一句话概括>`，scope 只写最简模块名（见 git-commit-style skill），主题行不超过 20 字，不说细节，越少越好。内容实在太多才加正文：主题行后空一行，第三行起编号列表——

  ```text
  refactor(config): 统一配置加载

  1. 废弃直读 os.environ，统一走 config 模块
  2. 修复启动时重复读取 .env
  ```

  列表只笼统概述，只说重要的 3～5 件事，不陷细节；有重要说明时次要问题省略。
- 没有改动 → 直接跳到第 2 步。

## 2. 同步基线（rebase 到最新 main）

独立收尾在检出主线的工作树运行 `F sync`。无远端则只用本地主线。远端领先会快进；分叉时先核对本地未推提交，只有确认全部属于本次独立收尾才能用 `F sync --allow-rewrite`（`rebase --rebase-merges`）。保留返回的 `remote` SHA，核对 `outgoing` 范围。分支名含糊时先改为有意义的分支名。

## 3. 测试验收

按工作位置二选一：

- **分支工作树**：`F integrate --expected <分支顶点> --check '<构建>' --check '<测试>' --final`。脚本在干净分支 rebase 到干净的本地主线，验收后复核两端顶点，再 `merge --no-ff`（保留 Git 默认消息），核对父提交和 tree。仓库明确要求线性历史或用户指定时加 `--ff-only`。独立收尾的 `--final` 表示运行的是完整门禁，复用等价的合入结果；批次交接时省略。
- **主线工作树**：`F verify --expected <主线顶点> --check '<构建>' --check '<测试>'`。只验当前已集成的干净主线，不再合入。

- 跑第 0 步确定的门禁（Rust：`cargo check --all-targets` 预检 → `cargo build` → `cargo test`；Node：`pnpm build` → `pnpm test`；无门禁时至少构建通过）。先快速编译暴露错，再跑测试，省得一次 test 全重来。
- 冲突时核对上游语义变更，解决并继续 rebase；无法裁决则保留现场报告。门禁红或环境不可用均不合入。只修复本次变更，补提交后重新验收；两轮仍失败停下。已发生合入但后置核对失败时先查历史，不能盲重试。

## 4. 推送已验收主线

只在主线工作树运行 `F publish --expected <验收后的主线 SHA> --base <sync 返回的 remote SHA>`，必须指定范围。独立收尾先核对整个待推范围，再加 `--standalone`。批次交接**必须**为每个待推合入追加一次 `--include <merged SHA>`（含修复），脚本反查合入链，有遗漏或夹带则拒绝。只推确切的主线提交，不强推、不推其他分支。没有待推提交就跳过；推送成功但本地凭据丢失时，用原始起点与完整清单重试，远端已是目标提交则只补登记。

远端前进或推送被拒：独立收尾可重新同步、重新完整验收后重试一次；交接模式停下报告，不改写批次凭据。

## 5. 总结

简练、按重要性排列、结论先行，工作 3–5 条，如实记录边界：

```text
收尾完成，已推送 main（3 commits abc123..def456；或 merge: feat/xxx → main）。
- <最重要的工作，一句话>
- <次重要的工作>
- <再其次>
- 验证：<门禁结果；什么没验到，为什么>
- 遗留：<已知问题 / 后续建议，没有则不写>
```

括号里的 commit 范围写清两件事：**几个提交** 和 **哈希范围**（第一个新提交前一位 `abc1234` 到 `HEAD`）。合入分支的就写 `merge: <branch> → main`。

边界如实记：哪些只被测试覆盖、哪些要真实环境才能验证、哪些是当场拍的——下一会话或下一个人靠这段接手。
