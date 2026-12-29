# agent-kit

agent-kit 是我个人日常开发用的 AI Agent 技能库。它把 Git workflow、需求拆解、测试验收、文档撰写、环境安装等日常做的事封装成可复用的 skill，并提供覆盖不同开发场景的 subagent。不同的 Agent 工具如 Claude Code、ChatGPT、DeepSeek Harness 等等，都可以开箱即用。

## 安装

运行依赖：  
* **Node.js ≥22.20.0**（自带 npx 用于安装 OpenSpec 和任意 skills）
* **Python ≥3.10**（仓库安装脚本）

用 [skills CLI](https://skills.sh) 交互式挑选技能和 Agent：

* 全部安装
    ```bash
    npx skills add cupen/skills
    ```

* 部分安装：
    ```bash
    npx skills add cupen/skills -s git-finish -g
    npx skills add cupen/skills --all -y -g
    ```

* 更新
    ```bash
    npx skills update git-finish
    npx skills remove git-finish
    npx skills list
    ```

## 开发
安装 skills 和 subagents. 具体可参考[维护指南](doc/maintenance.md)。
```bash
python scripts/install.py
```
遵循规范
* skills 遵循 [Agent Skills 规范](https://agentskills.io/specification)
* subagent 采用 [Claude Code 格式](https://code.claude.com/docs/en/sub-agents)。

## 技能

标注「显式调用」的技能通过 `/名称` 或点名启用，不因话题字样自动触发。

### 外部依赖

`spec-new` 用 **grill-me** 澄清需求；`spec-go` 需要 **OpenSpec CLI**，并须在同一技能根安装 `spec-new`（规划根探测脚本）和 `git-finish`（合入与验收）。grill-me 与 OpenSpec 不随 agent-kit 安装：

- grill-me：用 `/skills-install grill-me` 按预设安装。
- OpenSpec：`spec-go` 沿用现有配置，支持仓内 `openspec/` 或独立 store，不自动选择、创建、迁移或同步。新项目可用 `openspec init`；需要独立 store 时可手动使用 spec-new 的 `scripts/spec_store.py`（`init` 或 `migrate`）。脚本新建的 store 工作树会加 Git 锁，既有工作树不变，可用 `worktrees --json` 核对。

其他技能不需要这两个依赖。


| 技能 | 用途 |
|---|---|
| [make-doc](skills/make-doc/SKILL.md) | 创建或编辑 README、UML 与技术文档；`make-doc readme` 按入口文档风格写。（显式调用） |
| [spec-new](skills/spec-new/SKILL.md) | 澄清需求并生成 spec change 规划工件，不实现。（显式调用） |
| [spec-go](skills/spec-go/SKILL.md) | 编排 spec change 的实现、验收与集成。（显式调用） |
| [test-all](skills/test-all/SKILL.md) | 建设隔离的测试环境，一条命令运行单测、集成与 e2e。（显式调用） |
| [devenv-install](skills/devenv-install/SKILL.md) | 依据官网逐个安装开发工具链，执行前审阅命令。（显式调用） |
| [skills-install](skills/skills-install/SKILL.md) | 从经过确认的来源安装第三方技能。（显式调用） |
| [git-commit-style](skills/git-commit-style/SKILL.md) | 规范 Conventional Commits 的 scope、标题与正文。 |
| [git-finish](skills/git-finish/SKILL.md) | 提交、rebase、验收、合入 main 并推送。（显式调用） |
| [git-worktree](skills/git-worktree/SKILL.md) | 查看、创建、同步、收尾和清理工作树。依赖同一技能根的 `git-finish`。（显式调用） |

`/git-worktree` 默认只查看。旧的创建写法 `/git-worktree login feat/login` 仍有效：

```text
/git-worktree list
/git-worktree add login feat/login
/git-worktree update login
/git-worktree finish login
/git-worktree clean
```

`list` 展示全部工作树。`update` / `finish` / `clean` 不指定目标时，只预览本技能创建且路径和分支仍匹配的工作树。其他工作树须显式点名，单次操作不会接管；锁定项始终跳过。同步不推送，收尾不删除；清理须单独确认。Git 技能不依赖 OpenSpec。

## Subagent

- [rust-web-engineer](subagents/rust-web-engineer.md)：负责 Rust、现代 Web 前端及其集成，交付经过构建与测试的代码。
