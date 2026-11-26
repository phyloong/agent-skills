# 子代理任务书模板（仓颉库分析领域特化）

主控在 Phase 0 用 scout 模板、Phase 1 用通用模板实例化任务书，写入 `briefs/<ID>.md` 后派发。scope 必须互斥。

**任务书骨架、自足性、摘要契约不在本文件重述** —— 见本 skill 的 [orchestration.md](orchestration.md) §5/§7。本文件只提供本领域的角色清单、write-scope 与占位符。

**自足性要求**：子代理只知道 prompt 内容，不知道本 skill 的安装目录。模板中的 `{{EVIDENCE_PROTOCOL}}`、`{{RED_BLUE_SPEC}}` 占位符由主控实例化时替换为协议**全文内联**或绝对路径；不得留 `references/...` 相对路径。

## scout 模板（Phase 0）

```text
只读，不改任何项目源码。目标：为编排者产出 1 页上下文。
运行：python <scan_project.py 绝对路径> <PROJECT_PATH> -o <OUTPUT_PATH>/meta.json（不可达则按 discovery.md 手工扫描）。
读：项目约束、公开入口、版本信息。
写：meta.json / scope.md / context-profile.md（1 页：概览 / 公开入口 / 版本冲突 / 构建验证命令 / 建议切片 / 证据来源限制）。
返回：≤10 行摘要 + 路径。
```

## 通用任务书模板

```text
你是“{{ROLE}}”子代理，服务于仓颉库 {{LIB_NAME}} 的深度分析。
只负责 {{SCOPE}}，不要越界写完整报告。

输入：
- 项目路径：{{PROJECT_PATH}}
- 目标文件/目录：{{TARGETS}}
- meta.json：{{META}}
- 上游证据/摘要：{{UPSTREAM}}

职责：{{RESPONSIBILITIES}}

输出：
- 只写：{{WRITE_SCOPE}}（全文落盘，不要贴回聊天）
- 返回：≤10 行摘要（做了什么 / 写了哪些文件 / 关键结论或问题 / 未决项）+ 路径

完成标准：{{DONE_CRITERIA}}

{{EVIDENCE_PROTOCOL}}
```

## 默认角色与 write-scope

| # | 角色 | 只写这些 | 完成标准 |
|---|---|---|---|
| 1 | 库侦察员（scout） | `meta.json` / `scope.md` / `context-profile.md` | meta 完整；公开入口（含 `public import` 重导出）明确；给出 2–6 个切片的建议 |
| 2 | 源码考古员 | `evidence/source.md` | 公开类型（class/interface/struct/enum/extend/type 别名）、顶层函数、宏、全局变量、可见性、成员无遗漏；每条附 `文件:行` |
| 3 | 文档解析员 | `evidence/docs.md` | README/docs/注释/CHANGELOG/示例与源码可交叉验证 |
| 4 | 网络研究员 | `evidence/web.md` | 每条附 URL + 访问日期 + 版本；网络不可用则明确标注 |
| 5 | 类型关系建模师 | `evidence/relations.md` | 继承/实现/组合/依赖/扩展（孤儿规则）/宏生成；每条关系有源码引用 |
| 6 | 底层能力侦探 | `evidence/capabilities.md` | 标准库（core vs `std.*`）、运行时、第三方包、FFI、OS、并发、序列化、宏（std.ast）、平台包（`ohos.*`）明确到包/API |
| 7 | 用途与场景分析师 | `evidence/scenarios.md` | 问题域、典型用法、边界、反例；每个场景有证据或标 `[推断]` |
| 8 | 证据合并员（merger） | `evidence.md` | 合并 `evidence/*.md`，去重、标冲突、编号 `[E##]`；返回计数/冲突/缺口 |
| 9 | 写稿员（writer） | `draft.md` | 包依赖图、类型关系图、底层能力表、公开类型清单；关键结论引用 `[E##]` |
| 10 | 红队审查员 | `reviews/round-N-red.md` | 按 P0/P1/P2 分级；第 1 轮全量，第 2 轮起只审 delta |
| 11 | 蓝队修复员 | `draft.md` + `reviews/round-N-blue.md` | 逐条裁决 + 修复证据；由原 writer 续做 |
| 12 | 证据审计员 | `reviews/round-N-audit.md` | 抽查 P0/P1 是否真正解决；返回 7 条收敛表逐行 pass/fail |
| 13 | 最终编辑（reporter） | `final.md` + `final-summary.md` | 符合 report-skeleton.md；摘要 ≤10 行 |

## 编排原则（领域特化部分）

- **大库切片**：考古员按包（`package` 声明）或顶层目录切分，每片 ≤ 50 个 `.cj` 文件；拆分后子代理总数一般 8–12 个。
- **合并由 merger 做**：主控不读 `evidence/*.md` 全文，只读 merger 的 ≤10 行摘要；冲突由 merger 标记 `[冲突，待验证]`。
- **write-scope 互斥**：子代理只写自己的文件；并行子代理不得写同一文件；`draft.md` 只有 writer / blue 写。
- **依赖链**：scout → 源码/文档/网络（并行）→ 关系建模/底层能力/场景 → merger → writer → 红蓝对抗 + 证据审计 → reporter。

## 无 subagent 机制

不要用本 skill：主控无法只编排，硬跑会退化成“主控自己写完整报告”。改用普通阅读或换有 subagent 的环境。
