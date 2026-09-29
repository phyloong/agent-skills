# subagent-orchestration

通用多子代理编排引擎：目标 → 规划拆分 → 分角色执行 → 红蓝对抗审查 → 验收门禁 → 交付。

**本 skill 是编排逻辑的唯一权威定义处。** 它回答的是「怎么组织多个 subagent 可靠地交付一件事」——与具体领域的产物形态无关。

## 消费契约（领域 skill 引用本 skill 时应遵守）

领域 skill（如 `cangjie-lib-analyzer`）通过引用本目录下的文件来复用编排能力，**不得复制粘贴后各自演化**。可被引用的编排件：

| 文件 | 提供什么 | 领域 skill 应如何使用 |
|---|---|---|
| [../SKILL.md](../SKILL.md) | 角色系统、模型档位、执行流程阶段、硬性规则 | 引用阶段定义与角色分工，不重述 |
| [review-protocol.md](review-protocol.md) | 红蓝审查轮次流程、P0/P1/P2 分级、**收敛判定表**、验收门禁、escalate | 引用收敛判定与分级，**不复制分级定义** |
| [prompt-templates.md](prompt-templates.md) | 子代理任务书骨架、自足性要求、各角色指令要点 | 在通用骨架上加领域字段，不重写骨架 |
| [trace-format.md](trace-format.md) | run-id、目录结构、manifest/status schema、context-profile 必含章节 | 领域产物目录另立，不与留痕目录混淆 |
| [failure-modes.md](failure-modes.md) | 派发自检、偏离/互踩/缺件/僵局的处置 | 直接引用，**不另写一套异常处置** |
| [enforcement.md](enforcement.md) | 强制对抗审查的可靠性阶梯（显式口令 / 落盘门禁自检）、各 harness 的 hook 附录 | 引用 §2 §3；**不要**把 hook 写成硬依赖 |

**编排 vs 领域的分界线**：凡是「换一个领域也成立」的内容属于本 skill（怎么派、怎么审、怎么收敛、怎么留痕、怎么止损）；凡是「只对某个领域成立」的内容属于领域 skill（读什么、产出什么格式、证据怎么分级、领域特有的探测清单）。

## 领域 skill 引用时必须内联的部分

引用不是 `see ../subagent-orchestration/...` 就算完 —— 子代理不知道 skill 安装目录。派发任务书时，本 skill 的**协议要点必须全文内联**：分级标准、收敛条件、任务书自足性要求、输出契约。

## 与领域 skill 的分级轴区分

本 skill 刻意只定义**问题严重度** P0/P1/P2（用于红蓝审查），且**不复用证据等级字母**。领域 skill 若需要证据分级（如 A–F）就在自己的协议文件里定义，两边字母空间不重叠，避免"P1"与"E1"在同一个任务书里被读混。

## 不要做的事

- 不要把某次运行的档位→具体模型对应写进本 skill（会过期）。
- 不要把某个领域的产物结构写进本 skill（会污染通用层）。
- 不要把本 skill 的流程再在领域 skill 里抄一份（会分叉）。
