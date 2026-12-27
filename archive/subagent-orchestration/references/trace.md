# 留痕（最小）

默认 `TRACE_ROOT=.local/orchestration`；每个 run 一个目录：`<yyyymmdd-HHmm>-<goal-slug>`。

```text
<TRACE_ROOT>/<run-id>/
├── context-profile.md   # scout 写
├── run.md               # 主控写
├── briefs/<ID>.md       # 主控写
├── results/<ID>.md      # worker 写全文
├── verify.md            # verifier 写
├── reviews/round-N-red.md, round-N-blue.md  # 质量门开启时
├── acceptance.md        # Acceptor 写（质量门开启时）
└── final-report.md      # reporter 写
```

## run.md 模板

```markdown
# <goal>
- profile: standard
- review: on
- timebox: 60m
- started: 2026-11-26T10:00+08:00
- status: running | done | failed

## 任务
| ID | 任务 | worker | write-scope | status | 摘要 | 产物 |
|---|---|---|---|---|---|---|
| T1 | … | worker-1 | src/a/ | verified | 1 行摘要 | results/T1.md |

## 质量门
- verdict: accepted | rejected | off
- P0/P1: …
- acceptance: acceptance.md

## 缺口
- …
```

## 状态枚举

- 任务：`pending | dispatched | done | verified | blocked | failed`
- 质量门：`off | reviewing | accepted | rejected`

## 摘要格式（每条 ≤10 行）

```text
T1: 做了什么（1 行）
改动: file1, file2
DoD: `cmd` exit 0
未决: …
全文: results/T1.md
```

## 规则

- 主控只读 `run.md`、`context-profile.md`、摘要；不读 results/reviews/acceptance 全文。
- worker 写 `results/<ID>.md`；Red/Blue 写 `reviews/`；Acceptor 写 `acceptance.md`；reporter 写 `final-report.md`。
- 质量门关闭时不留 `reviews/` 与 `acceptance.md`。
- 未过质量门的交付在 `run.md` 标 `unreviewed`。
- 路径统一用 `/` 分隔（含 Windows）。
