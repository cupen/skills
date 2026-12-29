#!/usr/bin/env python3
"""Generate doc/spec-go-diagrams.md with cloud-rendered PlantUML images.

Reads doc/spec-go-sequence.puml and doc/spec-go-parallel.puml, encodes each
into a plantuml.com URL, and emits a Markdown document that embeds them as
remote SVG images. Run from the repo root:

    python3 -I scripts/plantuml_url_encode.py --emit-doc
"""
import pathlib
import sys
import zlib

ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-_"


def encode6(b: int) -> str:
    return ALPHABET[b & 0x3F]


def append3bytes(b1: int, b2: int, b3: int) -> str:
    c1 = b1 >> 2
    c2 = ((b1 & 0x3) << 4) | (b2 >> 4)
    c3 = ((b2 & 0xF) << 2) | (b3 >> 6)
    c4 = b3 & 0x3F
    return encode6(c1) + encode6(c2) + encode6(c3) + encode6(c4)


def plantuml_encode(data: bytes) -> str:
    compressed = zlib.compress(data, 9)[2:-4]
    out = []
    i = 0
    n = len(compressed)
    while i < n:
        b1 = compressed[i]
        b2 = compressed[i + 1] if i + 1 < n else 0
        b3 = compressed[i + 2] if i + 2 < n else 0
        out.append(append3bytes(b1, b2, b3))
        i += 3
    return "".join(out)


def svg_url(puml_path: pathlib.Path) -> str:
    data = puml_path.read_bytes()
    return f"https://www.plantuml.com/plantuml/svg/{plantuml_encode(data)}"


DOC_TEMPLATE = """\
# spec-go 流程图

对应 [spec-go 0.13.0](../skills/spec-go/SKILL.md) 和
[git-finish 0.6.0](../skills/git-finish/SKILL.md)。图片由 [plantuml.com](https://www.plantuml.com/plantuml/) 云端
实时渲染，本仓库不存渲染产物；改动 .puml 源文件后重新跑
`scripts/plantuml_url_encode.py --emit-doc` 即可刷新 URL。

## 1. 档位 1 串行全流程

源文件：[`spec-go-sequence.puml`](./spec-go-sequence.puml)

涵盖状态恢复、按需审查、GUI 延期、合入后返修和最终交付。归档由用户决定。

![spec-go 串行全流程][seq-svg]

## 2. 档位 ≥2 并行执行

源文件：[`spec-go-parallel.puml`](./spec-go-parallel.puml)

只有 3a–3c 并行。3d 统一调用 git-finish 在最新本地主线上 rebase、验收、串行合入；
最终主线只做一次全量验收，按合入凭据限定推送范围。

![spec-go 并行分支][par-svg]

## 历史诊断

以下保留 0.10.1 的诊断记录，旧版的 cherry-pick 路径不再适用。

初次诊断列出 6 个候选问题。重新审视后 2 个为误判，4 个成立并已在
SKILL.md 0.10.1 中修复。

| 编号 | 位置 | 一句话 | 初判 | 终审 | 处理 |
|------|------|--------|:---:|:---:|:---|
| ① | 第 2 步 | 档位"默认 1" / "推荐 M≥3 用 2" / "只有用户明确选择才并行" 三句互冲 | 🔴 | ✅ 成立 | **已修**：档位段落改为"主 agent 给建议档与依据，用户未明确选择时按默认 1" |
| ② | 3a vs 3b | 3a 模板禁写集成/e2e，3b 判"tasks 含集成项"即必走 3c | 🔴 | ✅ 成立 | **已修**：3b 判据改"tasks 含**非平凡**集成/e2e 项"，并加 smoke 级任务豁免 |
| ③ | 第 3 步 | "接力间只核对进度不验收"没说清 L1 谁跑 | 🔴 | ✅ 成立 | **已修**：明确"接力间主 agent 不验收、不复跑 L1；每棒执行 agent 自跑 L1 并带日志路径" |
| ④ | 3.0 vs 收口 | "过渡提交"指两处不同位置（worktree / 主线） | 🟡 | ✅ 成立 | **已修**：收口句补括号"档位 ≥2 时即 3.0 的 worktree 提交，由 cherry-pick 带到主线" |
| ⑤ | :52 vs :126 | "同一代码状态不重复跑" vs "L2 后又修复必须重新验收" | 🟡 | ❌ 误判 | 不动。两句本就不冲突：:52 自身已把"重跑条件"写清，:126 是强调 |
| ⑥ | 第 4、5 步 | 两步内容单薄，可合并为"4. 收拢与最终门禁" | 🟢 | ❌ 误判 | 不动。拆开更清：第 4 步是 spec-go 内部欠账清理，第 5 步是交棒 git-finish |

🔴 = 执行中会卡住或出错
🟡 = 容易误读
🟢 = 纯结构优化

## 渲染方式

- **本文件**：引用 plantuml.com 云端 SVG，Markdown 阅读器自动拉取。
- **本地预览**（可选）：`plantuml -tpng doc/*.puml`，需要本机有 Java 与
  中文字体 `WenQuanYi Micro Hei`（已在 .puml 中指定）。
- **改了 .puml 后**：`python3 -I scripts/plantuml_url_encode.py --emit-doc`
  重新生成本文档，URL 会随之更新。

[seq-svg]: {seq_url}
[par-svg]: {par_url}
"""


def main() -> None:
    if len(sys.argv) == 2 and sys.argv[1] == "--emit-doc":
        repo = pathlib.Path(__file__).resolve().parent.parent
        seq = repo / "doc" / "spec-go-sequence.puml"
        par = repo / "doc" / "spec-go-parallel.puml"
        out = repo / "doc" / "spec-go-diagrams.md"
        out.write_text(
            DOC_TEMPLATE.format(seq_url=svg_url(seq), par_url=svg_url(par)),
            encoding="utf-8",
        )
        print(f"wrote {out}")
        return

    if len(sys.argv) == 2:
        print(plantuml_encode(pathlib.Path(sys.argv[1]).read_bytes()))
        return

    print(
        "usage:\n"
        "  plantuml_url_encode.py <file.puml>    # print URL-encoded source\n"
        "  plantuml_url_encode.py --emit-doc     # regenerate doc/spec-go-diagrams.md",
        file=sys.stderr,
    )
    sys.exit(2)


if __name__ == "__main__":
    main()
