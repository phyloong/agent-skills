# 本领域编排协议（自包含，主控只编排）

本 skill 不引用其他 skill；以下是仓颉库分析自己的编排规则。

## 1. 档位

| `DEPTH` | 子代理 | 审查 | 适用 |
|---|---|---|---|
| `完整`（默认） | 5–12 | 质量门 + 证据审计 | 大库、对外报告、需要独立背书 |
| `概览` | 3–5 | 单轮质量门 | 快速了解、内部参考 |

子代理数按库规模与并行切片取；不要为了“看起来严谨”超过实际切片数。

## 2. 主控与 write-scope

**主控只编排，不碰具体工作。** 主控只写：`run.md`、`orchestration.md`、`briefs/<ID>.md`、状态行。
主控不写：`meta.json`、`scope.md`、`context-profile.md`、`evidence/`、`evidence.md`、`draft.md`、`reviews/`、`final.md`。

| 角色 | 只写这些 | 返回 |
|---|---|---|
| scout | `meta.json` / `scope.md` / `context-profile.md` | ≤10 行摘要 + 路径 |
| researcher | `evidence/<ID>.md` | ≤10 行摘要 + 路径 |
| merger | `evidence.md` | ≤10 行摘要（计数/冲突/缺口） |
| writer | `draft.md` | ≤10 行摘要 + 路径 |
| red | `reviews/round-N-red.md` | ≤10 行 P0/P1 清单 |
| blue | `draft.md` + `reviews/round-N-blue.md` | ≤10 行处置摘要 |
| auditor | `reviews/round-N-audit.md` | ≤10 行收敛核对 |
| reporter | `final.md` + `final-summary.md` | ≤10 行摘要 |

并行子代理不得写同一文件；write-scope 相交的串行。

### run.md（主控写）

```markdown
# <库名> 分析
- depth: 完整 | 概览
- output: <OUTPUT_PATH>
- status: running | done | failed

## 任务
| ID | 角色 | write-scope | 状态 | 摘要 | 产物 |
|---|---|---|---|---|---|

## 质量门
- rounds: 1
- P0/P1: …
- 收敛核对: 7 行 pass/fail
- 裁决: accepted | rejected

## 缺口
- …
```

## 3. 质量门

1. **红队**独立审 `draft.md` + `evidence.md`，写 `reviews/round-N-red.md`。第 1 轮全量；第 2 轮起只审 delta（diff + 未闭环 P0/P1 + 新增风险区域）。
2. **蓝队**由原 writer 续做，逐条裁决并原地修 `draft.md`，写 `reviews/round-N-blue.md`；`已修复`必须附 diff / 命令 / 退出码。
3. **证据审计**独立抽查 P0/P1 是否真正解决，写 `reviews/round-N-audit.md`，返回 7 条收敛表的逐行 pass/fail。
4. 主控只读 P0/P1 清单与收敛核对摘要，不读完整审查记录。
5. 默认 1 轮；首轮出现 P0 才加 1 轮；仍不收敛 → 问用户（接受缺口 / 放弃），并在 `final.md` 写未决问题。

## 4. 收敛表

| # | 条件 | 判定依据 |
|---|---|---|
| 1 | P0 = 0 且 P1 = 0 | 最新红队清单 + 蓝队逐条处置 |
| 2 | 无未标注推断 | `[推断]` / `[未知]` / `[待验证]` 标记齐备 |
| 3 | 红队问题都已闭环 | 每条 P0/P1 有裁决 + 可审计证据 |
| 4 | DoD 每条有验证记录 | 与 `final.md` 的验证记录对齐 |
| 5 | 每个公开类型有 A/B 级证据 | 类型 → 证据编号 → 等级 |
| 6 | 类型关系有源码级引用 | 每条关系给出 `文件:行` |
| 7 | 底层能力明确到包或 API | 区分标准库/第三方/运行时/FFI |

第 5–7 条是本领域判据；第 1–4 条是通用判据。全表逐项核对，任一项不满足即未收敛。

## 5. 上下文防火墙

- 主控只读：`context-profile.md`（1 页）、每条 ≤10 行摘要、门禁 ≤10 行结论、路径。
- 主控禁止：读源码、`meta.json` 全文、`evidence/`、`evidence.md`、`draft.md`、`reviews/`、`final.md`。
- 子代理返回超长 → 主控不读，要求“只回 10 行摘要 + 路径”。
- 主控上下文超过 60% → 停止读新内容，派 reporter 收尾，或把剩余任务交给下一层编排。

## 6. 失败处置

- 子代理偏离/越界 → 不验收，补 `OUT_OF_SCOPE` 后重派 1 次；再失败问用户。
- 缺件 → 向同一实例补要；补不到则按 brief 重跑一次。主控不得代写子代理的内容。
- 质量门不收敛 → 基础 1 轮 + P0 加 1 轮后仍不收敛 → 问用户：接受缺口 / 放弃该路径。
- 上游失败 → 下游标 `blocked`，不静默丢弃。
- 平台已有原生编排 → 用平台的，不自建 DAG/波次/状态机。
- **平台没有 subagent 机制 → 不要用本 skill**：主控无法只编排，硬跑会退化成“主控自己写完整报告”，与设计冲突。

## 7. 任务书自足

- 必须内联 `evidence-protocol.md` 的等级表与卡片格式、P0/P1/P2 分级、§4 收敛表、输出契约与 write-scope。
- 禁止相对路径和“见上文”；项目约束可用绝对路径 + 明确读哪几节。
- 子代理不知道 skill 安装目录，不要让它自己去翻文件。
