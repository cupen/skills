# doc/

## 维护

- [维护指南](./maintenance.md)：技能与 subagent 的安装、分发和编写约定。

## spec-go 流程图

诊断 `skills/spec-go/SKILL.md` 时画的两张时序图，标记了 6 个待优化问题点。

**入口**：[`spec-go-diagrams.md`](./spec-go-diagrams.md)（图片走 plantuml.com 云端渲染）。

### 文件

| 文件 | 内容 |
|------|------|
| `spec-go-diagrams.md` | **主入口**——嵌入云端 SVG 的说明文档 |
| `spec-go-sequence.puml` | 档位 1 串行全流程 PlantUML 源 |
| `spec-go-parallel.puml` | 档位 ≥2 并行分支（3.0 展开）PlantUML 源 |

### 改了 .puml 后如何刷新

```bash
python3 -I scripts/plantuml_url_encode.py --emit-doc
```

会重新生成 `spec-go-diagrams.md` 里的云端 URL。

### 问题编号对照

见 [`spec-go-diagrams.md`](./spec-go-diagrams.md#问题编号对照)。
