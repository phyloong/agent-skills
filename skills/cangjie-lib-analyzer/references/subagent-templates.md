# 子代理任务书模板（仓颉库分析领域特化）

主 Agent 在 Phase 1 按本模板为每个子代理实例化任务书，实例化结果写入 `orchestration.md` 并用于派发。scope 必须互斥。

**任务书通用骨架、自足性要求、各角色指令要点不在本文件重述** —— 见 `subagent-orchestration/references/prompt-templates.md`。本文件只提供本领域的角色清单与占位符；实例化时把骨架与该子代理相关的领域字段（证据卡片格式、scope、完成标准）合并成一份自足 prompt。

**自足性要求**：子代理只知道 prompt 内容，不知道本 skill 的安装目录。模板中的 `{{EVIDENCE_PROTOCOL}}`、`{{RED_BLUE_SPEC}}` 占位符由主 Agent 实例化时替换为协议**全文内联**或绝对路径；不得留 `references/...` 相对路径。

## 通用任务书模板

```text
你是“{{ROLE}}”子代理，服务于仓颉库 {{LIB_NAME}} 的深度分析。
只负责 {{SCOPE}}，不要越界写完整报告。

输入：
- 项目路径：{{PROJECT_PATH}}
- 目标文件/目录：{{TARGETS}}
- meta.json：{{META}}
- 上游证据：{{UPSTREAM_EVIDENCE}}

职责：{{RESPONSIBILITIES}}

输出（结构化证据卡片，编号栏写 T-<角色>-<序号> 占位）：
- findings：claim / level / evidence / confidence / notes
- type_inventory（如适用）：类型名、种类、可见性、包、成员、证据
- relations（如适用）：源、目标、关系、证据
- open_questions
- recommended_next_steps

完成标准：{{DONE_CRITERIA}}

{{EVIDENCE_PROTOCOL}}
```

## 默认角色与 scope

| # | 角色 | scope | 完成标准 |
|---|---|---|---|
| 1 | 库侦察员 | 目录、包、构建、依赖、公开入口（含 `public import` 重导出） | meta.json 完整，公开入口明确 |
| 2 | 源码考古员 | 所有公开类型（class/interface/struct/enum/extend/type 别名）、顶层函数、宏（macro package）、全局变量、可见性、成员（prop/init/operator/static） | 公开类型清单无遗漏，每条附 `文件:行` |
| 3 | 文档解析员 | README、docs、注释、CHANGELOG、示例 | 文档声明与源码可交叉验证 |
| 4 | 网络研究员 | 官方文档、远程仓库、issue、release、版本差异 | 每条附 URL + 访问日期 + 版本 |
| 5 | 类型关系建模师 | 继承、实现、组合、依赖、扩展（孤儿规则校验）、宏生成 | 关系图 + 每条关系源码引用 |
| 6 | 底层能力侦探 | 标准库（core 隐式 vs std.* 显式）、运行时、第三方包、FFI、OS、并发、序列化、宏（std.ast）、平台包（`ohos.*`，混编时） | 每项明确到包/API |
| 7 | 用途与场景分析师 | 问题域、典型用法、边界、反例 | 每个场景有证据或标 `[推断]` |
| 8 | 红队审查员 | 见 {{RED_BLUE_SPEC}} | 问题清单按 P0/P1/P2 分级 |
| 9 | 蓝队修复员 | 见 {{RED_BLUE_SPEC}} | 逐条回应且附新证据 |
| 10 | 证据审计员（可选） | 抽查 P0/P1 修复是否真实解决，产出写入 `reviews/round-N-audit.md` | P0/P1 处置均有独立证据 |
| 11 | 最终编辑 | 统一结构、术语、引用、图表 | final.md 符合 report-skeleton.md |

**编排原则与并行安全性**（角色合并、大库切片、依赖驱动、write-scope 互斥）复用 `subagent-orchestration/references/prompt-templates.md` 与 `failure-modes.md`，不在此重述。领域特化点仅两条：

- 大库切片按包（`package` 声明）或顶层目录切分，每片 ≤ 50 个 `.cj` 文件；拆分后子代理总数一般 8–12 个。
- 主 Agent 负责合并冲突与去重（分批合并，每批 ≤ 30 张卡片），**子代理不写文件**，证据卡片以文本返回由主 Agent 落盘（避免并行争抢 `evidence.md`）。

## 通用任务书模板

```text
你是“{{ROLE}}”子代理，服务于仓颉库 {{LIB_NAME}} 的深度分析。
只负责 {{SCOPE}}，不要越界写完整报告。

输入：
- 项目路径：{{PROJECT_PATH}}
- 目标文件/目录：{{TARGETS}}
- meta.json：{{META}}
- 上游证据：{{UPSTREAM_EVIDENCE}}

职责：{{RESPONSIBILITIES}}

输出（结构化证据卡片，编号栏写 T-<角色>-<序号> 占位）：
- findings：claim / level / evidence / confidence / notes
- type_inventory（如适用）：类型名、种类、可见性、包、成员、证据
- relations（如适用）：源、目标、关系、证据
- open_questions
- recommended_next_steps

完成标准：{{DONE_CRITERIA}}

{{EVIDENCE_PROTOCOL}}
```

## 默认角色与 scope

| # | 角色 | scope | 完成标准 |
|---|---|---|---|
| 1 | 库侦察员 | 目录、包、构建、依赖、公开入口（含 `public import` 重导出） | meta.json 完整，公开入口明确 |
| 2 | 源码考古员 | 所有公开类型（class/interface/struct/enum/extend/type 别名）、顶层函数、宏（macro package）、全局变量、可见性、成员（prop/init/operator/static） | 公开类型清单无遗漏，每条附 `文件:行` |
| 3 | 文档解析员 | README、docs、注释、CHANGELOG、示例 | 文档声明与源码可交叉验证 |
| 4 | 网络研究员 | 官方文档、远程仓库、issue、release、版本差异 | 每条附 URL + 访问日期 + 版本 |
| 5 | 类型关系建模师 | 继承、实现、组合、依赖、扩展（孤儿规则校验）、宏生成 | 关系图 + 每条关系源码引用 |
| 6 | 底层能力侦探 | 标准库（core 隐式 vs std.* 显式）、运行时、第三方包、FFI、OS、并发、序列化、宏（std.ast）、平台包（`ohos.*`，混编时） | 每项明确到包/API |
| 7 | 用途与场景分析师 | 问题域、典型用法、边界、反例 | 每个场景有证据或标 `[推断]` |
| 8 | 红队审查员 | 见 {{RED_BLUE_SPEC}} | 问题清单按 P0/P1/P2 分级 |
| 9 | 蓝队修复员 | 见 {{RED_BLUE_SPEC}} | 逐条回应且附新证据 |
| 10 | 证据审计员（可选） | 抽查 P0/P1 修复是否真实解决，产出写入 `reviews/round-N-audit.md` | P0/P1 处置均有独立证据 |
| 11 | 最终编辑 | 统一结构、术语、引用、图表 | final.md 符合 report-skeleton.md |

## 编排原则（领域特化部分）

角色合并、并行安全性、write-scope 互斥、依赖驱动的通用原则见 `subagent-orchestration/references/prompt-templates.md` 与 `failure-modes.md`，此处只写本领域特有：

- **大库切片**：考古员按包（`package` 声明）或顶层目录切分，每片 ≤ 50 个 `.cj` 文件，拆分后子代理总数一般 8–12 个。
- 主 Agent 负责合并冲突与去重（分批合并，每批 ≤ 30 张卡片），不亲自埋头痛写报告；**子代理不写文件**，证据卡片以文本返回由主 Agent 落盘（避免并行争抢 `evidence.md`）。
- 本领域依赖链：侦察 → 源码/文档/网络（并行）→ 关系建模/底层能力 → 初稿 → 红蓝对抗 → 定稿。

## 单 Agent 降级模式

见 `subagent-orchestration/SKILL.md` 的「平台适配」章：每个角色用**全新上下文**依次执行任务书，产物全部落盘交接。红队尤其不能在写初稿的上下文里执行，否则会顺着初稿思路走，失去对抗性。
