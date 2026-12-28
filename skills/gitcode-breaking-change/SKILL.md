---
name: gitcode-breaking-change
description: 根据 GitCode issue 或 PR 生成不兼容变更申请表：沿 issue↔PR 关联取全 PR 族，汇总 issue/PR 描述、修复代码实际行为与兼容性结论候选评论原文，按 schema 校验并渲染申请表。触发：不兼容变更、破坏性变更、兼容性结论、变更申请、PR 族。
metadata:
  version: "1.0.0"
---

# GitCode 不兼容变更申请

给定一个 GitCode issue 或 PR，收集该 issue 关联的全部 PR（PR 族）的证据，生成符合模板的《不兼容变更申请表》。所有平台数据通过 `gitcode` CLI 获取（Windows 命令名用 `gitcode`，不要用 `gc`）。

触发词：不兼容变更、破坏性变更、兼容性结论、兼容性检查、变更申请表、PR 族、关联 issue、适配指导、breaking change。

## 输入

- 一个 GitCode issue URL：`https://gitcode.com/<owner>/<repo>/issues/<n>`
- 或一个 PR URL：`https://gitcode.com/<owner>/<repo>/pull/<n>` 或 `.../merge_requests/<n>`
- 也可用 `--repo <owner>/<repo> --number <n> --kind issue|pr`。

解析规则：

- 输入为 issue：直接取该 issue 关联的所有 PR。
- 输入为 PR：先取该 PR 关联的 issue（`gitcode api repos/<owner>/<repo>/pulls/<n>/issues`，为空或失败时回退解析 PR 描述里的 issue 链接，支持完整 URL、`owner/repo#n` 与同仓 `#n` / `＃n`，去重保序），再从关联 issue 取全部 PR（多个 issue 时合并各自 PR 族）。
- 同一 issue 关联的 PR 可跨仓库（如 `cangjie_compiler` 与 `cangjie_test`）；每个 PR 的仓库以它自己的 `html_url` 为准，不要一律用 issue 所在仓库。

## 调用方式

`bcr` 代表本 skill 目录下的 `run.sh`（macOS/Linux）、`run.cmd`（Windows cmd）或 `pwsh -File run.ps1`。不要直接写 `python`（Windows 上可能是 Microsoft Store 占位别名）。

```bash
bcr collect --url <issue-or-pr-url> --out evidence.json
bcr validate application.json --evidence evidence.json
bcr render application.json --out 不兼容变更申请.md
bcr self-test
```

前置检查：`gitcode auth status`。未登录时让用户执行 `gitcode auth login`（或设置 `GC_TOKEN` / `GITCODE_TOKEN`）；不要在对话里索要或回显令牌。

## 工作流

### 1. 收集证据

```bash
bcr collect --url <url> --out evidence.json
```

`collect` 调 `gitcode` 完成：解析输入 → issue↔PR 族解析 → 取 issue 描述与评论、每个 PR 的描述/元数据/diff/评论 → 在 PR 族全部评论中收集带【兼容性结论】/【兼容性检查】标记（或行首“兼容性结论：”）的候选评论。脚本只保留候选评论的原文与元数据（`comment_id` / `pr_url` / `author` / `created_at` / `body` / `shared_across_family`），按时间升序排列并标出 `latest_candidate`；**脚本不解析结论语义**。输出结构见 `schemas/evidence.schema.json`。

退出码：`0` 成功；`1` gitcode 调用失败；`2` 参数错误；`4` 证据不完整（没有关联 PR、PR 未关联 issue、或没有带标记的候选评论，能生成 `evidence.json` 时仍会写出）。遇到 `4` 或 `compatibility_conclusion.found == false` 时停止填表，把缺失项告诉用户，**不要编造结论或兼容性点**。

> 实测坑：`gitcode pr diff --json` 的 `files[].path` 为空，不要用它；用文本 `gitcode pr diff`（`collect` 已处理）。

### 2. 读证据并总结实际行为

读取 `evidence.json`：

- `issue`：描述、状态、标签、评论。
- `pr_family[]`：每个 PR 的 `title` / `body` / `diff` / `comments`。区分修复 PR 与测试/配套 PR，写进 `analysis.pr_roles`。
- `compatibility_conclusion`：`found`、`candidates[]`（每条候选评论的原文 `body` 与元数据 `comment_id` / `pr_url` / `author` / `created_at` / `shared_across_family`）、`latest_candidate`、`warnings`。

阅读候选评论原文，由**模型**完成：判定 `verdict`、提取不兼容点、读取依据与提交地址，规则见 [references/compatibility-conclusion.md](references/compatibility-conclusion.md)。脚本不做这些解析。

写 `analysis.behavior_summary`：基于 diff 说明**实际**改变了什么行为（涉及文件/函数、编译期还是运行期、哪些平台/入口受影响），不要复述 PR 标题；issue 报告的现象与 PR 声称的修复要对照，未验证的部分明确标注（如“仅 Linux AArch64 验证，macOS arm64 未运行验证”）。

### 3. 填写 application.json

按 `schemas/application.schema.json` 与 [references/field-rules.md](references/field-rules.md) 填写。先看 [references/example-application.json](references/example-application.json) 的结构，再替换内容。

要点：

- `is_compatible` 由模型从所选候选评论原文判定的 `verdict` 决定：`incompatible` → `false`；`compatible`（含正向“误报”）→ `true`；`待定` / `待确认` / 无法判定时停止填表，向用户确认。
- 必须填写 `source.compatibility_conclusion` 五个字段：`verdict` + 从所选候选原样复制的 `comment_id` / `pr_url` / `author` / `created_at`；并在 `analysis.evidence_quotes` 放入所选评论原文的逐字摘录（至少 verdict 行 1 条 + 每个不兼容点 1 条，互不重复）。
- `change_type` 判据是语言规范本身是否修订，而不是变化发生在哪个代码路径：规范未变、仅 cjc/cjpm/cjlint 等编译工具的实现或行为（含诊断、代码生成、ABI 缺陷修复）变化 → `SDK变更` + `SDK中编译工具变更`；仅规范修订后由工具链实施才用 `语言规则变更` + `工具链行为变更`。边界类型须在 `analysis.open_questions` 写出当前取值、判定依据与备选值；可用可选字段 `analysis.change_type_basis`（`规范修订` / `实现缺陷修正` / `其他`）记录核心依据。
- `change_type_detail` 必须从 `change_type` 对应的细分枚举中选 1 项（`ROM变更` / `三方库变更` 固定 `NA`），逐字匹配见 [references/field-rules.md](references/field-rules.md#变更类型细分-change_type_detail)。
- `incompatibility_response.mode` 与 `is_compatible` 联动：不兼容填 `breaking_justification`，每条写 `why_must_change` / `impact_if_unchanged` / `developer_benefit`；兼容填 `compatible_clarification`，每条写 `clarification`。`incompatibility_response.points` 的 `index` 必须从 1 连续递增并覆盖你从结论原文提取的每一条，不得漏条；即使兼容/误报且候选正文无编号或仅一行，也至少写 1 条（`index=1`）并逐条写 `clarification`，`evidence_quotes` 至少 2 条互不相同的原文连续摘录（整行/verdict 行 + 另一段或核心判定短语）。
- `reason_necessity` 为必填对象，五个子字段都要写：`trigger`（谁/什么触发：issue 来源、报告方或需求来源）、`problem`（原来哪里有问题、为什么需要改）、`change`（本次改了什么）、`necessity_level`（`0`–`4` 选 1，见 [references/field-rules.md](references/field-rules.md#变更原因及必要性-reason_necessity)）、`necessity_rationale`（选级依据，不渲染）。四段文本不得为空或仅空白；渲染为 `【变更原因】：trigger；problem；change。` 与 `【变更必要性】：<level>：<说明>`。
- 默认值：`domain_version` = `1.3.0`，`version_isolation` = `不隔离`；`project` 难以区分时填 `null`。
- 无法从证据确定的字段（归属项目/部件/子系统、变更必要性、触发来源等）给出最可能值，把理由与备选写进 `analysis.field_rationale` / `analysis.open_questions`，在最终回复里列出待确认项。
- 适配指导按 [references/adaptation-guide.md](references/adaptation-guide.md)：开发者视角，包含受影响场景、示例代码、变动前后编译/运行行为对比、适配与验证建议。

### 4. 校验

```bash
bcr validate application.json --evidence evidence.json
```

校验：按 `application.schema.json` 校验结构（含 `reason_necessity` 的 `trigger` / `problem` / `change` / `necessity_level` / `necessity_rationale` 必填要素与空白检查）、嵌套约束、枚举值与二选一分支，并核对不兼容点 `index` 连续、每个不兼容点回应完整、适配指导含场景/代码/前后对比。带 `--evidence` 时做机械护栏：候选非空、`source.compatibility_conclusion` 与候选评论按 `comment_id + pr_url` 匹配、`verdict` 与 `is_compatible` 分支一致、`analysis.evidence_quotes` 逐字摘录计数（空白归一化子串匹配，至少 verdict 行 1 条 + 每个不兼容点 1 条互不重复）、选中非 `latest_candidate` 时 warning、`source.issue_url` 与 evidence 不一致时 warning。校验**不判断语义等价性、摘录诚实性或 verdict 是否正确**。有 error 必须修正后重跑；warning 可保留（如待确认字段）。`--strict` 把 warning 也视为失败，`--json` 输出机器可读结果。带 `--evidence` 时，若没有候选结论（`found` 不为 `true` 或 `candidates` 为空），按校验失败处理。退出码：`0` 校验通过；`3` 校验失败；`2` 参数或 JSON 解析错误。

### 5. 渲染并交付

```bash
bcr render application.json --out 不兼容变更申请.md
```

`render` 先校验再输出，校验失败返回 `3` 且不生成输出，格式按 schema 的 `x-form` 渲染定义：二选一只保留一支，变更必要性只保留选中的一项。交付时给出：

1. 申请表正文（或文件）；
2. 证据摘要：issue、PR 族、所选候选评论元数据（`comment_id` / `pr_url` / `author` / `created_at`）、结论摘要、候选冲突提示（如有）、是否选择了非最新候选、从原文读到的依据与提交地址（如有）；
3. 待确认字段清单（`analysis.open_questions`）。

## 规则

- 兼容性结论只从 PR 族中带【兼容性结论】/【兼容性检查】标记的候选评论原文读取，默认取 `latest_candidate`；多个候选冲突时以最新候选为准，并在交付时提示用户。详见 [references/compatibility-conclusion.md](references/compatibility-conclusion.md)。
- 双语重复列点只保留第一组；否定短语按语义规则读（“无不兼容”等=兼容，“非兼容”=不兼容，“非误报/误报不成立”≠兼容，“待定/待确认”=无法判定并停止向用户确认）——这些由模型完成，脚本不解析。
- 结论评论写明“同 Issue 关联 PR 共享此结论”时，对整个 PR 族生效；选择非最新候选时在 `analysis.open_questions` 说明。
- 没有候选结论、没有关联 PR、或 PR 未关联 issue 时不要猜，直接说明缺什么；不得编造结论或兼容性点。
- 必须记录出处并放逐字摘录：`source.compatibility_conclusion` 填写所选候选与 verdict，`analysis.evidence_quotes` 至少覆盖 verdict 行与每个不兼容点各一条且互不重复。
- 适配指导站在开发者视角：必须包含受影响场景、示例代码、变更前后编译/运行行为变化、迁移/验证建议。
- 不提交申请：只生成并校验申请表；评论里出现的提交地址从原文读取后告诉用户，不要自动提交。

## 文件

| 路径 | 内容 |
|---|---|
| `run.sh` / `run.cmd` / `run.ps1` | 解释器探测封装 |
| `scripts/bcr.py` | CLI：collect / validate / render / self-test |
| `scripts/test_bcr.py` | 离线契约测试，改任何脚本或 schema 后必跑 `bcr self-test` |
| `schemas/application.schema.json` | 申请表字段、枚举、二选一约束与渲染标签（唯一权威定义） |
| `schemas/evidence.schema.json` | collect 输出的证据包结构 |
| [references/field-rules.md](references/field-rules.md) | 每个字段的取值规则、枚举语义、默认值与确认信号 |
| [references/adaptation-guide.md](references/adaptation-guide.md) | 适配指导写法与检查清单 |
| [references/compatibility-conclusion.md](references/compatibility-conclusion.md) | 候选评论识别与模型解读规则 |
| [references/example-application.json](references/example-application.json) | 实测示例：issue #1483 + PR #2673/#3048 |
| [references/example.md](references/example.md) | 上例渲染出的申请表 |
