# 兼容性结论：候选评论与模型解读

兼容性结论来自 PR 评论，由机器人或维护者在 PR 族中发布。脚本只识别带标记的候选评论并原样保留，**判定 verdict、提取不兼容点、读取依据与提交地址都由模型阅读原文完成**，脚本不解析结论语义。

## collect 只识别候选评论

评论正文中出现以下任一标记即视为候选（`collect` 只做标记匹配）：

- `【兼容性结论】…`
- `【兼容性检查】…`（实测形态）
- 行首 `兼容性结论：…`（半角/全角冒号）

`collect` 在 PR 族全部 PR 的评论中收集所有带标记的评论，每条保留原文与元数据，输出到 `evidence.compatibility_conclusion`：

```json
{
  "found": true,
  "candidates": [
    {
      "comment_id": 214517400,
      "pr_url": "https://gitcode.com/Cangjie/cangjie_test/merge_requests/3048",
      "author": "phyloong",
      "created_at": "2026-12-28T15:11:08+08:00",
      "body": "【兼容性检查】不兼容（未通过）\n…",
      "shared_across_family": true
    }
  ],
  "latest_candidate": { "…": "与最后一条候选相同" },
  "warnings": []
}
```

- `body` 是评论原文，不截断、不改写；`shared_across_family` 表示评论是否含“同 Issue 关联 PR 共享此结论”。
- `candidates` 按 `(created_at, comment_id, pr_url)` **升序**排列；`latest_candidate` 是最后一条（最新的候选）。
- 存在多条候选时，`warnings` 给出提示，需要模型核对内容与时间；脚本不比较语义，也不合并候选。
- 没有任何带标记的评论时：`found=false`、`candidates=[]`、`latest_candidate=null`，`warnings` 说明未找到结论，`collect` **退出码 4**。此时不要自行判断或编造结论。
- `collect` 不产出 verdict、不提取不兼容点、不解析依据或提交地址；这些字段也不存在于 evidence 结构中。

## 模型的 verdict 判定规则

模型阅读所选候选评论的原文，判定 `verdict`，只允许 `incompatible` / `compatible` 两个值（`unknown` 表示无法定值，必须停止填表并向用户确认）。

| 原文首行/正文语义 | `verdict` | 申请表分支 |
|---|---|---|
| `不兼容` / `未通过` / `不能通过` / `无法通过` / `难以通过` / `不通过` / `没有通过` / `非兼容` | `incompatible` | `is_compatible=不兼容变更`（或`废弃变更`），`breaking_justification` |
| `误报` / `兼容` / `通过`（正向语义） | `compatible` | `is_compatible=兼容变更`，`compatible_clarification` |
| `待定` / `待确认` / 看不出结论 | `unknown` | 停止填表，向用户确认 |

阅读语义时遵循以下规则（它们是给模型的理解指导，不是脚本里的正则优先级）：

- **否定“不兼容”等于兼容**：`无不兼容` / `非不兼容` / `不是不兼容` / `不涉及不兼容` / `不构成不兼容` / `不存在不兼容` / `不存在任何不兼容` / `未发现不兼容` / `未发现不兼容问题` / `没有发现不兼容` / `没有发现不兼容问题` / `不属于不兼容` 等，按兼容处理（如“兼容（无不兼容变更）”“通过（确认无不兼容问题）”“非不兼容变更”“未发现不兼容问题”均为 `compatible`）。
- **`非兼容` 是不兼容**：`非兼容` 表示否定“兼容”，判为 `incompatible`，不要把它当作 `非不兼容` 消解（如“非兼容变更”为 `incompatible`）。
- **否定“误报”不等于兼容**：`不是误报` / `并非误报` / `非误报` / `误报不成立` / `误报不属实` 不构成正向“误报”（如“不兼容，非误报”“不是误报，确实不兼容”“误报不成立，确实不兼容”均为 `incompatible`）。
- **正向“误报/兼容/通过”是兼容**：明确说“误报”“兼容”“通过”时判 `compatible`；正向“误报”优先于普通“不兼容”字面（如“误报：原不兼容结论不成立”“不兼容结论为误报，实际兼容”均为 `compatible`）。
- **待定/待确认先停**：`待定` / `待确认` 判为 `unknown`，不要因为里面含“兼容”二字就判 `compatible`（如“兼容性待定”应停止并询问用户）。
- **否定“通过”是不兼容**：`未通过` / `不通过` / `不能通过` / `无法通过` / `难以通过` / `没有通过` 都表示未通过，判为 `incompatible`。

## 不兼容点的提取

模型从所选候选评论的正文中逐条提取不兼容点，写入 `incompatibility_response.points`：

- **逐条提取**：每条不兼容点单独成项，不合并、不漏条；`index` 从 1 开始连续递增（1..N）。
- **双语重复**：评论可能先中文列点、后英文重复列点。若第二组编号从 1 重新开始且内容是前一组翻译，只保留第一组，不重复列点；是否重复由模型按语义判断，脚本不做去重。
- **嵌套编号是子项**：缩进更深、隶属于当前点的编号（如某点下的 `1.`/`2.` 子项）是该点正文的一部分，不要拆成独立不兼容点。
- **无编号整段为一条**：评论没有编号列表时，把结论相关的整段正文作为单条 `index=1`。即使候选正文没有编号或只有一行，也必须构造至少 1 条 `incompatibility_response.points`（`index=1`，对应原检测点或整段结论）；兼容/误报分支 `mode=compatible_clarification` 时逐条写 `clarification`。
- **覆盖编号点内的独立子句**：每个编号点内部可能包含多个独立子句（如范围限定、正反对照实验、例外条件、兼容入口现状）。回应对应 `point` 时须逐一覆盖这些关键信息，不要只回应前半句；涉及关键范围或对照的子句建议一并收入 `analysis.evidence_quotes`。
- **不将“未提供”升级为“不可能”**：若评论陈述“当前 PR 未提供兼容入口/适配层”等事实，回应时须如实转述，不得自行放大为“语言/平台/ABI 在技术上不可能支持”。
- 这些判断全部由模型阅读完成；脚本不提取不兼容点，也不核对点是否“提全”（只在 `validate` 中检查 `index` 连续性和摘录条数）。

## 依据与提交地址

- **依据**：评论里 `依据：owner/repo#n` 或 GitCode PR URL（`https://gitcode.com/owner/repo/merge_requests/n`，也可为 `/pull/n`、`/pulls/n`），可能出现在 Markdown 链接 `[文字](url)`、尖括号 `<url>` 或括号中。模型读出它作为来源参考；它不是 evidence 的结构化字段。
- **提交地址**：评论里可能给出提交链接，形式包括裸 URL、尖括号 `<url>`、Markdown 链接 `[文字](url)`、全角括号 `（url）`；链接后紧跟中文标点（`，。；、！？`）时在标点处截断，并清理尾部 `。.,;)}` 等多余字符。该链接由模型从原文读取，交付时告知用户；**不要自动提交或调用提交接口**，它也不是 evidence 的结构化字段。

## 出处与逐字摘录（填表约束）

- `source.compatibility_conclusion` 必填，五个字段全部从所选候选原样填写：
  - `verdict`：模型按上文规则判定的 `incompatible` / `compatible`；
  - `comment_id`、`pr_url`、`author`、`created_at`：复制所选候选评论的元数据，不改写。
- `analysis.evidence_quotes` 必须包含所选评论原文的**逐字摘录**：
  - 至少 1 条 verdict 行（或明确表达结论的那一行）+ 每个不兼容点各 1 条（兼容/误报分支每个澄清点算 1 条），且摘录之间互不重复；
  - 摘录必须是原文中连续出现的片段（`validate --evidence` 会做空白归一化后的子串匹配）；
  - 即使候选正文无编号或只有一行，也要提供至少 2 条互不相同的摘录：一条取 verdict 行/整行，另一条取正文中另一段连续片段（如原因句、括号内判定片段；若正文只有一行，可分别取完整行与其包含的核心判定短语）；
  - 不能把同一子串重复两次（去重只计 1 条）；额外放入的、在原文中匹配不上的摘录不计入满足条数。
- `validate --evidence` 只做**机械校验**：候选非空、`source` 与候选评论按 `comment_id + pr_url` 匹配、`verdict` 与 `is_compatible` 分支一致、逐字摘录去空白后的匹配条数达到“1 + 不兼容点数”；它**不判断**摘录是否语义等价、verdict 是否正确、模型是否诚实，这些依赖模型忠实阅读原文。

### 兼容/误报单行候选的最小片段示例

候选评论正文仅一行时：`【兼容性检查】兼容（通过）误报：原结论不成立`。即使正文无编号或只有一行，仍须构造至少 1 条 `points`（`index=1`，对应原检测点或整段结论），兼容分支用 `mode=compatible_clarification` 逐条写 `clarification`；`evidence_quotes` 至少 2 条互不相同且均为原文连续子串：一条取整行/verdict 行，另一条取正文中的核心判定短语（如「误报：原结论不成立」），不能把同一子串重复两次（去重只计 1 条）。

以下为 application 片段（只展示兼容分支相关字段，不含其余必填字段）：

```json
{
  "source": {
    "compatibility_conclusion": {
      "verdict": "compatible",
      "comment_id": 214517400,
      "pr_url": "https://gitcode.com/Cangjie/cangjie_test/merge_requests/3048",
      "author": "phyloong",
      "created_at": "2026-12-28T15:11:08+08:00"
    }
  },
  "is_compatible": "兼容变更",
  "incompatibility_response": {
    "mode": "compatible_clarification",
    "points": [
      {
        "index": 1,
        "incompatibility_point": "原检测点或整段结论（无编号或单行时按整段填写）",
        "response": {
          "clarification": "说明原检测点为何是误报以及实际兼容的依据"
        }
      }
    ]
  },
  "analysis": {
    "evidence_quotes": [
      "【兼容性检查】兼容（通过）误报：原结论不成立",
      "误报：原结论不成立"
    ]
  }
}
```

## 冲突与选择

- 默认选择 `latest_candidate`（按时间最新的候选评论）。
- 不同候选的结论或要点冲突时，以最新的候选为准，并在交付时把冲突提示给用户；不要把不同候选的点混合。
- 如果因为特殊原因选择非 `latest_candidate` 的候选，必须在 `analysis.open_questions` 说明原因；`validate --evidence` 会给出 warning（不是 error）。
- 评论写明“同 Issue 关联 PR 共享此结论”（`shared_across_family=true`）时，该结论对整个 PR 族生效，引用 PR 族内任一 PR 上的该候选均可。
- 没有候选评论（`found=false`）时不得编造结论或兼容性点，停止填表并向用户说明缺失。