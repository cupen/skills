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

`spec-new`、`spec-go` 还依赖 **grill-me** 和 **OpenSpec**，不随 agent-kit 安装：

- grill-me：用 `/skills-install grill-me` 按预设安装。
- OpenSpec：安装 CLI，再在项目中运行 `openspec init`，由 CLI 配置配套技能与工作流。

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
| [git-update](skills/git-update/SKILL.md) | 以 rebase 更新当前分支，就地解决冲突，不推送。（显式调用） |
| [git-worktree](skills/git-worktree/SKILL.md) | 为功能创建或复用分支的独立 worktree。（显式调用） |
| [git-worktree-update](skills/git-worktree-update/SKILL.md) | 串行同步各 worktree 到最新 main，保持冲突解法一致。（显式调用） |
| [git-worktree-finish](skills/git-worktree-finish/SKILL.md) | 批量收尾 worktree，完成后挑选清理对象。（显式调用） |

## Subagent

- [rust-web-engineer](subagents/rust-web-engineer.md)：负责 Rust、现代 Web 前端及其集成，交付经过构建与测试的代码。
