---
name: subagent-orchestration
description: 主控只做编排的多子代理协作：先让只读 scout 产出上下文摘要，再让用户确认编排方案，然后派 worker / verifier / quality reviewer / reporter。适用于多交付单元或主控上下文吃紧的任务；lean/standard/full 三档。仅在用户明确确认启用后才使用；单点改动、单个报错修复不要用。
---

# Subagent Orchestration

一句话：**主控只编排，不干活；先问用户，再派活；子代理只回摘要，全文写盘。**

## 0. 六条硬规则

1. **启用前必须由用户手动确认**：主控不得自行决定用本 skill 编排工作流，也不得先跑 scout 再补确认。必须先向用户说明为何建议编排并询问是否启用；得到用户明确确认后才进入 scout/方案确认。用户未确认时按普通流程直接完成，不派子代理。
2. **主控不碰具体工作**：不读源码、不跑 DoD、不改产物、不写 result/review/acceptance。只做判档、写 brief、派发、读摘要、记状态、汇总。
3. **主控上下文只装摘要**：context-profile 一页、每个子代理 ≤10 行摘要、门禁 ≤10 行结论。完整产物只留路径，不进主控上下文。
4. **方案也要确认**：用户确认启用本 skill 后，scout 可以先跑（只读）；主控给一个紧凑方案（档位 / worker 数 / 是否质量门 / 模型档 / 时间盒），让用户选“按建议 / 更轻 / 更重 / 自定义”。用户确认后再派 worker/verifier/质量门。
5. **能不用就不用**：单点、≤1 个文件、DoD 一条命令就能判的任务，不用本 skill。若本 skill 已经加载，只派 1 个 worker（lean）把上下文隔离出去，主控仍不碰具体工作。
6. **平台已有团队/工作流就用平台的**：不要同时自建 DAG + 波次 + 状态机。

## 1. 三档与输入

| 档 | 适用 | worker | 审查 | 主控读什么 |
|---|---|---|---|---|
| `lean` | 1 个交付单元，或主控上下文吃紧的小任务 | 1 | 不审；verifier 跑 DoD | 1 页 profile + 1 条 worker 摘要 + 1 条 verifier 结论 |
| `standard` | 2–4 个互不依赖的交付单元 | 2–4 | 交付物含判断项时，运行末 1 次质量门（1 Red + 1 Acceptor） | 摘要 + 门禁结论 |
| `full` | ≥5 个单元 / 高危 / 需独立背书 | 5–8，分批 | 质量门 + 独立验收；默认 1 轮，P0 才加 1 轮 | 摘要 + 门禁结论 |

升档信号：P0、任务 failed、用户要求更严谨、交付物对外。降档信号：用户说太重/快点、任务其实是单点。判不准时先降档。

| 参数 | 默认 | 说明 |
|---|---|---|
| `GOAL` | — | 用户目标；有合理缺省就继续，并把假设写进 `run.md` |
| `PROFILE` | 判档 | `lean` / `standard` / `full`；用户可在确认时改 |
| `REVIEW` | `standard`：含判断项时开；`full`：开；`lean`：关 | 质量门；用户可关 |
| `WORKERS` | 1 / 2–4 / 5–8 | 按档；用户可减 |
| `TIMEBOX` | 无 | 可选墙钟预算；到点停派新任务，交付缺口清单 |
| `TRACE_ROOT` | `.local/orchestration` | 留痕根目录 |

## 2. 第一次派发：scout（只读）

仅在用户已明确确认启用本 skill 后，在给用户方案之前，先派 1 个只读 scout（任务很小或用户已把约束/步骤说清楚时可跳过）：

- 读项目约束、目标相关文件、现有实现；
- 产出 `context-profile.md`（≤1 页：项目概览 / 构建与验证命令 / 风格 / 禁区 / 相关文件:行 / 建议拆解）；
- 返回 ≤10 行摘要 + 文件路径。主控只读这 1 页 + 摘要，不读源码。

scout 不写项目源码，只写 `context-profile.md`。

## 3. 给用户确认编排方案（必须）

主控用 5–8 行给出：

```text
目标理解：……
建议编排：standard / 3 个 worker / 质量门开 / 模型 standard / 时间盒 60m
拆解：T1 ……；T2 ……；T3 ……
风险：……
```

然后问（平台有结构化提问就用，没有就文字问）：

- A. 按建议执行
- B. 更轻（lean / 少一个 worker / 关质量门）
- C. 更重（full / 加质量门 / 加时间盒）
- D. 自定义（逐项问：worker 数 / 质量门 / 模型档 / 时间盒，每项给一个默认）

用户确认后执行；执行中只在 P0、预算/时间盒触顶、范围变化时再问，不逐任务问。用户选“更轻”时，用一句话提示风险（尤其是有判断项或高危时），仍按用户选择执行 —— 用户是最终决策者。

## 4. 执行循环

1. 写 brief（模板见 [references/briefs.md](references/briefs.md)）：任务、write-scope、DoD、输出契约、摘要格式。
2. 同一波次并行派发；write-scope 相交的串行。
3. worker 返回 ≤10 行摘要 + 产物路径；全文写 `results/<ID>.md`。主控不读全文。
4. verifier 跑 task DoD / 全局 DoD，返回“pass/fail + 命令 + 退出码”；主控只记结论。
5. 质量门（`standard`/`full` 且用户开了）：
   - Red 审**整合产物**，返回 ≤10 行 P0/P1 清单 + `reviews/round-N-red.md`；
   - P0/P1 > 0 → 原 worker 修（Blue），Red 复核被点名的条目；首轮有 P0 才允许额外 1 轮；仍不收敛 → 问用户是否接受缺口/放弃；
   - Acceptor 跑整合 DoD，写 `acceptance.md`，返回 pass/fail。
6. reporter 写 `final-report.md`，返回 ≤10 行摘要；主控只读摘要 + 链接。

**质量门只审整合产物**，不逐任务红蓝；机械任务由全局 DoD 覆盖。

## 5. 上下文防火墙

- 主控禁止：读源码、读完整 result/review/acceptance、跑 DoD、改产物。
- 主控允许读：`context-profile.md`（1 页）、每条 ≤10 行摘要、门禁 ≤10 行结论、路径。
- 子代理返回超长 → 主控不读，要求“只回 10 行摘要”或“把摘要写 `summary.md` 并回路径”。
- 主控上下文超过 60% → 停止读新内容，派 reporter/summarizer 收尾，或把剩余任务交给下一层编排。
- 主控只写：`run.md`、`briefs/<ID>.md`、状态行。不写 results/reviews/acceptance。

## 6. 留痕（最小）

```text
<TRACE_ROOT>/<run-id>/
├── context-profile.md   # scout
├── run.md               # 主控：目标 / 档位 / 任务表 / 摘要 / 门禁结论 / 链接
├── briefs/<ID>.md       # 主控
├── results/<ID>.md      # worker 全文
├── verify.md            # verifier
├── reviews/round-N-red.md, round-N-blue.md  # 质量门（开启时）
├── acceptance.md        # Acceptor（开启时）
└── final-report.md      # reporter
```

详细 schema 见 [references/trace.md](references/trace.md)。质量门关闭时不留 reviews/acceptance。

## 7. 失败与止损

- worker 偏离/越界 → 不验收，brief 补 `OUT_OF_SCOPE`，重派 1 次；再失败问用户。
- 质量门 P0 不收敛 → 基础 1 轮 + P0 加 1 轮后仍不收敛 → 问用户：接受缺口 / 放弃该路径。
- 预算/时间盒触顶 → 停派新任务，reporter 交付已完成 + 缺口清单；未过质量门的交付标 `unreviewed`。
- 平台已有团队/工作流 → 用平台的，不自建 DAG/波次/状态机。

## 8. 启动声明

首次输出给一行：

```text
编排：standard（3 worker + 质量门）/ 主控只编排 / 预计 60m
```

用户据此对账；没看到这行说明 skill 没生效。自动触发不可靠，且启用前必须由用户手动确认；需要时显式点名 `/subagent-orchestration`。
