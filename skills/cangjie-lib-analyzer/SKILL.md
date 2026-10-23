---
name: cangjie-lib-analyzer
description: 深度分析仓颉（Cangjie）库/项目并生成证据可追溯的 Markdown 说明文档，覆盖独立 cjpm 工程与鸿蒙混编模块。当用户给出仓颉项目/库路径、要求分析某个 .cj 库或包、问库的用途/组织结构/公开类型/类型关系/底层能力时使用。Triggers 仓颉, Cangjie, .cj, cjpm.toml, cjc, 库分析, 库说明, 分析这个库, 分析项目, 公开类型, 类型关系, 底层能力.
---

# Cangjie Lib Analyzer

深度分析一个仓颉库，产出**可审计、可追溯**的详细说明文档。输入压缩为一个路径，其余全部自动探索；多子代理协作，迭代式对抗审查，所有结论落到证据。

**本 skill 只定义领域特有部分**（仓颉工程探测、证据等级 A–F 与卡片格式、报告骨架、角色清单）。编排机制不在此重述，一律复用 `subagent-orchestration`：

| 编排关注点 | 权威定义处（派发任务书时须全文内联） |
|---|---|
| **编排档位与伸缩**（本项目固定 `full`，`概览` 模式对应 `standard`） | `subagent-orchestration/SKILL.md` 的 §0 判档 + `subagent-orchestration/references/scaling.md` |
| 任务书骨架、自足性要求、角色指令要点 | `subagent-orchestration/references/prompt-templates.md` |
| 红蓝轮次流程、P0/P1/P2 分级、**通用收敛判定表**、escalate | `subagent-orchestration/references/review-protocol.md` |
| 派发自检、偏离/互踩/缺件/僵局的处置 | `subagent-orchestration/references/failure-modes.md` |
| 模型档位与升降规则 | `subagent-orchestration/SKILL.md` 的「模型路由」章 |

两套分级轴不同，不得混用：本 skill 用**证据等级 A–F**（唯一权威定义在 [references/evidence-protocol.md](references/evidence-protocol.md)），编排器用**问题严重度 P0/P1/P2**。报告正文引用证据用 `[E##]`，审查清单用 `R<N>-Q<##>`。

## 输入契约

| 参数 | 必需 | 说明 |
|---|---|---|
| `PROJECT_PATH` | 是 | 仓颉项目/库的本地路径（唯一必需输入） |
| `OUTPUT_PATH` | 否 | 未给时默认为与 `PROJECT_PATH` 同级的 `<项目名>-analysis/` 目录（`<项目名>` = 规范化后 PROJECT_PATH 的末级目录名，即时可得；不用 cjpm.toml 的 lib_name——那要等 Phase 0 才能产出） |
| `MAX_ROUNDS` | 否 | 对抗审查的整轮上限（一轮 = 审查 + 其后的修复），默认 3；验证命令重跑另有上限，不占用此预算 |
| `DEPTH` | 否 | `完整`（默认）：全量角色，固定编排器的 `full` 档；`概览`：合并源码考古/关系建模/场景分析为更少子代理，跳过宏/扩展/内部机制深挖，对应编排器的 `standard` 档（单轮审查、MAX_ROUNDS 默认 2） |

- `OUTPUT_PATH` 目录已存在（同一库重跑）→ 追加 `-<yyyymmdd-HHmm>` 后缀；父目录不可写 → 回退当前工作区并在 `scope.md` 记录。
- `PROJECT_PATH` 未给：在当前工作区找含 `cjpm.toml` 的目录；多个候选列出请求确认；唯一则直接继续。
- 除此之外**不要询问用户**，其余信息一律自动探索推导（库名、版本、commit、文档位置、仓库地址等由 Phase 0 产出）。

## 执行流程

### Phase 0 — 自动探索（必须先做，不得跳过）

创建 `<OUTPUT_PATH>`，按 [references/discovery.md](references/discovery.md) 清单扫描项目，产出 `<OUTPUT_PATH>/meta.json`。可选加速：`python <技能目录>/scripts/scan_project.py <PROJECT_PATH> -o <OUTPUT_PATH>/meta.json` 生成草稿，再按 discovery.md 语义补充（公开入口、版本冲突、扫描警告复核等）。

- **版本冻结**：发现多个版本/分支混用迹象时，冻结到当前 HEAD commit 并记录到 `version_conflicts`。
- 输出《范围声明》写入 `scope.md`：分析什么、不分析什么、目标版本、证据来源、环境限制（如无网络）。

### Phase 1 — 编排 Subagent

基于 Phase 0 结果生成《Subagent 编排表》，**实例化后写入 `<OUTPUT_PATH>/orchestration.md`**（单 Agent 降级模式下这是跨上下文的唯一蓝图）：

| 子代理 | 职责 | 输入 | 输出 | 依赖 | 并行/串行 | 完成标准 |
|---|---|---|---|---|---|---|

按 [references/subagent-templates.md](references/subagent-templates.md) 实例化各角色任务书。默认角色（小库 3–4 个，大库 8–12 个）：库侦察员、源码考古员、文档解析员、网络研究员、类型关系建模师、底层能力侦探、用途与场景分析师，以及审查阶段的红队/蓝队/最终编辑（可选证据审计员）。

- 子代理 scope 必须互斥，避免重复阅读。
- 若某子任务主 Agent 能快速完成，不必委派。
- 并行策略：侦察、源码、文档、网络可并行；类型关系依赖源码；底层能力依赖源码+网络；初稿依赖全部；审查依赖初稿。

### Phase 2 — 并行证据收集

按 [references/evidence-protocol.md](references/evidence-protocol.md) 的证据卡片格式收集，主 Agent 分批汇总去重写入 `evidence.md`。冲突不掩盖，标记 `[冲突 …，待验证]`。

### Phase 3 — 建模与初稿

生成包依赖图、类型关系图（Mermaid，无法成图则用文字关系表）、底层能力表、公开类型清单，写 `draft.md`。所有关键结论引用证据编号 `[E##]`。

### Phase 4 — 迭代对抗审查

按 [references/red-blue-team.md](references/red-blue-team.md) 循环（轮次流程、P0/P1/P2 分级与**通用收敛判定表**复用 `subagent-orchestration/references/review-protocol.md`；本领域在该表后追加第 5–7 行，见 red-blue-team.md「收敛附加条件」，两处合起来才完整）：红队独立审查 → 蓝队逐条修复补证（原地更新 `draft.md`）→ 证据审计抽查 → 按完整收敛表逐项核对。达到 `MAX_ROUNDS` 仍未收敛 → 按编排器的 escalate 流程处置（冻结下游、呈报未决问题与选项），并把剩余问题写入 `final.md` 的"未决问题"章节，不硬编。

### Phase 5 — 最终输出

按 [references/report-skeleton.md](references/report-skeleton.md) 写 `final.md`，附证据索引、审查日志摘要、未决问题、后续验证建议。

## 硬性规则

1. **证据优先**（等级 A–F 定义见 [references/evidence-protocol.md](references/evidence-protocol.md)，此处为唯一引用处）：源码 > 官方文档/注释 > 测试/示例/构建配置 > 网络官方 > 网络社区 > 推断。源码与文档冲突时以源码为准，并报告差异与可能版本原因。
2. 关键结论必须有 A/B 级证据；推断标 `[推断]`；不确定标 `[未知]` / `[待验证]`。
3. **严禁编造** API、类型、关系、底层依赖、URL。
4. 网络资料必须记录 URL + 访问日期 + 对应版本/commit；优先官方文档、官方仓库、release note。**网络不可用**：跳过网络研究员，仅能由 D/E 级支撑的结论标 `[待验证]`，在 `scope.md` 与 `final.md` 未决问题中记录"网络受限"，不得编造 URL 或访问日期。
5. 公开 API 优先；私有 API 仅在解释内部机制时提及并明确标记。
6. **只读分析**：除 `<OUTPUT_PATH>/` 与主控自己的留痕目录外不得写任何文件，不修改被分析项目源码；**子代理一律不写文件**——其产物（证据卡片、问题清单、处置记录）以文本返回，由主 Agent 落盘，避免多个并行子代理争抢同一文件。运行构建/测试前先说明命令与风险，环境不可用则不臆造结果。
7. 输出中文，API/类型/包名保留原文。
8. 最终报告必须区分：事实、推断、未知、建议。
9. **路径分隔符统一用 `/`**（即使在 Windows 上）：meta.json、报告正文、任务书里的路径一律正斜杠，保证跨平台可读与 `grep` 可用。
10. **与 subagent-orchestration 的关系**：本 skill 是领域实例（仓颉库分析），`subagent-orchestration` 是通用编排器。两者的分级轴不同——本 skill 用证据等级 A–F（唯一定义在 evidence-protocol.md），编排器用问题严重度 P0/P1/P2；不要混用。编排器有、本 skill 未覆盖的通用环节（项目约束档案、模型档位路由、失败模式处置）按需参考，但不强制引入，避免本 skill 的结构随之漂移。

## 大库分批

- 源码考古员按包（`package` 声明）或顶层目录切片，每个子代理 TARGETS ≤ 50 个 `.cj` 文件；超出则增加并行子代理（大库 8–12 个子代理的主要来源）。
- 子代理按证据卡片交付，主 Agent **分批**合并入 `evidence.md`（每批 ≤ 30 张），不要一次性吞下全部子代理输出。
- `draft.md`/`final.md` 过长时按模块分章：顶层概览 + 分模块详表（见 report-skeleton.md）。

## 产出物

```text
<OUTPUT_PATH>/
├── meta.json              # Phase 0 元信息
├── scope.md               # 范围声明
├── orchestration.md       # Subagent 编排表（实例化后落盘）
├── evidence.md            # 证据库（编号 [E##]）
├── draft.md               # 初稿（蓝队原地修订，始终为最新版）
├── reviews/
│   ├── round-1-red.md     # 红队问题清单
│   ├── round-1-blue.md    # 蓝队处置记录
│   ├── round-1-audit.md   # 证据审计抽查
│   └── ...
└── final.md               # 最终报告
```

## Subagent 平台适配

平台适配、降级模式、任务书自足性的通用规则见 `subagent-orchestration/SKILL.md`「平台适配」章与 `subagent-orchestration/references/prompt-templates.md`。本领域的要点：

- **宿主已有原生编排时交出调度**：若平台提供子代理派发/任务依赖图/状态化工作流（见 `subagent-orchestration/references/platform-native.md`），按编排器的"判据提供者"形态行事 —— 本 skill 只出角色清单、证据判据与任务书，不再自建 DAG、波次与状态机。
- 有 subagent 机制时按编排器逻辑派发；红队/蓝队必须是独立子代理，禁止复用写稿上下文；模型档位按编排器「模型路由」章选定。
- **任务书自足性**：必须把 `evidence-protocol.md` 的等级表与卡片格式**全文内联**进 prompt（或替换为绝对路径）。同理，引用的编排器协议要点（收敛判定表、分级定义）也要内联 —— 不要只写"见 subagent-orchestration"，子代理找不到那个目录。
- 所有中间产物落盘（文件驱动），不依赖聊天记忆。子代理不写文件，以文本返回由主 Agent 落盘。

## 启动指令

收到 `PROJECT_PATH` 后直接进入 Phase 0；Phase 0 完成后立即输出执行计划与 meta.json 摘要并继续，不等待确认。若缺少关键输入（路径不存在/多个候选），只问一个最必要的问题。

首次输出附一行档位声明（格式与编排器 §11 一致，便于用户对账）：

```text
编排档位：full（完整深度分析）
理由：<本库的规模与并行切片数，一句话>
```

`DEPTH=概览` 时改为 `编排档位：standard（概览模式），理由：合并角色、跳过宏/扩展深挖`。
