# 强制对抗审查（跨 harness 可移植协议）

## 问题

"红队每轮必备"写在 SKILL.md 里，但 SKILL.md **本身不保证被加载**，加载后模型也可以软性跳过。本文件给出一套不依赖任何平台特性的强制手段，以及可选的 hook 增强（附各 harness 片段）。

## 一、可靠性阶梯（代价从低到高，按需叠加）

| 层 | 手段 | 覆盖范围 | 代价 |
|---|---|---|---|
| L0 | 本文档的硬规则 | 全部 harness | 无（但依赖模型遵守） |
| L1 | **显式调用口令** | 全部 harness | 用户多说几个字 |
| L2 | **落盘门禁自检** | 全部 harness | 主控多查一次文件 |
| L3 | hook 阻断 | **仅部分 harness**（见附录） | 每平台各写一份，不可移植 |

L0 单独不可靠（模型可能不遵守描述性规则）；**L1 + L2 是所有 harness 都能用的确定性下限**；L3 只在能写 hook 的平台上补强。

## 二、L1 — 显式调用口令（推荐默认做法）

自然语言描述常常匹配不到本 skill。**需要编排时，显式点名**：

- Claude Code / 支持斜杠调用的 harness：`/subagent-orchestration`
- opencode：`skill({ name: "subagent-orchestration" })`，或直接说"用 subagent-orchestration 编排"
- 任意 harness 通用说法：**「用 subagent-orchestration 跑这个目标」**

同理，需要仓颉库分析时显式说 **「用 cangjie-lib-analyzer 分析 <路径>」**。

**启动时自我声明的硬规则**：一旦本 skill 被加载，主控在其**第一次面向用户的输出**里必须写明：

```text
编排模式：已启用（角色/门禁/留痕）；对抗审查：红队每轮必备
```

这句声明是给用户的对账锚点 —— 如果你没看到它，说明 skill 没真正生效，请显式重新点名。

## 三、L2 — 落盘门禁自检（主控必须执行）

**每个子任务在进入验收之前，主控逐项核验以下文件是否存在且非空**。缺任一即不得进入验收：

| 检查项 | 路径 | 缺失时 |
|---|---|---|
| 任务书 | `tasks/<ID>-<slug>/brief.md` | 补要/重派（见 failure-modes.md D 段） |
| 执行结果 | `tasks/<ID>-<slug>/result.md` | 同上 |
| **红队清单** | `tasks/<ID>-<slug>/review/round-N-red.md` | **视为未审查**，回退到红队步骤，不得跳过 |
| **蓝队处置** | `tasks/<ID>-<slug>/review/round-N-blue.md` | 视为未修复，回退蓝队 |
| 验收裁决 | `tasks/<ID>-<slug>/acceptance.md` | 视为未验收，不得放行下游 |

**关键约束：审查文件必须来自独立子代理的返回内容，主控只做搬运。** 主控自己写一份 `round-N-red.md` 就等于消灭了对抗性（它知道自己的产物哪里没问题）。判定方法：`round-N-red.md` 的内容必须能在对应 subagent 的返回文本里找到来源；主控只允许做格式归位与去重。

**形态检查**（防止"交了空文件的假门禁"）：
- 红队文件必须含 ≥1 条 `R<N>-Q<##>` 编号问题，或明确写"本轮未发现问题 + 逐维度检查记录"。只写"未发现问题"而无检查记录 → 视为未审查。
- 蓝队文件必须逐条对应红队 ID，且每条含裁决（接受/部分接受/反驳）+ 证据。

## 四、L3 — hook 阻断（可选，平台专属）

**为什么不做成仓库默认**：三个 harness 的 hook 机制互不兼容，在 skill 仓库里放 `hooks/` 只对一个平台生效，另外两个完全不认，且会给用户带来"以为生效了"的错觉。

要补强时，**由用户在自己平台上单独配置**，脚本可复用（读同一套落盘结构，不依赖平台事件名）：

```bash
#!/usr/bin/env bash
# 用法：<harness 的 Stop/SubagentStop hook> 调用，stdin 收 JSON，退出码 2 = 阻断
# 检查：本轮的留痕目录里是否已存在红队清单；没有则打回
set -u
TRACE_ROOT="${ORCH_TRACE_ROOT:-.local/orchestration}"
# 最近的 run 目录
run="$(ls -1d "$TRACE_ROOT"/*/ 2>/dev/null | sort | tail -1)"
[ -z "$run" ] && exit 0                      # 非编排会话，放行
red="$(find "$run" -path '*/review/*-red.md' -type f 2>/dev/null | sort | tail -1)"
if [ -z "$red" ] || [ ! -s "$red" ]; then
  echo "编排门禁：存在未审查的子任务（缺 round-N-red.md），请先派发红队独立审查后再收尾。" >&2
  exit 2                                      # 关键：必须是 2，退出码 1 是非阻断的
fi
exit 0
```

> **通用坑**：Claude Code 与 codex 都要求**退出码 `2`** 才阻断，**退出码 `1` 是非阻断的**（动作照常执行）。策略型 hook 写错退出码会静默失效。

### 附录 A — Claude Code

`.claude/settings.json`（项目）或插件 `hooks/hooks.json`：

```json
{
  "hooks": {
    "Stop": [{ "hooks": [{ "type": "command", "command": "bash .claude/hooks/orch-gate.sh" }] }],
    "SubagentStop": [{ "hooks": [{ "type": "command", "command": "bash .claude/hooks/orch-gate.sh" }] }]
  }
}
```

可阻断事件：`Stop`（主线程）、`SubagentStop`（子代理）、`TaskCompleted`（阻止任务标记完成）、`TeammateIdle`（阻止队友空闲）。`Stop`/`SubagentStop` 还可用 `hookSpecificOutput.additionalContext` 注入非错误式反馈。

### 附录 B — codex CLI

`~/.codex/config.toml`，需先开 feature flag：

```toml
[features]
codex_hooks = true

[[hooks.Stop]]
[[hooks.Stop.hooks]]
type = "command"
command = 'bash ~/.codex/hooks/orch-gate.sh'
timeout = 30
```

已知事件：`SessionStart` / `UserPromptSubmit` / `PreToolUse` / `PermissionRequest` / `PostToolUse` / `Stop`。**没有 `SubagentStop`** —— 子代理收尾无法拦截，只能靠 L2 自检兜底。

### 附录 C — opencode

opencode **不用 shell hook**，是 TS/JS 插件。放 `.opencode/plugins/orch-gate.ts`：

```ts
import type { Plugin } from "@opencode-ai/plugin"
import { existsSync, readdirSync, statSync } from "node:fs"

export default (async () => ({
  event: async ({ event }) => {
    if (event.type !== "session.idle") return
    const root = ".local/orchestration"
    if (!existsSync(root)) return
    const runs = readdirSync(root).filter((d) => statSync(`${root}/${d}`).isDirectory())
    if (!runs.length) return
    // 有 run 目录但没有任何红队清单 → 抛错阻断
    const run = `${root}/${runs.sort().at(-1)}`
    const found = JSON.stringify(readdirSync(root)).length > 0 &&
      existsSync(run) && !hasRed(run)
    if (found) throw new Error("编排门禁：存在未审查的子任务（缺 round-N-red.md）")
  },
})) satisfies Plugin
```

> 简化示意；实际实现需递归遍历 `tasks/*/review/`。opencode 的 `session.idle` 语义上最接近 `Stop`。可用事件约 25 个（`tool.execute.before/after`、`session.idle`、`file.edited` 等）。
> **两个坑**：① `tool.execute.*` 对 **MCP 工具调用不触发**；② **无专门 subagent 事件**（子代理调用表现为 `tool_name=task` 的 `tool.execute.*`）。

### 附录 D — codebuddy

未核实其 hook 机制。**按 L1 + L2 执行**；若确认支持 hook，照附录 A 的脚本复用（读同一套落盘结构）。

## 五、底线

跨 harness 保底可用的只有 **L1 + L2**。不要把 L3 写成硬依赖 —— 那会让 skill 在除 Claude Code 外的平台上静默失效，而用户以为有门禁。
