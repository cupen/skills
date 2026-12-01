---
name: git-finish
description: "Explicit invocation ONLY: /git-finish or ask by name; never auto-trigger on 收尾 / 收工 / wrap up alone. Git 收尾: conventional commits, rebase onto latest main then merge --no-ff into main（保留分支历史）, re-verify, push, summarize."
metadata:
  author: "cupen <xcupen@gmail.com>"
  version: "0.4.0"
---

# Git 工作目录收尾（git-finish）

目标：会话结束时把工作区整理成**已提交、已验收、已集成（rebase + `--no-ff` merge）、已推送**的状态，以简短总结收束。调用本 skill 即视为对提交与推送的显式授权（覆盖默认保守 git 策略），但仅限本次摸清的工作。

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

## 1. 提交已完成的工作

- 浏览 `git diff` 与未跟踪文件，确认改动归属。构建产物、依赖目录、秘密文件（.env、密钥、凭据）**不提交**；与本会话无关的陌生改动单独成提交、总结中标注，不混装。"陌生"的判断靠证据不靠记忆——`git log --since='3 days ago' --name-only` 看近期提交涉及哪些文件，对改动自己完全没印象、且不属于本次任务的才单独处理。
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

目标：把工作重放到最新 main 之上。工作在 main 上，rebase 完即集成完毕；在 feature 分支上，rebase 后先验收（第 3 步）再 `--no-ff` 合入 main（第 4 步）——merge commit 把分支工作作为完整单元留在 main 历史，分出点与合入点一目了然，review 与回滚都以分支为单位。

**工作在 main 上**：

```bash
git fetch origin
git rebase --rebase-merges origin/main   # 带 --rebase-merges：main 上可能有未推送的 merge commit（上次收尾没推出去），裸 rebase 会把它们压平
```

rebase 完 → 集成结束，直接进入第 3 步验收。

**工作在分支或 worktree**：先把本地 main 对齐远端（在检出 main 的 worktree 执行）——

```bash
git fetch origin
git log --oneline main..origin/main   # 远端领先本地 main 的提交（应为空）
```

非空 → `git pull --ff-only`；快进被拒说明本地 main 也领先且已分叉，改 `git pull --rebase=merges`（同样保留 merge commit；主 worktree 有未提交改动时加 `--autostash`）。反过来 `origin/main..main` 非空只是本地 main 领先（上次收尾没推出去），不用处理，合完一起推。

回到分支，重放到本地 main 之上（此时已与远端对齐或领先远端；无远端同理）：

```bash
git rebase main   # 分支自身的 merge 顺带压平——合入 main 后才是单个完整单元
```

分支名含糊时（`tmp`、`WIP` 之类）先 `git branch -m <type>/<简短描述>` 再合——merge commit 会引用分支名，留一个能看懂的名字。

- 解冲突警惕上游**语义漂移**：上游可能新增枚举变体、改签名、重构你的模块。标记机械合过 ≠ 语义正确——把改动重放到上游新结构上，补齐新增 case。
- rebase 改写提交哈希，推送过的分支会与远端分叉；本流程只推集成分支（第 4 步），不受影响。要推工作分支须用户明确同意 `--force-with-lease`。
- rebase 出问题 `git rebase --abort` 回起点重来，不硬撑。

## 3. 测试验收

rebase 后、合入 main 前**必须重新验收**——rebase 前的绿不代表 rebase 后的绿，上游语义变化可能静默破坏行为。在分支顶点上验：分支已重放到 main 之上，`--no-ff` 合入后 main 的 tree 与分支顶点完全一致，分支绿即合入后绿；红着合入则修复提交只能落在 main 上、merge 之外，破坏分支这个完整单元。

- 跑第 0 步确定的门禁（Rust：`cargo check --all-targets` 预检 → `cargo build` → `cargo test`；Node：`pnpm build` → `pnpm test`；无门禁时至少构建通过）。先快速编译暴露错，再跑测试，省得一次 test 全重来。
- 失败 → 修复补提交（留在分支上，随分支一起合入），回第 2 步看是否需再 rebase，然后重新验收。
- 无法修复 → **停下**报告卡点，不合入、不推送；带红测试推送比不推送更糟。
- 门禁在分支 worktree 里**跑不起来**（环境原因：依赖没装、工具链缺失；不是代码编译失败——编译失败就是红，按上两条处理）→ 先按第 4 步合入，到主 worktree 验收。此时红了不在 main 上补提交：主 worktree `git reset --keep ORIG_HEAD` 撤掉这次未推送的合并，回分支修复后重走。

## 4. 合入 main 并推送

**工作在 main 上** → 无需合入，验收通过直接推送。

**工作在分支或 worktree** → 到检出 main 的 worktree，先确认 main 自 rebase 后没再动：

```bash
git merge-base --is-ancestor main <branch> && echo ok   # 分支包含 main = 合并结果就是验收过的分支顶点
```

非 ok → main 又前进了（另一会话、另一终端），回第 2 步重新 rebase、验收，不在旧基线上合并。ok 则执行

```bash
git merge --no-ff <branch>
```

- merge 信息用 git 默认生成内容（`Merge branch '<branch>'`），原样保留，不另行拟写或修改。
- 仓库明确约定线性历史（CI 强制 fast-forward / squash）或用户点名时，才改用 `git merge --ff-only`。

然后在 main 所在 worktree 推送：

```bash
git push origin main
```

- 被拒（non-fast-forward）→ `git pull --rebase=merges` 后重试一次（带 `--rebase-merges`：裸 rebase 会把 main 上的 merge commit 压平）；再失败停下报告。
- **不 force-push**，除非用户明说。
- 只推集成分支（main），不顺手推无关分支。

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
