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

[seq-svg]: https://www.plantuml.com/plantuml/svg/NLLRKo9757wVNz6rps4JDszvI6qUDBjLagf8MQayfKPiS4gS8SEGZMzW18Rb8kkgYE05LvJeEXYp2Z8eLVafoNJFp9D_OKzFpxAG5sZwzBbyt_dEuNb24rKjkH93YJWE1w9A885_JM8vZ8N4iYJ7HLLSGOiu8YPZsemYQp-8AnZzXEKVawByiuI2KbXLq0ii2KlI8aOHHT4MbDy5JT9Y-5D4zDNJgQ_HFrrazQwTPj7gbQtU9TsvfEbZSb8InB2cgCZUQbEzYyG4cXSWgIQ5fRWeQ-Y9rJEH6CMozeGPWvD6bk6NgF8qlkfPGvDMcZ-3V6FUqvDsOZJfOMlCFZTfZqfQ82B9KcB9iyu8yoZmBGgYRz2NFZGXo6v2S2F9x4fx7EpHwo60iSot99jnpjQ9ladr7Rlmthuee0H0nK881Vmuph1E-gV_fTAasxBk6_Je3JjNT99fESOLkTyccqMtshPFqqudJKk682iQHiflM4N1Bq82GhHwH7ANOB7traccJGeFRlFERPhqg4UCWyT1dNIlUJouT-xVk_KirIlkUP5ktO8xMFdPwfzOvYwy8HldHA-ILCrDvHy7qAoIapidhzlaVfCstmbONaIi1WwSGN1JUqx7PFMRjr2yUxnEt-p2mNhOTsvsMFtlocxjJw9dwK65kyqpvDsEtH_2EuXgtPVWuAnlqAqxICMYU9WPttuMksaunidZG8UAwMwP_JnDqx_Mo215pWf4hpdTlvrXphxCauVCuo3F4ys0Ps9L3aDNE9tEi65VTCXX7tA33k4jBRUTuX-a_a68AKeSmGtmPfUle6Vix567makY7CN0rwZTSHM3L3049dgTc7rupkNiD_gLeYvhAXxvJ3EcHjIO9ddTXCFi50A2QBL5XbMxRa21y7vw19g_6sbaTeenux4vNifdvV7t39THfDiVw4uEUa9x6L9YSPMuXcWZxojW_vWXzA2w5xkZg7xSEQ-n5RhVv3C2GffmpPUSPel_f3S5fxFjkSwDAkUYufe55Nq__v8DkFLGi8RxzdQDDiv1gU03SXg74bx2uMK88iPYogj0D2bzCh96qcAUTufkL42km8KaQpYgYXgqGGUXGYlTL9er7u63xwNY1J61qR_PJGHiioys6XsOaLjxxSwxMC5g54DMMGb48jpNX-5P5b7enNUGZRKJLbYPjujDmjWGrBDiftdxncuS0g_qPiCvqqcjpN4BZ7sk9b8fEyCjQsX00_mjqMnnElulBoY47IGL0D96YkvSmJO4wNAC8s7nS6npd9I0-N7Iu1uksV1jTPoRArA1YKxnEkXDscuNFkCODO2pIJ9fn-WH453ZS6AWOFb8aLMc_BjhaalnYj3iCq6CQOWFBY3ZhIA3DTBhJN3AYtLph58cmNI3NXxpJSCRAE0OD8mhY2sNOMuSK3ov48E53EdTMeKOUpuMJ-HC-Tv2OntpAClpWH_ZA-HfGbna0EoQ2Ml11m0kR1ZzZLtCsVqxxkClBBuXRVCjFMWmgc4vU2kH9TteG05s9UlF6gFqENp0lwhm4G00
[par-svg]: https://www.plantuml.com/plantuml/svg/ZLHDRzD04BtxLunwneV2ZGDgV4XwQ90u8OwRP9EkwjYHiw5mIwZQ9iW94Iffqk_G5a8BfbHGyWMH-2judVYKly3ORbeYYjIBDTxdcVVcpQpdifmOF9TM8PkXSJcbonbY45MbgfHTOfhtaeO4JPASoiEwnX-ID8N7L7kK8zeJ1b4MDtIOfqnQP0aAILtdCVsPn1bNwQGY_FeEedCnQffEwJq-nttJRfzZ8Af5iNei8GTdSPOX6eSPkzq3ag8Qdm6IXUWqkAmRIzoW548-6leFglYeCesc69UJJ6FPHHyD_qCxx0vy929fEgUWFwK6HEye4e2eelAEitbW_zmTVQlzpXVY94DYJ6NyENZ7tIDtUmsFCNPFw-vXnMry4AjVxEwfM6jWYyCN7IpZD0_j7sMx_T9jLE7UkB_jzkeZwoZmGg9Q0ZnYJnV45ucMmZOnAmho0mZ1VSWO526ADCBQ6rREC5YOzKZDahkJ5rRJsJ_6xqCWOq8K4zpyrcYmZhLeV0aFSQZwifpACOcgMJgXK2OKokqfb5jGQ0d9Bnl6hvZ6QSeWQ6fet2_QxR9JQRdvmhXVaiAJxWmQ8wXA5C-2KVZK0Hn1s3beYyyTKQr0cXeeMvOrNKucqQ68ByQZSMgNkK1kubPkv5Qck844l4Jbu9wOpiP5qA7TtWXAspqSO1S90AwqJIlo38rS6NIjAJOnsaiPDO-zyhXK7vkmCEjT3zoWO31YxNnuKa0TxcPh-AumxBvrYZMntyKYubLTcBM0-vB07kmEtpHmLcAdYnVBhVT4Sm-xijkLO5lTPiUVnjzB7V6MUhNbhhG22UArANeNpiv-qBEmJATOHRETKdaqgE9smi9TRu7DKd1bnVedfsoXdw9wQWyiSLH6Ft6hXRKLs3ioLyJsr-kTdiC8_p7I7m00
