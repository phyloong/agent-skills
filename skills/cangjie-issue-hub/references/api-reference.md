# API 参考（OpenAPI 0.3.0，60 路径 / 75 操作）

`hub` 指 `<SKILL 目录>/run.sh`（Windows：`run.cmd`）。基址 `https://cangjie-issue-hub.99se.cn`，所有路径以 `/api/v1` 开头（下表省略）。认证 `Authorization: Bearer <令牌>`（OpenAPI 未声明 `securitySchemes`，来自使用方确认）。

标记：🔒 写操作（带 `--dry-run`）；📦 响应是二进制（`--out` 保存）；`request` 表示无专用命令，用 `hub request` 调用。枚举、上限、`row_version`、部分成功见 [enums-and-schemas.md](enums-and-schemas.md)。

OpenAPI 在 `PUT /issues/{id}/closure-review` 注明「仅管理员及其个人令牌可调用」，在 `summary` 中标注了 `POST /closure-review-corrections/{request_id}/review`（管理员审批）与 `POST /rn-approvals/{request_id}/review`（PM 审批人），并在 `/admin/*` 路径上用路径名暗示管理员；其余接口没有权限说明，以服务端 401/403 为准。

## 认证与元数据

| 命令 | 端点 | 说明 |
|---|---|---|
| `probe-token` | `GET /auth/session`，被拒时再 `GET /projects` | 退出码 0 可用 / 1 被拒 / 2 未设置 / 3 无法判定 |
| `request` | `GET /auth/gitcode/login` | 307，浏览器 OAuth 起点；`request` 会返回 `location` 而不跟随 |
| `request` | `GET /auth/gitcode/callback?state&code&error` | 307，浏览器回调，CLI 不用 |
| `request` | `GET` / `POST /auth/gitcode/issue-authorization` | GET 实测返回 `{"authorized": bool}`；POST 触发授权（响应无 schema） |
| `request` | `GET /auth/session` | 当前会话（响应无 schema） |
| `request` | `POST /auth/logout` | 204 |
| `projects` | `GET /projects` | 项目列表（实测返回 `[{key, label, components[]}]`） |
| `summary` | `GET /dashboard/summary?project` | `DashboardSummary`：按状态/性质/组件的计数 |
| `submodules` | `GET /issue-submodules?project` | `string[]` |
| `assignees` | `GET /assignees?project`；`--eligible` → `GET /assignees/eligible` | `{id, display_name}[]`；eligible 无 project 参数 |
| `issue-batches` | `GET /issue-batches?project` | 批次选项，给 `--batch-id` 用 |

## 问题：读取与导出

| 命令 | 端点 | 说明 |
|---|---|---|
| `issues` | `GET /issues` | 24 个查询参数，全部是 `issues --help` 里的选项；返回 `Page_IssueListRow_`（`items total page page_size`）。默认 TSV 摘要，`--json` 完整输出 |
| `issue-get <id>` | `GET /issues/{id}` | `IssueDetail`，含 `row_version`；`--with-notes/--with-reports/--with-history` 合并输出 |
| `issue-history <id>` | `GET /issues/{id}/history` | `HistoryRow[]`：`action` `changes` `actor_*` `reason` |
| `issue-export` 📦 | `GET /issues/export` | 24 个筛选参数 + `issue_id[]`（≤100）+ `format`（`markdown`\|`csv`）；返回 ZIP |
| `issue-export --admin` 📦 | `GET /admin/issues/export?format` | 全量导出，`markdown`\|`json`，默认 `json` |

## 问题：修改

| 命令 | 端点 | 请求体 | 说明 |
|---|---|---|---|
| `issue-edit` 🔒 | `PATCH /issues/{id}` | `IssueEdit`：`row_version` 必填，其余可选 | 响应 `IssueMutationResult`，可含 `gitcode_sync_failures`；`note_body` 同事务追加备注 |
| `issue-bulk-edit` 🔒 | `POST /issues/bulk-edit` | `{items:[{issue_id,row_version}], changes}` | `changes` 仅 7 个字段：`submodule` `planned_resolution_date` `component` `nature` `status` `compatibility_blocked` `assignee_id`；响应 `{updated, items, gitcode_sync_failures}` |
| `issue-assign` 🔒 | `POST /issues/{id}/assign` | `{row_version, assignee_id\|null}` | 响应 `IssueMutationResult` |
| `issue-assign-sync` 🔒 | `POST /issues/{id}/assign/sync` | 无 | 重试 GitCode 负责人同步 |
| `issue-merge` 🔒 | `POST /issues/merge` | `{survivor, sources[1..100], reason}` | 响应 `{survivor_id, source_ids, moved_report_count}`；被合并问题的后续请求预计返回 409 并带 `merged_into_id`（由 `ArchiveErrorResponse` 推断） |
| `issue-split` 🔒 | `POST /issues/{id}/split` | `{row_version, report_ids[1..500], issue:NewIssue, reason}` | `NewIssue.component` 只有 12 个值；响应 `{origin_id, new_issue_id, moved_report_count}` |

`IssueEdit` 字段：`title` `description_md` `component` `nature` `status` `severity`（不含 `unrated`）`handling_suggestion` `submodule` `planned_resolution_date` `assignee_id` `gitcode_issue_url` `expected_behavior` `actual_behavior` `analysis_md` `note_body` `is_synced` `compatibility_blocked` `has_poc`。每个字段对应同名连字符选项（`--planned-resolution-date`）。`resolution_md` 只读。

## 备注、报告、附件

| 命令 | 端点 | 说明 |
|---|---|---|
| `notes <id>` | `GET /issues/{id}/notes` | `NoteRow[]` |
| `note-add <id>` 🔒 | `POST /issues/{id}/notes` | `{body}` 1..4000；201 |
| `note-delete <id> <note_id>` 🔒 | `DELETE /issues/{id}/notes/{note_id}` | 204 |
| `reports <id>` | `GET /issues/{id}/reports` | `ReportRow[]` |
| `report-get <report_id>` | `GET /reports/{report_id}` | `ReportDetail`：正文 `text`、`files[]`（附件 id 在 `files[].id`）、`reviewed_example` |
| `attachment-preview <id>` | `GET /attachments/{id}/preview` | JSON 预览（实测文本附件返回 `{kind, text, ...}`） |
| `attachment-download <id>` 📦 | `GET /attachments/{id}/download` | 原始文件 |

## 闭环评价

| 命令 | 端点 | 说明 |
|---|---|---|
| `closure-review-set <id>` 🔒 | `PUT /issues/{id}/closure-review` | `{result: thorough\|incomplete\|rejected\|null, detail?\|null}`；**仅管理员及其个人令牌**；`--clear` 发 `result: null`，`--clear-detail` 发 `detail: null`（与 `--detail` 互斥）；网页端只读 |
| `closure-poc-download <id>` 📦 | `GET /issues/{id}/closure-review/poc` | PoC ZIP |
| `closure-poc-upload <id>` 🔒 | `PUT /issues/{id}/closure-review/poc` | multipart 字段 `file`；响应 `IssueDetail` |
| `closure-poc-delete <id>` 🔒 | `DELETE /issues/{id}/closure-review/poc` | 响应 `IssueDetail` |
| `closure-corrections <id>` | `GET /issues/{id}/closure-review-corrections` | `{closure_review, items[], can_approve, ...}` |
| `closure-correction-submit <id>` 🔒 | `POST /issues/{id}/closure-review-corrections` | `{target_review(默认 thorough), reason, force(默认 false)}`；201 |
| `closure-correction-withdraw <request_id>` 🔒 | `POST /closure-review-corrections/{request_id}/withdraw` | |
| `closure-correction-review <request_id>` 🔒 | `POST /closure-review-corrections/{request_id}/review` | `{decision, comment?}`；管理员审批 |

## 改 RN 审批

| 命令 | 端点 | 说明 |
|---|---|---|
| `rn-approvals <id>` | `GET /issues/{id}/rn-approvals` | `RnApprovalRow[]` |
| `rn-approval-submit <id>` 🔒 | `POST /issues/{id}/rn-approvals` | `{problem_summary, impact_analysis, workaround?, force?(默认 false)}`；提交前服务端自动预审；201 |
| `rn-approval-withdraw <request_id>` 🔒 | `POST /rn-approvals/{request_id}/withdraw` | 撤回待审批申请 |
| `rn-approval-review <request_id>` 🔒 | `POST /rn-approvals/{request_id}/review` | `{decision, comment?}`；PM 审批人 |
| `request` | `GET` / `PUT /admin/rn-approvers` | 审批人名单：`{approver_ids, approvers[], candidates[]}`；PUT 体 `{user_ids[≤200]}` |

## GitCode 联动

| 命令 | 端点 | 说明 |
|---|---|---|
| `gitcode-template` | `GET /gitcode/issue-template?repository` | 仓库的 issue 模板；**实测对个人令牌返回 `403 [browser_required]`**（发布需浏览器会话） |
| `gitcode-suggest <id>` | `POST /issues/{id}/gitcode/suggest` | `{repository, revision}`，生成填充建议（属于发布流程，个人令牌可能返回 `403 [browser_required]`） |
| `gitcode-create <id>` 🔒 | `POST /issues/{id}/gitcode/create` | `IssueSubmission {repository, revision, title, values}`；未传 `--body-file` 时 `--repository` / `--revision` / `--title` 必填（`--body-file` 与这三项及 `--value` 互斥）；在 GitCode 创建 issue（属于发布流程，个人令牌可能返回 `403 [browser_required]`） |
| `gitcode-tracking <id>` | `GET /issues/{id}/gitcode` | 跟踪信息（实测返回 `{row_version, status, issue_url, manual_prs, pulls[]}`） |
| `gitcode-tracking-set <id>` 🔒 | `PUT /issues/{id}/gitcode` | `{row_version, issue_url\|null, manual_prs?\|null}`；`issue_url` 必填但可为 `null`；`--clear-manual-prs` 发 `manual_prs: null`（与 `--manual-pr` 互斥） |
| `gitcode-refresh <id>` 🔒 | `POST /issues/{id}/gitcode/refresh` | 刷新单条状态，响应 `IssueDetail` |
| `request` | `GET` / `PUT /gitcode/settings` | 全局刷新设置 `{enabled, interval_minutes 1..10080, request_interval_ms 100..60000(默认 600)}` |
| `request` | `GET` / `POST /gitcode/refresh` | GET 刷新状态；POST 触发全量手动刷新（202） |

## 导入

上传类（`import-validate` / `import-preview` / `import-commit`）均为 multipart，字段 `file`（ZIP），`project` 查询参数默认 `cangjie`；`batches` 的 `project` 可为空且无默认值。

| 命令 | 端点 | 说明 |
|---|---|---|
| `import-validate` | `POST /imports/validate` | `{valid, item_count, replay_batch_id}`，不落库 |
| `import-preview` | `POST /imports/preview` | `ImportPreview`：`items[]`（`operation: create\|attach`、重复检测）、`package_sha256`、`replay_batch_id`；不落库 |
| `import-commit` 🔒 | `POST /imports` | 落库，响应 `Receipt {batch_id, created, attached, items[]}`；可带请求头 `X-Import-Preview-Sha256`（小写 64 位十六进制，对应 `package_sha256`；语义为推断，OpenAPI 未说明） |
| `batches` | `GET /imports?page&project` | `Page_BatchRow_` |
| `batch-get <id>` | `GET /imports/{batch_id}` | `BatchRow`，含回执 |
| `import-download <id>` 📦 | `GET /imports/{batch_id}/original` | 原始包 |
| `import-revoke` 🔒 | `POST /imports/revoke` | `{batch_ids[1..50], reason}`；响应 `{revoked_batches, withdrawn_issues, retained_issues}` |

## 计划报表

| 命令 | 端点 | 说明 |
|---|---|---|
| `plan-reports` | `GET /plan-reports?project` | `PlanProgressResponse`：计划区间、每日计划/实际/增量、按负责人拆分 |
| `plan-xlsx` 📦 | `GET /plan-reports/plan.xlsx?project` | Excel |

## 管理与账号（只能用 `request`）

这些接口涉及账号、来源、凭证、令牌，改动影响他人，调用前必须得到用户明确确认。

| 端点 | 请求 | 响应 |
|---|---|---|
| `GET /users?page&account_status` | — | 无 schema |
| `PATCH /users/{user_id}` | `{role?, account_status?}` | 无 schema |
| `GET /sources?page` / `POST /sources` | POST `{source_key(^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$), name, description?}` | `Page_SourceRow_` / `SourceRow`（201） |
| `PATCH /sources/{source_id}` | `{name?, description?, enabled?}` | `SourceRow` |
| `GET /credentials?page` / `POST /credentials` | POST `{name, source_id, scopes[], expires_at?}` | `Page_CredentialRow_` / `IssuedCredential`（201，含一次性 `token`） |
| `POST /credentials/{credential_id}/revoke` | — | `CredentialRow` |
| `GET /personal-tokens?page` / `POST /personal-tokens` | POST `{name, expires_at?}` | `Page_TokenRow_` / `IssuedToken`（201，含一次性 `token`） |
| `POST /personal-tokens/{token_id}/revoke` | — | `TokenRow` |
| `GET /personal-tokens/{token_id}/audit?page` | — | `Page_TokenAuditRow_` |

示例：

```bash
hub request GET /api/v1/users --query account_status=pending
hub request PATCH /api/v1/sources/<source_id> --body '{"enabled": false}' --dry-run
hub request GET /api/v1/gitcode/refresh
hub request POST /api/v1/personal-tokens --body '{"name":"ci"}'   # 响应里的 token 默认显示为 ***
```
