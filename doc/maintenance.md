# 维护指南

技能与 subagent 的真源都在本仓库。技能用链接共享给各 Agent，subagent 按目标工具转换后分发。

## 布局

```text
agent-kit/
├── skills/       # 公开技能：每个子目录一个 <name>/SKILL.md
├── subagents/    # subagent：<name>.md（Claude Code 格式）
├── scripts/      # 安装与文档工具（Python）
└── doc/          # 维护与专题文档
```

技能遵循 [Agent Skills 规范](https://agentskills.io/specification)。每个技能必含 `SKILL.md`：YAML frontmatter 提供 `name` 与 `description`，Markdown 正文提供执行指令。

Subagent 采用 [Claude Code 格式](https://code.claude.com/docs/en/sub-agents)，frontmatter 至少含 `name`、`description`，正文即系统提示词。安装器支持 Claude Code、ZCode、Codex、Gemini CLI、OpenCode 与 Copilot。

## 从真源安装

需要 Python 3.9 或更高版本，只用标准库。脚本按自身位置定位仓库，可从任意工作目录运行：

```bash
python scripts/install.py                              # 全部技能 + 全部 subagent（幂等）
python scripts/install.py skill git-finish             # 只装指定技能
python scripts/install.py subagent rust-web-engineer   # 只装指定 subagent
python scripts/install.py subagent --to codex,gemini   # subagent 装到指定目标
python scripts/install.py status                       # 全部就位 exit 0，否则 1
python scripts/install.py remove                       # 只删本脚本生成的链接/文件
python scripts/install.py remove --force               # 内容不一致时也强制移除
python scripts/install.py -n                           # dry-run：只演示，不改动
```

脚本将 `skills/` 链接到 `~/.agents/skills/`，各 Agent 共用这份真源，改完即时生效。Windows 优先 junction，不支持时退回 symlink；Linux/macOS 使用 symlink。

Subagent 真源改动后需重跑安装脚本。`status` 会提示转换后的副本是否漂移；Cursor 也会直接读取 `.claude/agents`。

### Subagent 目标

`--to` 可重复或逗号分隔，`all` 表示全部，默认 `claude,zcode`。

| 目标 | 写入位置 | 转换 |
|---|---|---|
| `claude` | `~/.claude/agents/<name>.md` | 原样 |
| `zcode` | `~/.zcode/agents/<name>.md` | camelCase frontmatter |
| `codex` | `~/.codex/agents/<name>.toml` | OpenAI agent role，正文转为 `developer_instructions` |
| `gemini` | `~/.gemini/agents/<name>.md` | snake_case 键，如 `max_turns` |
| `opencode` | `~/.config/opencode/agents/<name>.md` | 文件名即身份，强制 `mode: subagent` |
| `copilot` | `~/.copilot/agents/<name>.agent.md` | VS Code / Copilot 自定义 agent |

flags 只有 `-n`（预览）、`--to`（subagent 目标）与 `--force`（卸载兜底）。`status` / `remove` 可加 `skill` 或 `subagent` 限定类别。

目标处已有指向本仓库的技能链接则跳过，指向别处的旧链接则重建。Subagent 只覆盖本脚本生成的同名文件，实体目录与他人文件不动。

## 真源与私有文件

- 公开技能：真源在 `skills/<name>`，`~/.agents/skills/<name>` 是链接。skills CLI 与 DeepSeek Harness (dsh) 也读取这一目录。
- 私有技能：实体目录直接放在 `~/.agents/skills/<name>`，不链接、不进入公开仓库。`~/.agents` 本身不是 Git 仓库，私有内容只存在本机。
- Subagent：真源在 `subagents/`，各工具目录保存转换后的副本。私有 subagent 使用 `subagents/x-*.md`，已被 `.gitignore` 排除，同样参与分发。
- 私有技能可用 `x-` 前缀，避免与未来脚本混淆。

## 编写约定

### 技能

- 目录名与 frontmatter 的 `name` 一致，使用 kebab-case，长度不超过 64；不以连字符开头或结尾，不含连续连字符。
- `description` 写清「做什么 + 何时触发」，不超过 250 字符。部分客户端只展示前约 250 字符。
- 仅主动调用的技能在 `description` 开头写明 `Explicit invocation ONLY`。
- `SKILL.md` 保持工作流与共同原则，场景细节放预设或 `references/`，需要时再读取。

### Subagent

- 文件名与 frontmatter 的 `name` 一致，使用 kebab-case。`description` 写清「做什么 + 何时委派」，不超过 250 字符。
- 基础 frontmatter 只写各目标共有的字段：`name`、`description`，可选 `model`、`tools`、`maxTurns` 等。`author`、`version` 会透传给除 Codex 外的目标。
- 目标独有的配置写入 `targets:` 段，键名使用该目标的原生拼写。例如 `targets: { codex: { sandbox_mode: workspace-write } }`。映射不到目标的字段会被丢弃并警告。
- 省略 `model` 时使用各工具默认值。Codex 按官方 agent role 校验，转换器只输出其合法键。
