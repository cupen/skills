# doc/

## 维护

- [维护指南](./maintenance.md)：技能与 subagent 的安装、分发和编写约定。

## spec-go 流程图

两张时序图说明 spec-go 如何恢复现场、组织执行，以及通过 git-finish 按序合入和限定范围推送。

**入口**：[`spec-go-diagrams.md`](./spec-go-diagrams.md)（图片走 plantuml.com 云端渲染）。

### 文件

| 文件 | 内容 |
|------|------|
| `spec-go-diagrams.md` | **主入口**——嵌入云端 SVG 的说明文档 |
| `spec-go-sequence.puml` | 档位 1 串行全流程 PlantUML 源 |
| `spec-go-parallel.puml` | 档位 ≥2 并行执行与串行合入 PlantUML 源 |

### 改了 .puml 后如何刷新

```bash
python3 -I scripts/plantuml_url_encode.py --emit-doc
```

会重新生成 `spec-go-diagrams.md` 里的云端 URL。

### 历史诊断

见 [`spec-go-diagrams.md`](./spec-go-diagrams.md#历史诊断)。
