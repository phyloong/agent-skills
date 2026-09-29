# 留痕格式规范

留痕根目录：`TRACE_ROOT`。默认值按工作区现状自适应选定：

| 优先级 | 工作区情况 | 默认 TRACE_ROOT |
|---|---|---|
| 1 | 用户显式指定 TRACE_ROOT | 指定值 |
| 2 | 已有 `.local/` | `.local/orchestration` |
| 3 | 仅有 `.cache/` | `.cache/orchestration` |
| 4 | 两者皆无 | `.local/orchestration`（新建） |

> 优先 `.local` 的理由：留痕是审计数据而非一次性缓存——`.cache` 语义上可丢弃，`git clean -Xdx` 或缓存清理工具可能连带删除，破坏事后审计能力。

每次运行一个 `<run-id>` 子目录，`<run-id> = <yyyymmdd-HHmm>-<goal-slug>`（goal-slug：目标的小写连字符摘要，≤ 40 字符）；同目标重跑追加 `-<序号>`。

**run-id 冲突处理**：目标含中文时 slug 可为空——此时 slug 缺省为 `run`，**不得留空导致 `<run-id>` 以连字符结尾**（`-` 结尾在部分平台/工具链上会被误解析）。同分钟同目标重跑必须以 `-<序号>` 去重：创建前若 `<run-id>` 目录已存在，递增序号直到不存在为止（`...-<slug>-2`、`-3`…），严禁复用或覆盖既有留痕目录。

**铁律：状态变更先落盘再派发。** 留痕是子任务间唯一可靠的交接媒介。

## 目录结构

```text
<TRACE_ROOT>/<run-id>/
├── manifest.json                     # 运行清单（机读，主控维护）
├── 00-context/
│   └── context-profile.md            # 项目约束档案
├── 01-planning/
│   ├── task-breakdown.md             # 编排表 + 波次
│   └── dependency-graph.mmd          # 依赖图（Mermaid）
├── tasks/
│   └── <ID>-<slug>/                  # 每个子任务单独一个文件夹
│       ├── brief.md                  # 任务书原文
│       ├── result.md                 # 执行结果与产物路径
│       ├── review/
│       │   ├── round-N-red.md
│       │   └── round-N-blue.md
│       ├── acceptance.md
│       └── status.json
└── final-report.md
```

## manifest.json

运行级机读状态，主控在每次状态变更时更新：

```json
{
  "run_id": "20260929-1143-add-user-auth",
  "goal": "……（用户目标原文）",
  "created": "2026-09-29T11:43:53+08:00",
  "status": "running | completed | failed | aborted",
  "max_rounds": 3,
  "model_mapping": {
    "note": "档位是本 skill 的抽象；此处记录本次运行实际的档位→模型对应，不写死在 SKILL.md",
    "reasoning": "<本次运行用于 reasoning 档的实际模型>",
    "standard": "<…>",
    "fast": "<…>"
  },
  "tasks": {
    "T01": {
      "title": "调研现有认证中间件",
      "role": "researcher",
      "depends_on": [],
      "wave": 1,
      "write_scope": ["docs/research/"],
      "model_tier": "standard",
      "model_reason": "已知框架的文档检索与比选，无算法难度",
      "status": "accepted",
      "rounds": 2
    }
  }
}
```

子任务 status 枚举：`pending | dispatched | executed | red-review | blue-fix | acceptance | accepted | rejected | escalated | blocked | failed`。

## tasks/&lt;ID&gt;-&lt;slug&gt;/status.json

```json
{
  "id": "T03",
  "status": "blue-fix",
  "history": [
    { "ts": "2026-09-29T12:01:11+08:00", "event": "dispatched", "detail": "role=developer, tier=standard" },
    { "ts": "2026-09-29T12:07:45+08:00", "event": "executed", "detail": "result.md written" },
    { "ts": "2026-09-29T12:09:02+08:00", "event": "red-review", "detail": "round=1, P0=1, P1=3, P2=2" },
    { "ts": "2026-09-29T12:15:30+08:00", "event": "blue-fix", "detail": "round=1 started" }
  ]
}
```

event 枚举：`dispatched | executed | red-review | blue-fix | converged | acceptance | accepted | rejected | escalated | blocked | failed`。

## context-profile.md 必含章节

1. **项目概览**：语言、框架、规模、形态（库/应用/CLI/…）
2. **构建与验证命令**：build / test / lint 的确切命令与前提（工具版本、环境变量）。**无可运行命令的文档/纯 Markdown 仓库须显式写"无构建/测试命令"**，不得留白——否则 Tester 会临时发明验证标准，违反"DoD 前置"。
3. **代码风格与命名惯例**：附样本文件引用（`文件:行`），不要空谈。**以文档/技能类仓库为例**：`skills/<name>/SKILL.md` 文件名固定全大写；目录名 == frontmatter `name`；frontmatter 必填 `name`、`description`，可选 `license`、`compatibility`、`metadata`；多语言/多平台内容写在同一 `SKILL.md` 内，不拆文件。
4. **目录结构惯例**：什么代码放哪里、命名模式
5. **提交与文档规范**：commit 规范（如 Conventional Commits）、文档约定
6. **禁区与已知坑**：不得触碰的文件/路径、历史上踩过的坑（如 `.skills-cache/` 是 npx 缓存不是源码、`references/...` 相对路径不得写进子代理任务书）
7. **与 GOAL 相关的既有实现**：`文件:行` 级引用，供任务书裁剪注入
8. **假设记录**：GOAL 模糊处采取的缺省决定及其理由

## task-breakdown.md

编排表（每行一个子任务）：

| ID | 子任务 | 角色 | 依赖 | write-scope | 档位（理由） | DoD（可验证表述） |
|---|---|---|---|---|---|---|
| T01 | … | researcher | — | docs/research/ | standard（文档比选） | 产出 X，含 ≥2 候选对比表，每条结论有来源 |
| T02 | … | developer | T01 | src/auth/ | reasoning（并发敏感） | `npm test src/auth` 退出码 0 |

附：Mermaid 依赖图、静态波次划分、并行说明（哪些子任务可同发、write-scope 为何互斥）。

## brief.md / result.md / 审查轮文件 / acceptance.md

- **brief.md**：派发给 subagent 的任务书原文；审查轮追加输入附于文末，标 `## Round N input`。这是"当时到底说了什么"的唯一凭证，禁止事后修改已派发内容。
- **result.md**：执行摘要（做了什么/改了什么）、产物路径清单、DoD 自检对照、执行者声明的不确定项。**主控从 subagent 返回的文本中提取该摘要，并逐字落盘**——留痕是子任务间唯一可靠交接媒介，摘要在盘上，不只在对话里。
- **round-N-red.md / round-N-blue.md**：格式见 review-protocol.md。
- **acceptance.md**：格式见 review-protocol.md"验收门禁"。
- **final-report.md** 由主控（编排者）撰写：主控不执行子任务，但报告的汇总、如实呈现与留痕搬运属于事务性工作，由主控落盘。

## final-report.md

结构：

1. 目标原文与最终达成判定
2. 编排概览：子任务数、轮次统计（平均/最大）、模型档位分布
3. 各子任务结论表：ID | 结论 | 轮次 | 遗留问题
4. 全局验证结果：构建 + 全量测试的命令与退出码
5. 遗留问题：P2 清单、未决问题、escalated 的处置结果
6. 产物清单：交付物路径
7. 过程回溯索引：留痕目录结构说明（供事后审计）
