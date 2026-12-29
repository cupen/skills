---
name: spec-go
description: "Explicit invocation ONLY: /spec-go 或点名要求执行。按 OpenSpec 规划编排 change，支持仓内与独立 store、独立 worktree、接力和中断恢复。由 git-finish 分批合入、最终验收后推送，不自动归档。"
metadata:
  author: "cupen <xcupen@gmail.com>"
  version: "0.13.0"
---

# Spec change 执行编排

主 agent 读规格、定路线、调度、验收和裁决；subagent 实现、独立审查、补测与返修。仅执行用户指定或路线确认的 change。显式执行授权沿 git-finish 提交和推送**本次代码**，不含无关改动、store 管理或归档。讨论、评审本技能不算执行授权。

前提：Git、Python 3.10+、OpenSpec CLI、同一技能根下的 spec-new（复用 `scripts/spec_store.py`）和 git-finish。下文 `S` 代表 `python3 <本技能目录>/scripts/spec_go.py`，从**检出主线的代码工作树**调用；主线非 main 时在子命令前加 `--main <分支>`。所有 Git 同步、rebase、验收合入和推送均调用 **git-finish 的批次交接模式**，不在这里另写一套。

## 0. 识别规划根与恢复现场

运行 `S inspect`（指定单项时 `S inspect <name>`），按输出中的 `mode`、`folder` 和 `worktree` 使用绝对路径。仓内规划与独立 store 平等支持：

- `repo`：规划工件须已在主线提交；实现和勾选都在 change worktree，合入后才回到主线。
- `store`：代码在 worktree，规划在已配置的 store；只更新本 change 的任务。缺省留给用户管理 store 的提交、同步与推送；用户明确要求代提交时，先确认该目录改动归属，再串行执行 `python3 <技能根>/spec-new/scripts/spec_store.py commit --change <name> --yes`。不替用户选择、创建、迁移或切换 store。
- 配置冲突、找不到规划根、store 落后、从 store 本身启动、工具缺失时停下报告；需要诊断时用 `spec_store.py detect --json`。不猜路径、不同步 store。发现用户正在修改同一工件先确认归属。
- 其他工具需要规格时，直接传解析后的规格目录（如 `testall.py probe --specs <规划根>/openspec/specs`）。只把代码工作树和确认过的提交范围交给 git-finish。

`inspect` 联合 tasks、工作树、分支和 git-finish 合入凭据判断状态。**全勾不是交付证据**。记录、日志位于 Git 公共目录下的 `spec-go/`、`git-finish/`，不提交；换机器、历史重写或记录缺失时不要补造凭据。

| 状态 | 下一步 |
|---|---|
| `TODO` | 按路线新建工作树；部分已勾项须先核实已有实现 |
| `RUNNING` / `IMPLEMENTED` | 确认没有其他会话在写，原地续做 / 继续验收和合入；不能跳过 review |
| `MERGED` | 不重复实现；检查延期 GUI、遗留失败、最终验收和待推范围 |
| `READY_TO_ARCHIVE` | 只列入候选清单，核对推送状态，不自动归档 |
| `UNCONFIRMED` / `BLOCKED` | 全勾但无凭据，或现场冲突；核查历史、工作树与日志，不能自动重做、归档或强制占用 |

`verified` / `published` 是当前主线 SHA 的本地记录，不是远端实时状态。恢复时对照 git-finish `sync` 输出和各项 `merges`；已推但没登记完成的只补核验，已验未推的继续限定范围推送。原门禁命令、环境或验收对象不一致则重验。

## 1. 通读与预摘

按需用 `openspec status --change "<name>" --json` 核对工件。主 agent 完整通读每个待执行 change 的 proposal、design、specs（按 schema 实际工件），核对 tasks 覆盖、现有规范、代码现状与冲突。每项预摘 ≤25 行，跨派发、验收、review 和接力复用；长输出落盘，只回看失败段。

```text
意图｜capability 集合
需求清单：Requirement 标题 + 一句概括；过长则列标题与原文位置
依赖与冲突：前置 change、既有规范、共享写入点
关键路径｜建议 L1 命令与 scope｜实现风险
```

按显式依赖、同一 capability 的先后关系、模型/存储 → 服务/API → UI/CLI 的语义关系排序。有环或规格矛盾请用户裁决。只有已交付项时报告并结束。

## 2. 路线与确认门

先交付纯文本路线表：批次、进度与恢复点、依赖、capability 交集、强耦合理由、分支、批内合入顺序、主线脏改动、风险和门禁。用户说“直接开始”可跳过等待确认，仍须先交表。

- 档位 1（默认串行）/ 2 / 3 表示最多在飞数。两两无依赖、capability 无交集、无高风险共享写入点才可同批并行。特别检查迁移序号、生成物、公共配置和注册入口；普通可独立追加项不必强制串行。给出可并行数（上限 3）和建议档位，未明确选择按 1。
- 从仓库 AGENTS、README、CI 推断门禁。L1 是受影响包的构建和单测，scope 不明时不强行收窄；L2 是最终主线全量构建、测试与仓库定义的 e2e。记录实际命令、scope、环境与日志。相同验收对象和门禁已有有效结果时不重复跑；git-finish 的合入前检查不可省。
- 确认后交 git-finish 同步一次主线，若规划或依赖变了先更新路线。主线脏时可以先开发，首次合入前必须干净并完成同步；不自动提交、stash 或清理。分叉或待推范围不明时停下。

## 3. 每项执行

`S prepare <name>` 新建或复用已登记的 `spec-go/<name>`，只向执行者提供返回的路径。串行时上一项合入后再建下一项；并行时同批独立执行 3a–3c，**3d 始终串行**。长 change 按自然边界拆 2–3 棒，同工作树接力；每棒自跑 L1，主 agent 检查进度、不重复验收。必要时在 tasks.md 写临时接力备注。

### 3a. 实现

```text
在 <worktree> 实现 <name>，规划目录 <folder>，任务与规格都从这里读取。
预摘：<预摘及前置落地偏差>。先读 tasks.md 和相关 specs；proposal/design 按需回读。
只改本项，实现并勾选实现任务、补单测。集成/e2e 留给 3c；混合任务先完成实现，
不勾选并注明「实现已完成，集成/e2e 待 3c」。不提交代码或规划，不动其它 change。
核对实际影响，跑 L1 <命令与 scope>，日志写 <log_dir>。正常结束 ≤10 行报告：
状态｜实际命令与覆盖｜集成面和实现风险｜偏差｜日志。规格冲突、缺信息或需接力才提前返回。
```

### 3b. 验收与分流

运行 `S inspect <name>`，看 `tasks.pending`、`tasks.gui` 和 `files`（含分支已提交、暂存、未暂存和未跟踪文件）。核对任务与 L1 覆盖，只在不足或代码变化时补跑。独立判断两个问题：

1. 有集成面吗？API/CLI/UI、公共导出、存储、迁移、配置格式、跨边界场景、非平凡集成/e2e 任一命中即有。单条 smoke 可自行核验并勾选。
2. 实现高风险吗？例如金额舍入、权限判定、并发、复杂状态机、缓存失效或核心算法变化。

任一为是走 3c；均否时主 agent 抽查 1–2 条关键需求对应的代码和测试。验收失败交原执行 agent 定点返修，原验收者复验；不能恢复才新派并补上下文。每项最多两轮，仍失败硬停该项及依赖；无依赖项可继续本地合入。报告在飞、已合入、任务进度、阻塞和决策点，不带红发布。

### 3c. 独立 review 与按需补测

```text
在 <worktree> 审查 <name>，规划目录 <folder>。预摘：<预摘>。风险：<判断依据>。
按完整文件清单 <files> 逐条核 specs；查看相对分叉点的定向 diff，新文件直接读内容。
高风险逻辑核边界、失败路径及单测证据。只有集成面才补集成/e2e 和受影响套件，
执行通过再勾选并清理临时备注；不改实现、不提交。实现或单测问题交回原执行者。
真实浏览器任务保留未勾，行尾加 <!-- spec-go:gui -->，记录场景、预期、执行条件。
日志写 <log_dir>，通过时 ≤5 行回报覆盖、门禁、日志和 GUI 清单；失败附最小证据。
```

### 3d. 收口与合入

清理接力备注；仅允许已登记的真实浏览器用例延期。`S check <name> --allow-gui` 校验任务和 OpenSpec 工件。交给 git-finish 按本项路径提交并执行 `integrate`（L1，不推送），仓内含 tasks，独立 store 不含规划。合入前失败仍由原工作树返修。合入后 `S inspect <name>` 确认 `MERGED`，保留 `merged` SHA、日志和工作树。并行批次合入后在干净主线补跑一次未覆盖的 L1 并集，再放行下一批。

## 4. 集成欠账与合入后返修

主 agent 在最终集成环境集中执行登记的真实浏览器场景。成功才勾选并去掉 GUI 标记。仓内补勾也要走下述修复分支；独立 store 只更新对应任务。失败只保留关键证据与日志。

批次 L1、GUI、L2 失败或仓内补勾：`S prepare <name> --repair` 从**最新主线**创建或恢复修复工作树。复用原 agent，不复用旧基线。返修后重走相关验收和 3d，纳入修复合入 SHA；代码变化重验受影响场景和 L2。归属不明或两轮仍失败停下。最后逐项 `S check <name>`，不再允许延期。

## 5. 最终门禁与交付

交 git-finish 在干净主线上 `verify` 一次 L2，传入已核对的完整主线 SHA 与门禁；再按本次所有待推的 `merged` 清单限定 `publish`，无远端只做本地验收。远端变化时停下重新核对基线和交付范围，不直接重试推送。验收和约定交付都成功后逐项 `S ready <name>`，登记已验主线与规划指纹。

总结列出范围、验证、推送状态、遗留、store 待处理项、待归档 change、可清理工作树和分支。归档和清理都留给用户决定；归档建议逐项 `openspec archive <name> --yes`，不得擅自执行。
