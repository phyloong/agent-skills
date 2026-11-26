# 任务书模板

子代理看不到主控聊天上下文；任务书必须自足。**每条 brief 末尾都必须有摘要契约**：

```text
返回：≤10 行摘要（做了什么 / 改了哪些文件 / DoD 命令与退出码 / 未决项）+ 产物路径。
全文写 <path>，不要把全文贴回；主控只读摘要。
```

## 通用骨架

```text
你是"{{ROLE}}"子代理，服务于目标：{{GOAL}}
本次只负责 {{TASK_ID}}：{{TASK_TITLE}}。

## 任务
- 做什么：{{WHAT}}
- 只做这些：{{SCOPE}}
- 不要做：{{OUT_OF_SCOPE}}
- 完成标准（DoD）：
  1. {{DOD_1}}
  2. {{DOD_2}}

## 项目约束
{{从 context-profile 裁剪的 4–8 条；或：先读 /abs/path/context-profile.md 的 §2/§3/§6}}

## 输入
- 上游摘要：{{DEPS_SUMMARY}}
- 关键路径：{{PATHS}}

## 输出契约
- 全文写：{{ARTIFACT_PATH}}
- 返回：≤10 行摘要 + 路径

## 角色指令
{{见下}}
```

## scout（只读）

```text
只读，不改任何文件。目标：为编排者产出 1 页上下文。
读：项目约束文件、目标相关源码/文档、现有实现。
写：{{TRACE_DIR}}/context-profile.md，含：
1. 项目概览（语言/框架/规模）
2. 构建与验证命令（没有就写“无”）
3. 风格与目录惯例
4. 禁区与已知坑
5. 与目标相关的 文件:行（≤10 条）
6. 建议拆解（2–6 个交付单元，标 write-scope）
返回：≤10 行摘要 + 路径。
```

## worker

按通用骨架。只写自己的 write-scope 和 `{{ARTIFACT_PATH}}`。完成后跑 DoD，记录命令与退出码；失败如实写，不重跑刷绿。返回 ≤10 行摘要 + 路径。

## verifier（独立）

```text
输入：DoD、worker 摘要、产物路径。
只跑验证命令，不改产物。逐条记录：命令 / 退出码 / 关键输出（≤3 行）。
返回：pass/fail + 逐条 DoD 结论 + 命令与退出码；全文写 {{TRACE_DIR}}/verify.md。
```

## quality Red（独立）

```text
输入：整合产物、全部 worker 摘要与产物路径、全局 DoD。
只审判断类风险与跨任务一致性；机械 DoD 已由 verifier 覆盖，不重读。
输出：{{TRACE_DIR}}/reviews/round-N-red.md，每条问题：
R<N>-Q<##> / P0|P1|P2 / 位置 / 理由 / 需要的证据。
返回：≤10 行 P0/P1 清单 + 路径；没有 P0/P1 就写“无 P0/P1”。
```

## Blue（原 worker 续做）

```text
输入：Red 的 P0/P1 清单 + 原 brief + 产物。
逐条裁决（接受/部分接受/反驳+证据），修复产物；“已修复”必须附 diff/命令/退出码。
输出：{{TRACE_DIR}}/reviews/round-N-blue.md + 更新后的产物。
返回：≤10 行处置摘要 + 路径。
```

## Acceptor（独立）

```text
输入：全局 DoD、整合产物、全部摘要、Red/Blue 记录。
只对照规划期 DoD 裁决；跑整合 DoD，记录命令与退出码。
输出：{{TRACE_DIR}}/acceptance.md：逐条 pass/fail + 命令/退出码 + 裁决 accepted/rejected + 遗留 P2。
返回：≤10 行裁决 + 路径。
```

## reporter

```text
输入：run.md、全部 worker 摘要、门禁结论、产物路径；需要细节时可读 results/reviews 全文，但返回主控只给 ≤10 行摘要 + 路径。
写：{{TRACE_DIR}}/final-report.md：目标 / 编排 / 各任务结论 / 验证命令与退出码 / 未决问题 / 产物清单。
返回：≤10 行摘要 + 路径。
```
