---
name: cangjie-lib-analyzer
description: 深度分析仓颉（Cangjie）库/项目并生成证据可追溯的 Markdown 说明文档，覆盖独立 cjpm 工程与鸿蒙混编模块。当用户给出仓颉项目/库路径、要求分析某个 .cj 库或包、问库的用途/组织结构/公开类型/类型关系/底层能力时使用。Triggers 仓颉, Cangjie, .cj, cjpm.toml, cjc, 库分析, 库说明, 分析这个库, 分析项目, 公开类型, 类型关系, 底层能力.
---

# Cangjie Lib Analyzer

深度分析一个仓颉库，产出**可审计、可追溯**的详细说明文档。输入压缩为一个路径，其余全部自动探索；多子代理协作，迭代式对抗审查，所有结论落到证据。**主控只编排**：scout 产出上下文，主控写编排表与 brief，证据/初稿/审查/报告由子代理写盘并只回 ≤10 行摘要。

**本 skill 自带编排协议，不引用其他 skill。** 编排规则（档位、角色、质量门、收敛表、摘要契约、失败处置）见 [references/orchestration.md](references/orchestration.md)；本文件只定义领域特有部分（仓颉工程探测、证据等级 A–F 与卡片格式、报告骨架、角色清单）。

两套分级轴不同，不得混用：本 skill 用**证据等级 A–F**（唯一权威定义在 [references/evidence-protocol.md](references/evidence-protocol.md)），审查用**问题严重度 P0/P1/P2**。报告正文引用证据用 `[E##]`，审查清单用 `R<N>-Q<##>`。

## 输入契约

| 参数 | 必需 | 说明 |
|---|---|---|
| `PROJECT_PATH` | 是 | 仓颉项目/库的本地路径（唯一必需输入） |
| `OUTPUT_PATH` | 否 | 未给时默认为与 `PROJECT_PATH` 同级的 `<项目名>-analysis/` 目录（`<项目名>` = 规范化后 PROJECT_PATH 的末级目录名，即时可得；不用 cjpm.toml 的 lib_name——那要等 Phase 0 才能产出） |
| `MAX_ROUNDS` | 否 | 质量门整轮上限（一轮 = 审查 + 修复），默认 1；首轮 P0 才允许加 1 轮；验证命令重跑另有上限 |
| `DEPTH` | 否 | `完整`（默认）：5–12 个子代理，质量门 + 证据审计；`概览`：3–5 个子代理，合并源码考古/关系建模/场景分析，跳过宏/扩展/内部机制深挖，单轮质量门 |

- `OUTPUT_PATH` 目录已存在（同一库重跑）→ 追加 `-<yyyymmdd-HHmm>` 后缀；父目录不可写 → 回退当前工作区并在 `scope.md` 记录。
- `PROJECT_PATH` 未给：在当前工作区找含 `cjpm.toml` 的目录；多个候选列出请求确认；唯一则直接继续。
- 除此之外**不要询问用户**（质量门不收敛时的止损选项除外），其余信息一律自动探索推导（库名、版本、commit、文档位置、仓库地址等由 Phase 0 产出）。

## 执行流程

### Phase 0 — Scout（只读，主控不碰源码）

派 1 个只读 scout：

- 运行 `python <技能目录>/scripts/scan_project.py <PROJECT_PATH> -o <OUTPUT_PATH>/meta.json`（主控在 brief 中给出脚本绝对路径；不可达或按 [references/discovery.md](references/discovery.md) 手工扫描）；
- 读项目约束、公开入口、版本信息；
- 写 `meta.json`、`scope.md`、`context-profile.md`（1 页：概览 / 公开入口 / 版本冲突 / 构建验证命令 / 建议切片 / 证据来源限制）；
- 返回 ≤10 行摘要 + 路径。

主控只读 `context-profile.md` + 摘要，不读源码、不读 `meta.json` 全文。主控写 `run.md`（目标、档位、输出路径、任务表占位）。

### Phase 1 — 编排表（主控的编排产物）

主控基于 scout 的 1 页 profile 写：

- `orchestration.md`：ID / 角色 / 职责 / 输入 / write-scope / 依赖 / 完成标准；
- `briefs/<ID>.md`：按 [references/subagent-templates.md](references/subagent-templates.md) 实例化。

主控只写 `run.md`、`orchestration.md`、`briefs/`；不写 meta/scope/context-profile/evidence/draft/reviews/final。

- 子代理 scope 必须互斥，避免重复阅读。
- **不委派给主控自己**：Phase 0–5 的具体产物都由子代理写；主控只做编排、读摘要、记状态。
- 并行策略：侦察、源码、文档、网络可并行；类型关系依赖源码；底层能力依赖源码+网络；初稿依赖全部；审查依赖初稿。

### Phase 2 — 证据收集（子代理写自己的文件）

- 源码/文档/网络/关系/底层/场景 researcher 并行；每个只写 `evidence/<ID>.md`，返回 ≤10 行摘要。
- 全部完成后，merger 读 `evidence/*.md`，去重、标冲突、编号 `[E##]`，写 `evidence.md`，返回 ≤10 行计数/冲突/缺口摘要。
- 主控只读摘要，不读 `evidence/*.md` 或 `evidence.md`。

### Phase 3 — 初稿（writer 写）

writer 读 `meta.json`、`evidence.md`、`context-profile.md`，写 `draft.md`（包依赖图、类型关系图、底层能力表、公开类型清单），关键结论引用 `[E##]`；返回 ≤10 行摘要。主控只读摘要，不读 `draft.md`。

### Phase 4 — 质量门（红/蓝/审计）

按 [references/orchestration.md](references/orchestration.md) §3 与 [references/red-blue-team.md](references/red-blue-team.md)：

- Red 读 `draft.md` + `evidence.md`，写 `reviews/round-N-red.md`，返回 ≤10 行 P0/P1。
- Blue 由 writer 续做，修 `draft.md`，写 `reviews/round-N-blue.md`，返回 ≤10 行处置摘要。
- Auditor 读 draft/evidence/red/blue，写 `reviews/round-N-audit.md`，返回 7 条收敛表逐行 pass/fail。
- 主控只读 P0/P1 + 收敛核对摘要；默认 1 轮，首轮 P0 才加 1 轮；仍不收敛 → 问用户（接受缺口 / 放弃），`final.md` 写未决问题。

### Phase 5 — 最终输出（reporter 写）

reporter 读 `draft.md`（当前最新版）、`evidence.md`、审查记录、[references/report-skeleton.md](references/report-skeleton.md)，写 `final.md` + `final-summary.md`（≤10 行），未决问题写入 `final.md` 的“未决问题”章节；返回摘要。主控只读 `final-summary.md`，交付路径。

## 硬性规则

1. **证据优先**（等级 A–F 定义见 [references/evidence-protocol.md](references/evidence-protocol.md)，此处为唯一引用处）：源码 > 官方文档/注释 > 测试/示例/构建配置 > 网络官方 > 网络社区 > 推断。源码与文档冲突时以源码为准，并报告差异与可能版本原因。
2. 关键结论必须有 A/B 级证据；推断标 `[推断]`；不确定标 `[未知]` / `[待验证]`。
3. **严禁编造** API、类型、关系、底层依赖、URL。
4. 网络资料必须记录 URL + 访问日期 + 对应版本/commit；优先官方文档、官方仓库、release note。**网络不可用**：跳过网络研究员，仅能由 D/E 级支撑的结论标 `[待验证]`，在 `scope.md` 与 `final.md` 未决问题中记录"网络受限"，不得编造 URL 或访问日期。
5. 公开 API 优先；私有 API 仅在解释内部机制时提及并明确标记。
6. **只读分析 + write-scope**：除 `<OUTPUT_PATH>/` 外不得写任何文件，不修改被分析项目源码。**每个子代理只写自己的 write-scope**（见 [references/orchestration.md](references/orchestration.md) §2）；并行子代理不得写同一文件。主控只写 `run.md` / `orchestration.md` / `briefs/`，不写 meta/scope/context-profile/evidence/draft/reviews/final。运行构建/测试前先说明命令与风险，环境不可用则不臆造结果。
7. 输出中文，API/类型/包名保留原文。
8. 最终报告必须区分：事实、推断、未知、建议。
9. **路径分隔符统一用 `/`**（即使在 Windows 上）：meta.json、报告正文、任务书里的路径一律正斜杠，保证跨平台可读与 `grep` 可用。
10. **编排自包含**：本 skill 使用自己的 [references/orchestration.md](references/orchestration.md)，不引用其他 skill。证据等级 A–F 与问题严重度 P0/P1/P2 是两套轴，不要混用。
11. **上下文防火墙**：主控只读 `context-profile.md`（1 页）、每条 ≤10 行摘要、门禁 ≤10 行结论、路径；不读源码、`meta.json` 全文、`evidence/`、`evidence.md`、`draft.md`、`reviews/`、`final.md`。

## 大库分批

- 源码考古员按包（`package` 声明）或顶层目录切片，每个子代理 TARGETS ≤ 50 个 `.cj` 文件；超出则增加并行子代理（大库 8–12 个子代理的主要来源）。
- researcher 各写 `evidence/<ID>.md`；merger 负责合并去重（每批 ≤ 30 张），主控只读 merger 的 ≤10 行摘要。
- `draft.md`/`final.md` 过长时按模块分章：顶层概览 + 分模块详表（writer / reporter 处理，见 report-skeleton.md）。

## 产出物

```text
<OUTPUT_PATH>/
├── run.md                 # 主控：目标/档位/任务表/摘要/门禁结论/链接
├── orchestration.md       # 主控：编排表
├── briefs/<ID>.md         # 主控
├── context-profile.md     # scout
├── meta.json              # scout
├── scope.md               # scout
├── evidence/<ID>.md       # researchers
├── evidence.md            # merger（编号 [E##]）
├── draft.md               # writer（blue 原地修订）
├── reviews/
│   ├── round-1-red.md     # 红队问题清单
│   ├── round-1-blue.md    # 蓝队处置记录
│   ├── round-1-audit.md   # 证据审计抽查
│   └── ...
├── final.md               # reporter
└── final-summary.md       # reporter（≤10 行）
```

## Subagent 平台适配

平台适配、任务书自足性的规则见 [references/orchestration.md](references/orchestration.md) §5–§7。本领域的要点：

- **宿主已有原生编排时交出调度**：若平台提供子代理派发/任务依赖图/状态化工作流，按平台原语派发 —— 本 skill 只出角色清单、证据判据与任务书，不再自建 DAG、波次与状态机。
- 有 subagent 机制时按 `orchestration.md` 派发；红队/证据审计必须是独立子代理，禁止复用写稿上下文。
- **任务书自足性**：必须把 `evidence-protocol.md` 的等级表与卡片格式、`orchestration.md` §4 的收敛表、P0/P1/P2 分级、write-scope 与摘要契约**全文内联**进 prompt（或替换为绝对路径）。不要写“见某个 skill 文件”，子代理找不到那个目录。
- 所有中间产物落盘（文件驱动），不依赖聊天记忆。子代理只写自己的 write-scope；主控只读摘要、写 run.md/orchestration.md/briefs。
- **无 subagent 机制 → 不要用本 skill**：主控无法只编排，硬跑会退化成“主控自己写完整报告”。

## 启动指令

收到 `PROJECT_PATH` 后直接进入 Phase 0（scout）；scout 完成后输出执行计划与 `context-profile` 摘要并继续，不等待确认。若缺少关键输入（路径不存在/多个候选），只问一个最必要的问题。

首次输出附一行档位声明（便于用户对账）：

```text
编排：完整（主控只编排 / 5–12 子代理 / 质量门）
理由：<本库的规模与并行切片数，一句话>
```

`DEPTH=概览` 时改为 `编排：概览（主控只编排 / 3–5 子代理 / 单轮质量门），理由：合并角色、跳过宏/扩展深挖`。
