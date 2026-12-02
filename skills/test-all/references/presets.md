# 预设实现方案

按交付形态套用，组合形态逐段拼接；每个预设给出环境、构建、分层与工具选型，`tests/run.py` 按预设组装成一键流程。隔离与同构纪律一律先过 [isolation.md](isolation.md)。预设覆盖不到的形态（CLI / 桌面应用 / 库）按 SKILL.md 第 3、4 步原则自行组合，报告标注偏离。

**派生优先**：仓库已有生产部署定义时，环境以生产定义为底本派生（同镜像、同拓扑，参数指到 tests 值），预设只用来补缺口——派生环境的同构度是"通过即可上线"的底气。没有生产定义才用脚手架起步：`testall.py scaffold --preset <P-x> --dir <repo>` 生成 `tests/` 骨架（compose / run.py / .env / Caddyfile / seed），栈命令填在各 TODO(test-all) 标记处，同构缺口在报告标注——本文件是选型依据，骨架由脚手架保证一致性。

## P-A Web 前端

- **构建**：production 构建（`vite build` / `next build` 等），不用 dev server。
- **环境**：产物由容器内静态服务（caddy / nginx）承载；有真实后端（同仓或可本地起）则按 P-B 环境段同起，确无后端才用 API stub（MSW / json-server），报告标注降级。
- **单测**：栈内既有框架全量（vitest / jest），是 run.py 的第一层。
- **测试**：e2e 用 **Playwright**（真实 Chromium）跑核心用户旅程——进入 → 关键操作 → 可见结果；断言只落在用户可见行为上。
- **落位**：`playwright.config.ts` 的 `baseURL` 指向 tests 静态服务端口；用例住 `tests/e2e/`，`tests/README.md` 索引。
- **run.py**：单测 → build → 起静态服务（+ 后端依赖）→ 探活 → `playwright test`（html + json reporter 落 `tests/reports/`）→ 拆除。

## P-B Web 后端 / API 服务

- **构建**：release 产物（Go 二进制 / `cargo build --release` / Node 构建产物），与生产同一构建管线。
- **环境**：compose 起全部真实依赖（DB / 缓存 / 队列，版本同生产 + healthcheck）；服务本体跑法跟生产形态——生产有容器定义则容器化同镜像，否则宿主机跑产物，注入 `tests/env/.env`，监听 tests 端口。
- **测试分层**：
  - 单测：栈内既有框架全量（`go test ./...` / `cargo test`），是 run.py 的第一层。
  - 集成：栈内惯例——Go 对 tests compose 打 `//go:build integration` 标签，Rust 用 `#[cfg(test)]` + `#[ignore]`，JS 用 integration 目录；此层可直查 DB 断言副作用。
  - e2e：**HTTP 客户端驱动 API 旅程**——真实请求序列（注册 → 登录 → 业务操作 → 查询），断言只走公共 API。首选栈内测试框架打 e2e 标签（零新增依赖）；同仓已有 Playwright 时可用其 APIRequestContext 统一工具链。
- **run.py**：单测 → build → compose up 依赖 → 起服务 → 探活就绪接口 → 集成 → e2e 标签全量 → 报告 → `down -v`。

## P-C 全栈 Web

- 以 P-B 环境为基础，加前端静态服务；Playwright `baseURL` 指前端入口，UI 旅程打穿 UI → API → 依赖全链路。
- 后端 API 旅程与前端 UI 旅程互补不重复：API 层覆盖契约与边界，UI 层覆盖用户旅程主干。
- 关键落库经公共接口回查，测试不直连 DB（那是集成层的事）。

## P-D1 Web 游戏（Phaser / PixiJS / Three.js）

Canvas 内容对 DOM 断言不可见，纯黑盒点不到里面。思路是**输入黑盒、状态白盒、像素慎用**，三招按稳定性排序：

1. **逻辑 headless（首选）**：逻辑 / 渲染分离的项目，逻辑层直接在 Node 里跑——固定随机种子，喂输入序列，断言游戏状态或回放哈希。最快最稳，测的是规则本身。
2. **Playwright + QA 钩子**：真实浏览器注入鼠标 / 键盘事件驱动，断言走游戏侧暴露的 QA 钩子（`window.__qa` 状态快照 / 调试命令），不解析画面。钩子由构建开关（如 `VITE_QA=1`）注入，production 构建默认不带。这是「验收期不改产品代码」的唯一豁免：钩子属 bootstrap 期资产、须过确认门，只加 dev-only 测试挂点，不改行为。
3. **golden 截图（只测稳定画面）**：固定种子、冻结动画 / 粒子后截 canvas，pixelmatch 比对基线；只用于菜单 / HUD 等静态画面，动态画面不做像素比对（必然 flaky）。

## P-D2 引擎原生游戏（Godot / Unity / Unreal）

- **框架**：用引擎自带测试框架 headless 跑，不自造轮子——Godot：GUT / GdUnit4（`--headless`）；Unity：Test Framework PlayMode（`-batchmode -runTests`）；Unreal：Automation Spec（命令行）。
- **交互层**：引擎内输入模拟（框架 API 注入输入事件）+ 场景状态断言；确定性模拟可加输入回放 + 状态哈希比对。
- **OS 级鼠标键盘注入**（pyautogui / enigo）只在引擎无注入 API 时兜底，CI 上不稳，报告标注。
