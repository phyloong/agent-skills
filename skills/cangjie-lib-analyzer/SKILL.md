---
name: cangjie-lib-analyzer
description: 深度分析仓颉（Cangjie）库/项目并生成可审计的详细说明文档。当用户提供仓颉项目或库的路径、要求分析某个 .cj 库/包时使用：产出库用途、组织结构、公开类型清单、类型关系图、底层能力依赖等，自动探索源码/文档/网络资料，多子代理协作 + 迭代式对抗审查（红队/蓝队），输出证据可追溯的 Markdown 报告。覆盖独立仓颉工程（cjpm.toml + src/）与鸿蒙混编模块（src/main/cangjie/、cangjieOptions、lib<name>.so）两种形态。Triggers - 仓颉, Cangjie, .cj, cjpm.toml, cjc, 库分析, 库说明, 分析这个库, 分析项目, 库的用途, 公开类型, 类型关系, 底层能力, lib-analyzer.
---

# Cangjie Lib Analyzer

深度分析一个仓颉库，产出**可审计、可追溯**的详细说明文档。输入压缩为一个路径，其余全部自动探索；多子代理协作，迭代式对抗审查，所有结论落到证据。

## 输入契约

| 参数 | 必需 | 说明 |
|---|---|---|
| `PROJECT_PATH` | 是 | 仓颉项目/库的本地路径（唯一必需输入） |
| `OUTPUT_PATH` | 否 | 未给时默认为与 `PROJECT_PATH` 同级的 `<项目名>-analysis/` 目录（`<项目名>` = 规范化后 PROJECT_PATH 的末级目录名，即时可得；不用 cjpm.toml 的 lib_name——那要等 Phase 0 才能产出） |
| `MAX_ROUNDS` | 否 | 对抗审查最大轮次，默认 3 |
| `DEPTH` | 否 | `完整`（默认）：全量角色；`概览`：合并源码考古/关系建模/场景分析为更少子代理，跳过宏/扩展/内部机制深挖，MAX_ROUNDS 默认 2 |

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

按 [references/red-blue-team.md](references/red-blue-team.md) 循环：红队独立审查 → 蓝队逐条修复补证（原地更新 `draft.md`）→ 证据审计抽查 → 收敛判定。收敛条件全部满足才停（P0=0 且 P1=0、每个公开类型有 A/B 级证据、类型关系有源码引用、底层能力明确到包/API、无未标注推断）。达到 `MAX_ROUNDS` 仍未收敛 → 写入"未决问题"，不硬编。

### Phase 5 — 最终输出

按 [references/report-skeleton.md](references/report-skeleton.md) 写 `final.md`，附证据索引、审查日志摘要、未决问题、后续验证建议。

## 硬性规则

1. **证据优先**（等级 A–F 定义见 [references/evidence-protocol.md](references/evidence-protocol.md)，此处为唯一引用处）：源码 > 官方文档/注释 > 测试/示例/构建配置 > 网络官方 > 网络社区 > 推断。源码与文档冲突时以源码为准，并报告差异与可能版本原因。
2. 关键结论必须有 A/B 级证据；推断标 `[推断]`；不确定标 `[未知]` / `[待验证]`。
3. **严禁编造** API、类型、关系、底层依赖、URL。
4. 网络资料必须记录 URL + 访问日期 + 对应版本/commit；优先官方文档、官方仓库、release note。**网络不可用**：跳过网络研究员，仅能由 D/E 级支撑的结论标 `[待验证]`，在 `scope.md` 与 `final.md` 未决问题中记录"网络受限"，不得编造 URL 或访问日期。
5. 公开 API 优先；私有 API 仅在解释内部机制时提及并明确标记。
6. 只读分析：除 `<OUTPUT_PATH>/` 外不得写任何文件，不修改被分析项目源码；运行构建/测试前先说明命令与风险，环境不可用则不臆造结果。
7. 输出中文，API/类型/包名保留原文。
8. 最终报告必须区分：事实、推断、未知、建议。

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

- **Claude Code 等具备子代理机制的平台**：主 Agent 用 Agent/Task 工具派发，每个子代理一份任务书 prompt；红队/蓝队必须是独立子代理，禁止复用写稿上下文。
- **DevEco Code agent 等无子代理机制的平台**：按下方降级模式执行。
- **任务书自足性**：实例化任务书时，必须把 `evidence-protocol.md` 的等级表与卡片格式**全文内联**进 prompt（或替换为绝对路径）；不要给子代理留 `references/...` 相对路径引用——子代理不知道本 skill 的安装目录。
- 所有中间产物落盘（文件驱动），不依赖聊天记忆。

## 单 Agent 降级模式

每个角色用**全新上下文**依次执行任务书（新对话或清空上下文后加载任务书 + 相应落盘文件），产物全部落盘交接。红队尤其不能在写初稿的上下文里执行，否则会顺着初稿思路走，失去对抗性。

## 启动指令

收到 `PROJECT_PATH` 后直接进入 Phase 0；Phase 0 完成后立即输出执行计划与 meta.json 摘要并继续，不等待确认。若缺少关键输入（路径不存在/多个候选），只问一个最必要的问题。
