# 强制对抗审查（跨 harness 可移植协议）

## 问题

"独立审查"写在 SKILL.md 里，但 SKILL.md **本身不保证被加载**，加载后模型也可以软性跳过。本文件给出一套不依赖任何平台特性的强制手段，以及可选的 hook 增强（附各 harness 片段）。

**先分清要强制什么**：light 档没有审查位，强制对象是"DoD 命令真的跑了没有"；standard 档**在设有 审查位时**才谈"审查是否独立"，DoD 全机械时不设 审查位；full 档两者都要。下表对应后者，前者见 §3 的档位表第一行。

## 一、可靠性阶梯（代价从低到高，按需叠加）

| 层 | 手段 | 覆盖范围 | 代价 |
|---|---|---|---|
| L0 | 本文档的硬规则 | 全部 harness | 无（但依赖模型遵守） |
| **L0.5** | **平台级硬约束**（权限拒绝编辑、只读 agent 类型、worktree 隔离、任务级门禁事件） | 视平台而定，见 [platform-native.md](platform-native.md) §1 | 平台已经支持，配置成本低 |
| L1 | **显式调用口令** | 全部 harness | 用户多说几个字 |
| L2 | **落盘门禁自检** | 全部 harness | 主控多查一次文件 |
| L3 | hook 阻断 | **仅部分 harness**（见附录） | 每平台各写一份，不可移植 |

**L0.5 优先于 L1–L3**：凡是平台能用权限/类型强制的（如让审查者根本不能写文件），就不要用 prompt 措辞或事后自检去模拟 —— 措辞会被模型忽略，自检是事后补救，权限是事前不可能违反。

L0 单独不可靠（模型可能不遵守描述性规则）；**L1 + L2 是所有 harness 都能用的确定性下限**；L3 只在能写 hook 的平台上补强。

**light 档不需要任何一层**：它的门禁就是验证命令本身 —— 命令跑了、退出码是 0、输出贴在回复里，这是可核验的客观事实，不依赖模型守规矩。给 light 档加 hook 是纯浪费，还会在用户做别的事情时误拦。

## 二、L1 — 显式调用口令（推荐默认做法）

自然语言描述常常匹配不到本 skill。**需要编排时，显式点名**：

- Claude Code / 支持斜杠调用的 harness：`/subagent-orchestration`
- opencode：`skill({ name: "subagent-orchestration" })`，或直接说"用 subagent-orchestration 编排"
- 任意 harness 通用说法：**「用 subagent-orchestration 跑这个目标」**

同理，需要仓颉库分析时显式说 **「用 cangjie-lib-analyzer 分析 <路径>」**。

**启动时自我声明的硬规则**：一旦本 skill 被加载，主控在其**第一次面向用户的输出**里必须写明档位：

```text
编排档位：light（0 子代理，主控执行 + 跑 DoD 验证）
理由：单文件改动，DoD = `pnpm test src/auth` 退出码 0，无并行切片
```

这句声明是给用户的对账锚点 —— 没看到它说明 skill 没真正生效，请显式重新点名；看到了但觉得过重，直接说"降档"。

## 三、L2 — 落盘门禁自检（主控必须执行）

自检项随档位取值。**按本 run 的档位查对应的行，不要用 full 的检查项去卡 light。**

| 档 | 必须存在的文件 | 缺失时 |
|---|---|---|
| `light` | 无（不留痕）。但回复里必须有 DoD 命令与退出码 | 视为未验证，补跑 |
| `standard` | `tasks/<ID>.md` 含 `## result` 与 `## review` 两节，且 `## review` 非空 | 视为未审查/未执行，回退对应步骤 |

standard 档没设 审查位时（DoD 全机械），`## review` 节写"无 审查位：DoD 全机械，验证见下"并附命令与退出码 —— **留空节等同于未审查，会被门禁拦下**。
| `full` | `brief.md` + `result.md` + `review/round-N-red.md` + `review/round-N-blue.md` + `acceptance.md` | 见下表逐项处置 |

full 档逐项：

| 检查项 | 路径 | 缺失时 |
|---|---|---|
| 任务书 | `tasks/<ID>-<slug>/brief.md` | 补要/重派（见 failure-modes.md §D） |
| 执行结果 | `tasks/<ID>-<slug>/result.md` | 同上 |
| **红队清单** | `tasks/<ID>-<slug>/review/round-N-red.md` | **视为未审查**，回退到红队步骤，不得跳过 |
| **蓝队处置** | `tasks/<ID>-<slug>/review/round-N-blue.md` | 视为未修复，回退蓝队 |
| 验收裁决 | `tasks/<ID>-<slug>/acceptance.md` | 视为未验收，不得放行下游 |

**关键约束：审查文件必须来自独立子代理的返回内容，主控只做搬运**（设有 审查位的 run）。主控自己写一份 `round-N-red.md` 就等于消灭了对抗性（它知道自己的产物哪里没问题）。判定方法：审查内容必须能在对应 subagent 的返回文本里找到来源；主控只允许做格式归位与去重。

**平台已有校验节点时不必重复落盘**：若状态化工作流（如 Dynamic Workflows）已经按不变量校验过并通过可追溯的运行记录，验收证据可以引用平台的运行记录 + 不变量清单，不必再造一份本地 `acceptance.md`。**但"审查"不能这样替代** —— 平台的自动校验只覆盖机械不变量，判断类风险仍需独立实例。

**形态检查**（防止"交了空文件的假门禁"）：

- 红队/审查节必须含 ≥1 条 `R<N>-Q<##>` 编号问题，或明确写"本轮未发现问题 + 逐维度检查记录"。只写"未发现问题"而无检查记录 → 视为未审查。
- 蓝队/修复节必须逐条对应红队 ID，且每条含裁决（接受/部分接受/反驳）+ 证据。
- **light 档不适用本节的形态检查** —— 它没有审查位，用"命令退出码存在且为 0"作为等价门禁。

## 四、L3 — hook 阻断（可选，平台专属）

**为什么不做成仓库默认**：三个 harness 的 hook 机制互不兼容，在 skill 仓库里放 `hooks/` 只对一个平台生效，另外两个完全不认，且会给用户带来"以为生效了"的错觉。

要补强时，**由用户在自己平台上单独配置**，脚本可复用（读同一套落盘结构，不依赖平台事件名）：

```bash
#!/usr/bin/env bash
# 用法：<harness 的 Stop/SubagentStop hook> 调用，stdin 收 JSON，退出码 2 = 阻断
# 检查：full 档的 run 里是否还有子任务缺红队清单；light/standard 档直接放行
set -u
TRACE_ROOT="${ORCH_TRACE_ROOT:-.local/orchestration}"
run="$(ls -1d "$TRACE_ROOT"/*/ 2>/dev/null | sort | tail -1)"
[ -z "$run" ] && exit 0                      # 非编排会话，放行
profile="$(sed -n 's/.*"profile"[[:space:]]*:[[:space:]]*"\([a-z]*\)".*/\1/p' "$run/manifest.json" 2>/dev/null | head -1)"
[ "$profile" != "full" ] && exit 0           # 只有 full 档要求红队留痕
red="$(find "$run" -path '*/review/*-red.md' -type f 2>/dev/null | sort | tail -1)"
if [ -z "$red" ] || [ ! -s "$red" ]; then
  echo "编排门禁：full 档存在未审查的子任务（缺 round-N-red.md），请先派发红队独立审查后再收尾。" >&2
  exit 2                                      # 关键：必须是 2，退出码 1 是非阻断的
fi
exit 0
```

> **通用坑**：Claude Code 与 codex 都要求**退出码 `2`** 才阻断，**退出码 `1` 是非阻断的**（动作照常执行）。策略型 hook 写错退出码会静默失效。
>
> **第二坑**：早期版本的 gate 脚本无条件要求红队清单，导致 standard 档（扁平留痕，没有 `review/` 目录）每次收尾都被拦。**门禁必须读 `manifest.json` 的 `profile` 再决定检查强度** —— 否则档位伸缩会被门禁打回原形。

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
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs"

function isFullRun(run: string): boolean {
  const mf = `${run}/manifest.json`
  if (!existsSync(mf)) return false
  try {
    return JSON.parse(readFileSync(mf, "utf8")).profile === "full"
  } catch {
    return false
  }
}

export default (async () => ({
  event: async ({ event }) => {
    if (event.type !== "session.idle") return
    const root = ".local/orchestration"
    if (!existsSync(root)) return
    const runs = readdirSync(root).filter((d) => statSync(`${root}/${d}`).isDirectory()).sort()
    if (!runs.length) return
    const run = `${root}/${runs.at(-1)}`
    if (!isFullRun(run)) return          // 只有 full 档要求红队留痕
    if (!hasRed(run)) throw new Error("编排门禁：full 档存在未审查的子任务（缺 round-N-red.md）")
  },
})) satisfies Plugin
```

> 简化示意；实际实现需递归遍历 `tasks/*/review/`。opencode 的 `session.idle` 语义上最接近 `Stop`。可用事件约 25 个（`tool.execute.before/after`、`session.idle`、`file.edited` 等）。
> **两个坑**：① `tool.execute.*` 对 **MCP 工具调用不触发**；② **无专门 subagent 事件**（子代理调用表现为 `tool_name=task` 的 `tool.execute.*`）。

### 附录 D — codebuddy

未核实其 hook 机制。**按 L1 + L2 执行**；若确认支持 hook，照附录 A 的脚本复用（读同一套落盘结构）。

## 五、底线

跨 harness 保底可用的只有 **L1 + L2**。不要把 L3 写成硬依赖 —— 那会让 skill 在除 Claude Code 外的平台上静默失效，而用户以为有门禁。
