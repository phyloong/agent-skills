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

**但先检查平台是否已有权威状态源**（见 [platform-native.md](platform-native.md) §2）：Claude Tasks 落盘在 `~/.claude/tasks/`、codex 有 goals。此时**不要复制任务状态**——只记平台没记的东西：

```json
{
  "platform_state": {
    "authority": "claude-tasks",
    "location": "~/.claude/tasks/",
    "note": "任务状态、依赖与完成判定以平台为准，本文件不镜像"
  },
  "profile": "full",
  "model_mapping": { "reasoning": "…", "standard": "…", "fast": "…" },
  "budget": { "dispatches": 9, "limit": 30 }
}
```

两份状态同时存在且不一致时，**以平台为权威**，把本地那份降级为"判据与裁决记录"，不要试图双向同步。

## 目录结构（随档位分级）

留痕粒度是档位的一部分（[../SKILL.md](../SKILL.md) §6）。**先确认本 run 的档位，再按对应结构落盘** —— 不要给 light 档建一棵树。

### light（默认不留痕）

需要跨会话续做、或用户要求复盘时才写单文件：

```text
<TRACE_ROOT>/<run-id>/run.md
# 目标 / 实际改动（文件:行）/ 验证命令与退出码 / 遗留
```

### standard（扁平）

```text
<TRACE_ROOT>/<run-id>/
├── manifest.json                     # profile=standard；平台无原生任务状态时才记任务表（见上）
└── tasks/
    └── <ID>.md                       # 单文件三节：## brief / ## result / ## review
```

三节必须按此标题命名并保持来源可辨：`## brief` 是当时发给子代理的原文，`## result` 来自执行子代理的返回，`## review` 来自审查子代理的返回。**不得把审查内容与执行结果混写在同一段** —— 混写后无法核验"审查是否独立于执行"。

standard 档若 DoD 全机械、不设 审查位（[../SKILL.md](../SKILL.md) §0），`## review` 节写"无 审查位：DoD 全机械，验证见下"并附命令与退出码，不要留空节 —— 空节会被门禁当成"未审查"。

### full（完整树）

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
  "profile": "full",
  "profile_reason": "涉及结算路径，失败不可逆；3 个模块可并行",
  "profile_history": [
    { "ts": "2026-09-29T11:43:53+08:00", "from": "standard", "to": "full", "signal": "规划时发现 7 个并行切片，超出 standard 上限" }
  ],
  "status": "running | completed | failed | aborted",
  "max_rounds": 3,
  "budget": { "dispatches": 14, "limit": 30 },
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

**standard 档的 manifest**：`run_id` / `goal` / `profile` / `status` / `tasks`（每项含 `status`、`rounds`、`model_tier`）。`model_mapping` 与 `budget` 可省（档位到模型的两次对应，standard 档直接写在 `model_tier` 里够用）；**发生升档时必须记 `profile_history`** —— 硬性规则 3 要求升档留信号，这一条不因省字段而失效。full 档则全部填写。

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

> 本文件是 **full 档**的产物。standard 档只取与本次相关的 4–8 条（语言与风格、验证命令、目录惯例、禁区），写成正式档案反而增加派发成本；light 档直接读 AGENTS.md / CLAUDE.md 相关段落，不落盘。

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

**仅 full 档产出。** standard 档的交付回复包含"结果 + 验证记录"即可；light 档直接答复。

结构：

1. 目标原文与最终达成判定
2. 编排概览：子任务数、轮次统计（平均/最大）、模型档位分布
3. 各子任务结论表：ID | 结论 | 轮次 | 遗留问题
4. 全局验证结果：构建 + 全量测试的命令与退出码
5. 遗留问题：P2 清单、未决问题、escalated 的处置结果
6. 产物清单：交付物路径
7. 过程回溯索引：留痕目录结构说明（供事后审计）
