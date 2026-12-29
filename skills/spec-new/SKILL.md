---
name: spec-new
description: "新 spec change 立项（仅显式调用）：/spec-new 或点名调用，仅提到新需求 / 提案 / openspec 不自动触发。围绕主题用 grill-me 持续拷问直到完全理解需求，再按项目既有模板（或 openspec-propose 流程）落地实现所需规划工件；只规划不实现，实现交给 spec-go。"
metadata:
  author: "cupen <xcupen@gmail.com>"
  version: "0.4.0"
---

# 新 spec change 立项（spec-new）

目标：把一个新需求从一句话想法带到可执行的 spec change——先顺着主题持续拷问直到需求完全理解，再按项目既有模板/schema（有 openspec 时走 openspec-propose 流程）生成实现所需工件。只规划不实现：实现与验收是 spec-go 的活。

规划根：沿用用户指定或项目现有约定，不自动创建、迁移或同步 store。项目使用 OpenSpec 时用 `python3 <本技能目录>/scripts/spec_store.py detect --json` 核对 `mode` 与 `root.path`，配置冲突或声明的 store 无法解析时停下，不回退到仓内写入。无 CLI 时按已明确的规划目录和项目模板写工件。

`spec_store.py` 是按需手动调用的工具。`init`、`migrate`、`register` 默认只预览，加 `--yes` 才执行。新建的 linked worktree 会加 Git 锁；既有路径和独立仓不会自动加锁。用 `worktrees --json` 查看挂载与锁定状态。锁不禁止直接 Git 提交，仍须核对改动归属。

## 0. 定主题

入参带了主题或一句话描述 → 记下直接进第 1 步。没带 → 开放式问用户「想做什么变更？描述要构建或修复的东西」。此刻不建 change 目录、不定名——名字等拷问完从共识里提炼。

## 1. 拷问（grill-me）

加载 grill-me 技能（会话中可发现时），把对话连同主题交给它，由 grilling 引擎按设计树逐题追问，并把本技能的完成标准带进去；不可发现则提示用户用 skills-install 的 grill-me 预设装整组（入口壳依赖 grilling 引擎，裸装是坏的），用户不想装就按简化规则内联执行：

- 把需求映射成设计树，按依赖顺序每次只问一个当前可答的问题，附推荐答案，停下等用户回答再进下一题。
- 查事实是自己的活：代码库、规划根下的既有 `specs/` 与相关 change 自己读，不问用户；**决策才是用户的**，摆上待拍板。
- 没有仍会实质影响范围、外部行为、兼容性、方案或验收的未决问题，且用户确认共识，拷问才结束；次要细节记录为假设，不为穷尽所有细节继续追问。

理解完成的验收线：**不编造任何重要事实**就能填满当前 schema 要求的工件——proposal 的 why/what、必要时的 design 关键决策、要求 specs 时的需求与场景、tasks 的步骤。无行为变化的 change 经用户确认可跳过 specs（项目使用 openspec 时声明 `skip_specs`）；已有 change 按其元数据处理，不得为凑齐工件编造需求。够不着这条线就继续追问。

本阶段只谈不写：不建目录、不写文件、不动代码。

拷问收束时在对话里产出**需求共识摘要**（不落盘），请用户确认：已敲定决策（含被否掉的备选及否因）、范围边界、验收要点、留作合理假设的次要细节。确认后才建 change。

## 2. 落地工件

有 `openspec` CLI 且会话可发现 openspec-propose 技能时，加载它并把共识摘要作为完整输入交给它，说明其自带的「澄清重大歧义」步骤已由拷问满足、剩余次要细节按该技能规则记为假设；不可发现则按 CLI 等价执行。默认使用项目配置的 schema，仅用户明确指定时才传 `--schema`。创建前检查同名 change；已存在则请用户选择换名或改用 continue 流程，不覆盖其工件。

有 CLI 时：

```bash
openspec new change "<name>"                              # kebab-case 名，从共识提炼（如 add-user-auth）
openspec status --change "<name>" --json                  # 拿 applyRequires 与各工件 requires 依赖序
openspec instructions <artifact> --change "<name>" --json # 逐工件取生成约束、模板与输出路径
```

按命令返回的 `resolvedOutputPath` 写。无 CLI 时，直接在规划根下建 `<name>/`，按项目既有模板写 `proposal.md`、`design.md`（如需）、`specs/<capability>/spec.md`（如需）、`tasks.md`；没有模板就按共识摘要写清 why/what、关键决策、需求与场景、实现步骤。

按依赖序逐个工件：有 CLI 时以 `instruction`、`context`、`rules` 为生成约束（后两者来自项目配置，不得复制进工件），按 `template` 写到 `resolvedOutputPath`；instruction 指定交给特定技能/命令生成的，照办。每写完一个确认文件存在，重读盘上的已完成依赖工件并重跑 status。使用 openspec 时，无行为变化的 change 只在用户明确决定时于 `.openspec.yaml` 声明 `skip_specs: true`；`status` 为 `skipped` 或 instructions 返回 `skipped`/`warning` 的工件不得创建。

使用 openspec 时，继续到 `applyRequires` 及其 `requires` 传递闭包中的每个工件均已生成、被 `skipped` 或按 instruction 条件跳过；`status` 只表示文件是否存在，不能用单个 `done` 替代依赖闭包检查。条件性工件（如 design）只在 instruction 声明可跳过时跳过并告知用户；仅因条件依赖被跳过而 blocked 的后续工件照常生成。

共识摘要分发去向：why/what → proposal；关键决策与被否备选 → design（若需要）；需求与场景 → specs 增量（若要求）；实现步骤 → tasks。

planning boundary：只写本次 change 的规划工件，不碰项目代码与既有规范——哪怕需求里说「顺手实现了」，也留给下一步。

## 3. 收口

校验前对照共识摘要，确认范围、关键决策与验收要点无遗漏或漂移；项目使用 openspec 时运行：

```bash
openspec status --change "<name>"                          # 确认工件齐全
openspec validate "<name>" --type change --no-interactive # 结构校验，红了按提示修工件
```

没有 openspec 时按项目自身约定校验（至少确认工件齐全、任务可执行）。

校验通过后，只有当前代码工作树内的普通规划目录才提交本次 change（scope 写 `spec`，不 `add -A`）。store（包括挂在代码仓目录下的 linked worktree）和外部规划目录由用户自行管理提交，不按路径前缀判断归属。

总结报告：change 名与规划根路径、工件清单及条件跳过项、从拷问带出的关键决策、记录在案的假设。收尾提示：工件可供评审，要实现走 `/spec-go`（或项目内的 openspec-apply-change）。
