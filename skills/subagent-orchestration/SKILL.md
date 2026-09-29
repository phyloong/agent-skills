---
name: subagent-orchestration
description: 编排 subagents 协作完成目标：拆任务 DAG、并行派发、红蓝对抗审查、验收门禁放行、模型档位路由、全程留痕。当用户要求编排/拆分任务/多代理协作/多 agent 协作/对抗式审查/并行子任务，或希望用多个子代理执行一个复杂目标时使用。编排 subagent orchestration, multi-agent collaboration, task DAG, adversarial review, plan and execute.
---

# Subagent Orchestration

用户设定目标，主 Agent 编排 subagents 协作交付：规划拆分 + 依赖排序 → 分角色执行 → 红蓝对抗迭代审查 → 验收门禁放行；模型按子任务性质与难度路由；任务书按项目约束定制；全程留痕。本 skill 约束的是**编排逻辑**——各子任务的具体方法论由其实例化任务书携带，不在本文展开。

## 输入契约

| 参数 | 必需 | 说明 |
|---|---|---|
| `GOAL` | 是 | 用户目标（一句话到一段话均可） |
| `CONSTRAINTS` | 否 | 用户附加约束（技术栈、禁区、交付口径） |
| `MAX_ROUNDS` | 否 | 红蓝循环与验收重试共享的轮次预算，默认 3 |
| `TRACE_ROOT` | 否 | 留痕根目录，默认按工作区现状取 `.local/orchestration` 或 `.cache/orchestration`（选择规则见 [references/trace-format.md](references/trace-format.md)） |

- `GOAL` 模糊到无法拆分（缺对象/缺范围/自相矛盾）→ 只问一个最必要的问题；有合理缺省则按缺省继续，并把假设记入 context-profile。除此之外不询问用户。
- 代码开发类目标必须包含 Developer 与 Tester；纯调研/文档类目标可缺省这两个角色。

## 角色系统

| 角色 | 职责 | 必备性 | 默认档位 |
|---|---|---|---|
| Planner 规划 | 拆分子任务、按依赖关系排序（DAG）、划分 write-scope、为每个子任务定义 DoD 与角色/档位建议 | 必备 | reasoning |
| Researcher 调研 | 源码/文档/网络调研、方案比选，产出带来源分级的结论 | 含调研类子任务时 | standard |
| Developer 开发 | 实现类产出：代码、配置、脚本、文档 | 代码类目标必备 | standard |
| Tester 测试 | 设计并执行验证（测试用例、命令、复现步骤），产出可审计的验证记录 | 代码类目标必备；小任务可与 Developer 合并实例，但最终验证须以独立任务书执行 | standard |
| Red 红队 | 对抗式审查本子任务产物，只找茬不修改 | 每个子任务每轮必备 | reasoning |
| Blue 蓝队 | 逐条裁决红队意见并修复（执行角色的新实例，全新上下文） | 审查轮触发时 | 随被修复任务 |
| Acceptor 验收 | 独立对照 DoD 裁决 pass/fail，可运行验证命令 | 每个子任务必备 | standard |

**Red 与 Acceptor 不得为同一实例**：两者都必备，且必须来自不同的派发调用（不同上下文）。只派一个"审查+验收"子代理即违反独立性——它会用审查者的判断替验收者的判断背书，两重把关退化为一道。角色合并只允许发生在 Developer 与 Tester 之间，且合并后仍须由独立任务书执行最终验证。

主 Agent 是编排者：维护状态与留痕、路由模型、派发与收集结果，**不亲自执行子任务**（事务性留痕更新除外）。「不执行」指不承担交付物的实质产出（写代码、写报告正文、做调研、跑验收）；把子代理返回的摘要与裁决原文落盘属于交接事务，是主控的职责，不构成为执行。主控同样**不得预置任何审查结论**：留痕里的红队清单、蓝队处置、验收裁决必须整段来自对应 subagent 的输出，主控只做搬运与格式归位。

## 模型路由

**本 skill 定义且只定义档位。** 档位语义：`reasoning`（强推理）/ `standard`（均衡）/ `fast`（低成本快返）。档位到具体模型的对应关系不属于本 skill —— 它随平台与模型可用性漂移，写在这里必然过期。主控在派发时自行按当时的可用模型完成对应，并把"档位 → 实际模型 + 理由"记入 `manifest.json`。

真正需要维护的映射是：**本 skill 的档位 ↔ 各 Agent 平台自身的分级**（各平台对模型强弱的分档命名不一，但都自成一套）。主控在 Phase 0 建立这张表的一行，之后每个子任务只填档位，派发时按这一行查表：

| 本 skill 档位 | 平台分级的对应档（主控按本平台实际分级填写） | 派发时传入 |
|---|---|---|
| `reasoning` | 该平台的强推理档 | 该档的模型标识 |
| `standard` | 该平台的默认/均衡档 | 该档的模型标识 |
| `fast` | 该平台的轻量档 | 该档的模型标识 |

在角色默认档位基础上按信号升降：

| 复杂度信号 | 动作 |
|---|---|
| 算法密集 / 并发 / 安全敏感 / 跨模块架构改动 | 升 `reasoning` |
| 样板代码 / 已知位置的检索 / 格式化搬运 | 降 `fast` |
| 高危领域（安全、资金、数据完整性）的红队审查 | 升 `reasoning` |
| DoD 可机械验证且步骤明确（跑既有命令） | 可降 `fast` |
| 多轮不收敛 | 升一档重试一轮，仍不收敛再 escalate |

**派发时必须真的传参**：若平台的派发接口无法按任务指定模型，在 `manifest.json` 中显式记录"本平台不支持档位路由"，档位建议退化为任务书内的指令性提示（如要求 Researcher 控制检索深度），不得假装已路由。

**档位不是质量借口**：`fast` 只用于样板与搬运，关键结论的产出与审查一律 `standard` 起；不得用"档位低"解释未达 DoD。

## 执行流程

### Phase 0 — 项目理解（不得跳过）

扫描项目约束源：AGENTS.md / CLAUDE.md / README / CONTRIBUTING / lint 与构建配置 / 现有代码风格样本 / 目录惯例。产出 `00-context/context-profile.md`（必含章节见 [references/trace-format.md](references/trace-format.md)）：语言与风格、构建/测试/lint 命令、目录与命名惯例、提交规范、禁区与已知坑、与 GOAL 相关的既有实现（文件:行 级引用）。

context-profile 是后续**所有任务书定制化的唯一来源**——没有它，后续任何 subagent 都不得派发。

### Phase 1 — 规划（Planner 子代理）

Planner 任务书内联 GOAL、CONSTRAINTS 与 context-profile。产出 `01-planning/task-breakdown.md`：

- 子任务表：ID / 标题 / 角色 / 依赖 / write-scope / 档位建议（含理由）/ DoD
- 依赖图（`dependency-graph.mmd`，Mermaid）+ 静态波次划分

规划规则：

- 粒度上限 = 单角色单上下文一次交付；超过则继续拆。
- **DoD 必须可验证**（测试通过 / 命令退出码 / 产物存在且匹配模式），禁止"完成""优化"这类不可验收表述。
- **write-scope 相交的子任务必须建立依赖串行化**（防止并行互踩）。
- 依赖不得成环。

主控复核编排表（成环、DoD 缺失、角色缺位、并行冲突）→ 写入 `manifest.json` → 按 [references/failure-modes.md](references/failure-modes.md) 的 A 段自检通过后，实例化就绪子任务的任务书。

### Phase 2 — 波次执行与验收门禁

**就绪即派发**：`ready = {t | t.status = pending ∧ t 的全部前驱 = accepted}`。就绪任务在同一消息中并行派发（无子代理平台按降级模式顺序执行）。不必等同波任务全部完成——依赖满足即放行。

单个子任务生命周期（状态机全程记入 `tasks/<ID>-<slug>/status.json`）：

1. **派发**：按 [references/prompt-templates.md](references/prompt-templates.md) 实例化任务书，原文落盘 `brief.md`。硬性要求：内联与该子任务相关的项目约束节选；子代理不知道本 skill 的安装目录，协议要点全文内联。派发时按模型路由表传 `model` 参数。
2. **执行** → 结果摘要与产物路径写 `result.md`。
3. **红蓝循环**（协议见 [references/review-protocol.md](references/review-protocol.md)，偏离/僵局的处置见 [references/failure-modes.md](references/failure-modes.md)）：红队审查 → 蓝队裁决修复 → 收敛判定（P0=0 且 P1=0）。未收敛进入下一轮；总轮次超 `MAX_ROUNDS` → `escalated`：冻结该依赖链并向用户呈报未决问题与选项，其余链路不受阻。
4. **验收**：Acceptor 独立对照 DoD 裁决，写 `acceptance.md`。fail → 验收缺口视同红队清单回流蓝队（共享轮次预算）；pass → `accepted`，主控更新 manifest 并重算就绪集。

**门禁铁律**：任何子任务未 `accepted`，其下游不得派发。无依赖路径的并行子任务互不等待。

### Phase 3 — 总验收与交付

Acceptor（新实例）对照 GOAL 做端到端验收：全部子任务 accepted？交付物整体满足目标？运行全局验证（构建 + 全量测试）。产出 `final-report.md`：目标、编排概览（子任务数/轮次统计/模型分布）、各子任务结论、遗留 P2 与未决问题、产物清单、留痕索引。存在 failed/blocked/escalated 子任务时如实呈现，不粉饰。

## 被领域 skill 引用

本 skill 是编排逻辑的唯一权威定义处。领域 skill（如 `cangjie-lib-analyzer`）需要多子代理编排时应**引用**本目录的协议文件，而不是各自复制一套判据。消费契约与分界线见 [references/README.md](references/README.md)：

- 通用（本 skill）：角色系统、任务书自足性、红蓝轮次、P0/P1/P2 分级、收敛判定、验收门禁、留痕 schema、失败模式处置。
- 领域（引用方）：读什么、产出什么结构、证据如何分级、领域特有探测清单。

引用时仍需把协议要点**全文内联**进子代理任务书——子代理不知道 skill 安装目录（见 [references/prompt-templates.md](references/prompt-templates.md)）。

## 提示词定制化（硬性规则）

发给任何 subagent 的任务书**必须**包含：

1. 子任务规格：目标、scope、输入、输出、DoD（来自编排表）。
2. **项目约束注入**：从 context-profile 中按相关性裁剪的"必须遵守"清单——不是全量粘贴，也不是空泛的"遵循项目规范"。
3. 上下文交接：上游子任务的 result.md 摘要与产物路径。
4. 输出契约：写哪个留痕文件、什么格式、产物落到工作区何处。

**禁止**：发送不含项目上下文的通用模板任务书；留 `references/...` 相对路径让子代理自己找；依赖聊天记忆传递上文。

## 留痕结构

```text
<TRACE_ROOT>/<run-id>/
├── manifest.json                     # 运行清单（机读，主控维护）
├── 00-context/
│   └── context-profile.md            # 项目约束档案（Phase 0）
├── 01-planning/
│   ├── task-breakdown.md             # 编排表 + 波次
│   └── dependency-graph.mmd          # 依赖图（Mermaid）
├── tasks/
│   └── <ID>-<slug>/                  # 每个子任务单独一个文件夹
│       ├── brief.md                  # 任务书原文（审查轮追加输入附于文末）
│       ├── result.md                 # 执行结果与产物路径
│       ├── review/
│       │   ├── round-N-red.md        # 红队问题清单
│       │   └── round-N-blue.md       # 蓝队处置记录
│       ├── acceptance.md             # 验收裁决
│       └── status.json               # 状态机记录
└── final-report.md                   # 总验收与交付报告（主控汇总落盘）
```

`<run-id> = <yyyymmdd-HHmm>-<goal-slug>`；同目标重跑追加 `-<序号>`（slug 为空时用 `run` 兜底，不得留悬空连字符）。文件格式详见 [references/trace-format.md](references/trace-format.md)；偏离、僵局、互踩的处置见 [references/failure-modes.md](references/failure-modes.md)。留痕是子任务间唯一可靠的交接媒介；状态变更先落盘再派发。

一律使用 `/` 作为路径分隔符（即使在 Windows 上）——留痕里的路径要能被跨平台 grep 与 diff。

## 硬性规则

1. **门禁铁律优先于一切效率考量**：下游派发的前置条件只有 `accepted`。
2. **DoD 前置**：验收只对照规划期定义的 DoD，Acceptor 不得事后发明标准。**规划期必须为每个子任务提供在目标环境中真实可执行的验证命令与前提**（如 `pwsh -File <脚本>`）；无法执行的验证不得写成 DoD，只能标"假定验证"并在验收表中据实标注未执行原因。
3. **红队、蓝队、验收相互独立**：全新上下文执行，禁止复用彼此或执行者的会话。
4. **角色纪律**：主控不执行子任务；红队不修改；蓝队不敷衍——"已修复"必须附可审计证据（diff、测试输出、命令退出码）。
5. **模型选择留痕**：每个子任务的档位与理由记入 manifest；**平台可指定模型时必须真的传参**，不可指定则记录降级说明。档位是本 skill 的抽象，具体模型的对应关系由主控按当时可用模型决定，不写死在文档里。
6. **并行安全**：并行子任务 write-scope 必须互斥（Planner 保证，主控复核）；事后发现互踩按 failure-modes.md 的 C 段处置并补依赖边。
7. **文件驱动**：一切状态与中间产物落盘，不依赖聊天记忆。派发前读盘、执行后写盘；审查轮开始前 `brief.md` 与 `result.md` 必须已存在。
8. **如实传播失败**：failed/blocked 传播给下游并记录；escalate 是"呈报选项等决策"，不是静默放弃。
9. **越界即不完成**：子代理改动 write-scope 之外的文件，一律不进入红蓝与验收，按 failure-modes.md 的 B 段处置。
10. **留痕路径一律 `/` 分隔**（含 Windows）：留痕文件的可审计性依赖跨平台 `grep` 与 `diff`，反斜杠路径在另一平台读不出。领域 skill 的落盘文件同样适用——凡写入留痕或供 grep 的路径字段（含各 skill 自己产出的 JSON 元信息），一律正斜杠，不要直接落 `str(path)`。
11. **对抗审查不接受"软性完成"**：进入验收前必须通过[落盘门禁自检](references/enforcement.md)（brief/result/red/blue 齐备且非空、红队清单有编号问题或逐维度检查记录）。审查文件必须来自独立子代理的返回内容，主控只做搬运 —— 主控自己写红队清单等于消灭对抗性。缺件即回退上一步，不得跳过。

## 平台适配

- **有 subagent 机制**（Claude Code Task / CodeBuddy Agent / OpenCode task 等）：就绪任务在同一消息中并行派发；按本 skill 档位与平台分级的对应关系选定模型并传入派发接口。
- **无 subagent 机制**：降级为顺序执行——每个角色用全新上下文依次执行任务书（新会话或清空上下文后加载任务书 + 相应落盘文件），产物落盘交接。失去并行能力，但门禁、对抗审查与留痕全部保留。
- 红队尤其不能在执行者的上下文里运行，否则会顺着执行思路走，失去对抗性。

## 启动指令

收到 GOAL 后直接进入 Phase 0；Phase 1 完成后输出执行计划摘要（编排表 + 波次 + 模型分配）并立即开始派发，不等待确认。仅在 GOAL 不可拆分地模糊、或触发 escalate 时打扰用户。

**首次输出必须包含模式声明**（用户据此对账 skill 是否真的生效）：

```text
编排模式：已启用（角色/门禁/留痕）；对抗审查：红队每轮必备
```

若用户没看到这行，说明 skill 未真正加载 —— 提示用户显式点名（`/subagent-orchestration` 或"用 subagent-orchestration 跑这个目标"）。

## 本 skill 被加载的可靠性

skill 的自动触发**不可靠**：Claude Code 在 skill listing 超出预算（上下文窗口的 1%）时会从最少使用的开始丢弃 `description`，关键词一丢就不再匹配。因此：

- 需要编排时**显式点名**（见 [references/enforcement.md](references/enforcement.md) §2）。
- 不要假设"写了规则就会被执行"—— 对抗审查的强制性靠 **落盘门禁自检**（enforcement.md §3）兜底，而不是靠文档里的措辞。
