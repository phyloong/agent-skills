---
name: cangjie-bcr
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
ART_DIR=$(bcr workdir --url <issue-or-pr-url>)
bcr collect --url <issue-or-pr-url> --out "$ART_DIR/evidence.json"
bcr validate "$ART_DIR/application.json" --evidence "$ART_DIR/evidence.json"
bcr render "$ART_DIR/application.json" --evidence "$ART_DIR/evidence.json" --out "$ART_DIR/不兼容变更申请.md"
bcr self-test
```

## 产物目录

所有产物必须落在工作区的 `<dot-dir>/cangjie-bcr/<issueN|prN>` 下（`issueN` / `prN` 按输入类型与编号，如 `issue1483`、`pr2673`）：

- dot-dir 查找顺序：`.local` → `.agents` → `.agent`，取第一个已存在的**目录**；已存在但不是目录的项跳过继续查找；都不存在时在工作区创建 `.local`，若 `.local` 已被非目录占用则报错并提示移走该文件或改用 `--workspace`。
- 工作区默认为当前工作目录；可用 `--workspace <dir>` 指定。
- 用 `bcr workdir --url <url>`（或 `--repo/--number/--kind`）解析并创建目录，命令输出该目录的绝对路径。
- 固定文件名：`evidence.json`、`application.json`、`不兼容变更申请.md`。不要在仓库或工作区根目录散落产物。

前置检查：`gitcode auth status`。未登录时让用户执行 `gitcode auth login`（或设置 `GC_TOKEN` / `GITCODE_TOKEN`）；不要在对话里索要或回显令牌。

## 工作流

### 1. 收集证据

```bash
ART_DIR=$(bcr workdir --url <url>)
bcr collect --url <url> --out "$ART_DIR/evidence.json"
```

`collect` 调 `gitcode` 完成：解析输入 → issue↔PR 族解析 → 取 issue 描述与评论、每个 PR 的描述/元数据/diff/评论 → 在 PR 族全部评论中收集带【兼容性结论】/【兼容性检查】标记（或行首“兼容性结论：”）的候选评论。脚本只保留候选评论的原文与元数据（`comment_id` / `pr_url` / `author` / `created_at` / `body` / `shared_across_family`），按时间升序排列并标出 `latest_candidate`；**脚本不解析结论语义**。输出结构见 `schemas/evidence.schema.json`。

退出码：`0` 成功；`1` gitcode 调用失败；`2` 参数错误；`4` 证据不完整（没有关联 PR、PR 未关联 issue、或没有带标记的候选评论，能生成 `evidence.json` 时仍会写出）。遇到 `4` 或 `compatibility_conclusion.found == false` 时停止填表，把缺失项告诉用户，**不要编造结论或兼容性点**。

> 实测坑：`gitcode pr diff --json` 的 `files[].path` 为空，不要用它；用文本 `gitcode pr diff`（`collect` 已处理）。

### 2. 读证据并总结实际行为

读取 `$ART_DIR/evidence.json`：

- `issue`：描述、状态、标签、评论。
- `pr_family[]`：每个 PR 的 `title` / `body` / `diff` / `diff_files` / `comments`（`diff_files` 由 `collect` 从 diff 头部解析改动文件路径）。区分修复 PR 与测试/配套 PR，写进 `analysis.pr_roles`。
- `compatibility_conclusion`：`found`、`candidates[]`（每条候选评论的原文 `body` 与元数据 `comment_id` / `pr_url` / `author` / `created_at` / `shared_across_family`）、`latest_candidate`、`warnings`。

阅读候选评论原文，由**模型**完成：判定 `verdict`、提取不兼容点、读取依据与提交地址，规则见 [references/compatibility-conclusion.md](references/compatibility-conclusion.md)。脚本不做这些解析。

写 `analysis.behavior_summary`：基于 diff 说明**实际**改变了什么行为（涉及文件/函数、编译期还是运行期、哪些平台/入口受影响），不要复述 PR 标题；issue 报告的现象与 PR 声称的修复要对照，未验证的部分明确标注（如“仅 Linux AArch64 验证，macOS arm64 未运行验证”）。

### 3. 填写 application.json

按 `schemas/application.schema.json` 与 [references/field-rules.md](references/field-rules.md) 填写，写入 `$ART_DIR/application.json`。先看 [references/example-application.json](references/example-application.json) 的结构，再替换内容。

要点：

- `is_compatible` 是枚举项（兼容变更 / 不兼容变更 / 废弃变更，通常为不兼容变更），由模型从所选候选评论原文判定的 `verdict` 决定：`incompatible` → `不兼容变更`（确属废弃时可为 `废弃变更`）；`compatible`（含正向“误报”）→ `兼容变更`；`待定` / `待确认` / 无法判定时停止填表，向用户确认。
- 必须填写 `source.compatibility_conclusion` 五个字段：`verdict` + 从所选候选原样复制的 `comment_id` / `pr_url` / `author` / `created_at`；并在 `analysis.evidence_quotes` 放入所选评论原文的逐字摘录（至少 verdict 行 1 条 + 每个不兼容点 1 条，互不重复）。
- `change_type` 判据是语言规范本身是否修订，而不是变化发生在哪个代码路径：规范未变、仅 cjc/cjpm/cjlint 等编译工具的实现或行为（含诊断、代码生成、ABI 缺陷修复）变化 → `SDK变更` + `SDK中编译工具变更`；仅规范修订后由工具链实施才用 `语言规则变更` + `工具链行为变更`。边界类型须在 `analysis.open_questions` 写出当前取值、判定依据与备选值；可用可选字段 `analysis.change_type_basis`（`规范修订` / `实现缺陷修正` / `其他`）记录核心依据。
- `change_type_detail` 必须从 `change_type` 对应的细分枚举中选 1 项（`ROM变更` / `三方库变更` 固定 `NA`），逐字匹配见 [references/field-rules.md](references/field-rules.md#变更类型细分-change_type_detail)。
- `incompatibility_response.mode` 与 `is_compatible` 联动：不兼容填 `breaking_justification`，每条先写**一行** `incompatibility_point`，再写 `why_must_change`（必须变更的理由，可带示例场景代码）/ `impact_if_unchanged`（不变更会有什么影响）/ `developer_benefit`（变更了对开发者的收益）三个部分；兼容填 `compatible_clarification`，每条同样一行 `incompatibility_point` + `clarification` 部分。`incompatibility_response.points` 的 `index` 必须从 1 连续递增并覆盖你从结论原文提取的每一条，不得漏条；即使兼容/误报且候选正文无编号或仅一行，也至少写 1 条（`index=1`）并逐条写 `clarification`，`evidence_quotes` 至少 2 条互不相同的原文连续摘录（整行/verdict 行 + 另一段或核心判定短语）。
- `reason_necessity` 为必填对象，四个子字段都要写：`problem`（从用户视角一句话简述什么场景下出现什么错误；**不写**发现活动、修复动作，也**不写**编译器内部原理/寄存器/类名、具体测试数值、优化级别矩阵或未验证平台备注）、`impact_if_unchanged`（一句话写不修复的直接后果，不重复 `problem` 已写前提）、`necessity_level`（`0`–`4` 选 1，见 [references/field-rules.md](references/field-rules.md#变更原因及必要性-reason_necessity)）、`necessity_rationale`（选级依据，不渲染）。三个文本字段不得为空或仅空白；两段建议合计 ≤ 150 字符，保持单行无换行、无代码块（去尾标点后合计超过 160 字符或含换行/代码块触发 warning）；渲染为 `【变更原因】：problem；impact_if_unchanged。` 与 `【变更必要性】：<level>：<说明>`。
- `related_prs` 必填：列出 `evidence.pr_family[].url` 的全部关联 PR 链接（跨仓库保持各自 URL，去重保序，修复/测试/配套 PR 均列入），申请表按「关联 PR（多行）」逐行渲染。
- 默认值：`domain_version` = `1.3.0`，`version_isolation` = `不隔离`；`project` 难以区分时填 `null`。
- 无法从证据确定的字段（归属项目/部件/子系统、变更必要性、触发来源等）给出最可能值，把理由与备选写进 `analysis.field_rationale` / `analysis.open_questions`，在最终回复里列出待确认项。
- 适配指导按 [references/adaptation-guide.md](references/adaptation-guide.md)：开发者视角，包含受影响场景、示例代码、同口径的变动前后编译/运行行为对比、适配与验证建议。`examples[].source` 与 `behavior_changes[].context` 为可选追溯字段（不渲染），用于记录示例来源与前后对比的共同前提。

写完 `application.json` 后做 4 条终检：

1. `【变更原因】` 是否简明易懂（用户视角 1–2 句，无内部原理/类名/用例数值/未验证平台备注）？
2. 证据是否同源同口径（`before`/`after` 与示例代码同工具/同包/同参数；实测范围与代码推导分开且未验证平台放在适配指导与 `analysis`）？
3. 结论是否逐点且无偏移（编号点及内部关键子句全覆盖，未把“PR 未提供”放大为“技术上不可能”）？
4. 外部规范与全称表述是否克制（引用公开规范有依据，无证据的“所有/全部/均”已降级为受限范围）？

### 4. 校验

```bash
bcr validate "$ART_DIR/application.json" --evidence "$ART_DIR/evidence.json"
```

校验：按 `application.schema.json` 校验结构（含 `reason_necessity` 的 `problem` / `impact_if_unchanged` / `necessity_level` / `necessity_rationale` 必填要素与空白/纯标点检查）、嵌套约束、枚举值与二选一分支，并核对不兼容点 `index` 连续、`incompatibility_point` 为单行、`related_prs` 每项为非空单行且不重复、每个不兼容点回应完整、适配指导含场景/代码/前后对比（及可选 `source`/`context` 非空白）。另含质量与一致性 warning（如 `title` 超长、`change_type` 分类冲突、`open_questions` 待确认、`reason_necessity` 去尾标点后合并超过 160 字符或含换行/代码块、以及行为对比表 `before`/`after` 或仓颉示例 `package`/`import` 与 IR 的 `%"record.<pkg>:` 包前缀不一致）。带 `--evidence` 时做机械护栏：候选非空、`source.compatibility_conclusion` 与候选评论按 `comment_id + pr_url` 匹配、`verdict` 与 `is_compatible` 分支一致、`analysis.evidence_quotes` 逐字摘录计数（空白归一化子串匹配，至少 verdict 行 1 条 + 每个不兼容点 1 条互不重复）、选中非 `latest_candidate` 时 warning、`source.issue_url` 与 evidence 不一致时 warning。校验**不判断语义等价性、摘录诚实性或 verdict 是否正确**。有 error 必须修正后重跑；warning 可保留（如待确认字段）。`--strict` 把 warning 也视为失败，`--json` 输出机器可读结果。带 `--evidence` 时，若没有候选结论（`found` 不为 `true` 或 `candidates` 为空），按校验失败处理。退出码：`0` 校验通过；`3` 校验失败；`2` 参数或 JSON 解析错误。

### 5. 渲染并交付

```bash
bcr render "$ART_DIR/application.json" --evidence "$ART_DIR/evidence.json" --out "$ART_DIR/不兼容变更申请.md"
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
| `scripts/bcr.py` | CLI：collect / validate / render / workdir / self-test |
| `scripts/test_bcr.py` | 离线契约测试，改任何脚本或 schema 后必跑 `bcr self-test` |
| `schemas/application.schema.json` | 申请表字段、枚举、二选一约束与渲染标签（唯一权威定义） |
| `schemas/evidence.schema.json` | collect 输出的证据包结构 |
| [references/field-rules.md](references/field-rules.md) | 每个字段的取值规则、枚举语义、默认值与确认信号 |
| [references/adaptation-guide.md](references/adaptation-guide.md) | 适配指导写法与检查清单 |
| [references/compatibility-conclusion.md](references/compatibility-conclusion.md) | 候选评论识别与模型解读规则 |
| [references/example-application.json](references/example-application.json) | 实测示例：issue #1483 + PR #2673/#3048 |
| [references/example.md](references/example.md) | 上例渲染出的申请表 |