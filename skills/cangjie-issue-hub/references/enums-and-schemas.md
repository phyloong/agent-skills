# 枚举与数据契约

来源：OpenAPI 0.3.0（`info.version`）。机器可读版本在 `scripts/client.py` 顶部，改动时两处同步，`self-test` 会校验个数与不对称项。

## 枚举

| 名称 | 取值 | 备注 |
|---|---|---|
| `project` | `cangjie` `bscangjie` | issue / 导入写入 / plan 端点省略时服务端默认 `cangjie`；`GET /api/v1/imports`（`batches`）的 `project` 可为 `null` 且**无默认值**；CLI 不传则不发该参数 |
| `component`（15） | `frontend_codegen` `frontend_sema_chir` `frontend_macro_parse` `backend_llvm` `runtime` `stdlib` `toolchain` `ide_plugin` `cjmp` `interop` `st_petersburg` `arkts_interop` `arkui` `system_api` `unassigned` | 筛选、编辑、批量编辑用这 15 个 |
| `component`（拆分，12） | 上表去掉 `arkts_interop` `arkui` `system_api` | 仅 `issue-split` 的 `NewIssue.component`，默认 `unassigned` |
| `nature` | `unclassified` `not_an_issue` `functional_defect` `security_issue` `suspected_security` `deferred_resolution` | |
| `severity`（写入） | `critical` `high` `medium` `low` `info` | `IssueEdit` / `NewIssue` |
| `severity`（筛选） | 上表 + `unrated` | 只有 `issues` / `issue-export` 的 `--severity` 接受 `unrated` |
| `status` | `pending_analysis` `pending_fix` `in_progress` `fixed` `no_fix_required` | |
| `handling_suggestion` | `change_code` `change_docs` `change_rn` | 筛选时另有 `unset` |
| `rn_approval`（筛选） | `pending` `approved` `rejected` `none` | 问题自身的 `rn_approval_status` 只有前三个 |
| RN / 修正申请 `status` | `pending` `approved` `rejected` `withdrawn` | |
| `closure_review` | `thorough` `incomplete` `rejected` | 筛选时另有 `unset` |
| `closure_correction`（筛选） | `pending` | |
| `sort` | `created_at` `updated_at` `issue_no` `title` `report_count` `has_poc` | 默认 `created_at` |
| `order` | `asc` `desc` | 默认 `desc` |
| `created_timezone` | `UTC` `Asia/Shanghai` | 默认 `UTC`；按北京日期筛选时必须传 `Asia/Shanghai` |
| 导出 `format`（筛选导出） | `markdown` `csv` | 默认 `markdown` |
| 导出 `format`（`--admin` 全量） | `markdown` `json` | 默认 `json` |
| 审批 `decision` | `approve` `reject` | RN 审批与闭环修正通用 |
| `role` | `admin` `member` `tester` | `PATCH /users/{id}` |
| `account_status` | `pending` `approved` `rejected` `disabled` | `GET /users` 筛选与 `PATCH /users/{id}` |
| 来源凭证 `scopes` | `import:write` `imports:read` `issues:read` `reports:read` | `POST /credentials`，1..4 个且不重复 |

### GitCode 仓库（35，`repository`）

`cangjie_compiler` `cangjie_runtime` `cangjie_stdx` `cangjie_tools` `llvm-project` `vscode_cangjie` `cangjie_debug_adapter` `cangjie_deveco_plugins` `arkcompiler_cangjie_ark_interop` `arkui_arkui_cangjie_wrapper`，以及 25 个 `<域>_<域>_cangjie_wrapper`：`ability` `accesscontrol` `applications` `arkweb` `bundlemanager` `communication` `connectivity` `distributeddatamgr` `filemanagement` `global` `graphic` `hiviewdfx` `location` `multimedia` `netmanager` `notification` `powermgr` `request` `security` `sensors` `startup` `telephony` `testfwk` `time` `window`（每个写作 `<域>_<域>_cangjie_wrapper`，如 `time_time_cangjie_wrapper`）。

## 长度与数量上限

| 字段 | 上限 |
|---|---|
| `title`（`IssueEdit` / `NewIssue`） | 1..256（无换行限制）；GitCode `IssueSubmission.title` 1..255，不含换行（`^[^\r\n]+$`） |
| `description_md` / `analysis_md` | `description_md` 1..65536；`analysis_md` ≤65536 |
| `expected_behavior` / `actual_behavior` | ≤16384 |
| `submodule` | 写入（`IssueEdit` / `BulkChanges`）1..128，不含换行（`^[^\r\n]+$`）；查询筛选 ≤128（无 `minLength`、无换行限制） |
| `gitcode_issue_url` / `manual_prs[]` / `issue_url` | `gitcode_issue_url` 1..480；`issue_url` / `manual_prs[]` ≤480 |
| 备注 `body` / `note_body` | 1..4000 |
| 闭环 `detail`（`ClosureReviewUpdate.detail`） | 0..4000（可空，无 `minLength`） |
| `reason`（合并 / 拆分 / 撤销导入） | 1..1000；`CorrectionCreate.reason` 为必填字符串（OpenAPI 0.3.0 无长度上限） |
| `CorrectionReview.comment` / `RnApprovalReview.comment` | 可空字符串（OpenAPI 0.3.0 无长度上限） |
| `RnApprovalCreate`（`problem_summary` / `impact_analysis` / `workaround`） | 前两项必填、`workaround` 可空（OpenAPI 0.3.0 无长度上限） |
| 查询 `q` / `revision` | `q` ≤256、`revision` ≤64（均无 `minLength`、无换行限制） |
| 筛选数组上限 | `batch_id` ≤100、`issue_id`（导出）≤100、`component` ≤15、`nature` ≤6、`status` ≤5 |
| 批量编辑 `items` / 合并 `sources` | 1..100 |
| 拆分 `report_ids` | 1..500 |
| 撤销导入 `batch_ids` | 1..50，不重复 |
| `manual_prs` | ≤50（可为 `null`） |
| `IssueSubmission.values` | ≤40 个键，值为字符串或字符串数组 |
| 管理接口字段上限 | `SourceCreate.source_key` ≤128（`^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$`）；`name`（`SourceCreate` / `SourceChange` / `CredentialCreate` / `TokenCreate`）1..256；`description`（`SourceCreate` / `SourceChange`）≤2000（可空）；`CredentialCreate.scopes` 1..4 且不重复；`RnApproversUpdate.user_ids` ≤200；`RefreshSettings`：`interval_minutes` 1..10080、`request_interval_ms` 100..60000（默认 600） |
| 分页 `page` / `page_size` | `page`：`issues` 1..1000000，其余列表（含 `batches` / `sources` / `credentials` / `personal-tokens` / `users` / `audit`）1..100000；`page_size` 仅 `issues` / `issue-export`，默认 `20`，**线上实测仅接受 `20` / `50` / `100`**（OpenAPI 未写 enum，其他值返回 422） |

## 乐观锁：`row_version`

`PATCH /issues/{id}`、`POST /issues/{id}/assign`、`POST /issues/{id}/split`、`PUT /issues/{id}/gitcode`、批量编辑的每个 item、合并的 survivor 与每个 source 都必须带当前 `row_version`（≥1）。版本过期时服务端返回 409。

- 读：`issue-get` 的响应里有 `row_version`。
- 写成功后会递增；同一问题连续修改要用新值。
- `--fetch-version` 在执行时才读版本，等于放弃「基于我看到的内容修改」的保护，只用于用户已明确放行的场景。

## 错误体 `ArchiveErrorResponse`

所有 4xx/5xx 都用同一结构；状态码 400 401 403 404 409 413 422 502 503 均有声明。

| 字段 | 含义 |
|---|---|
| `code` / `message` | 机器码与说明 |
| `location` | 出错字段路径（422 常见） |
| `errors` | 逐项校验详情 |
| `merged_into_id` | 问题已被合并时给出存活问题 id（多见于 409） |
| `limit_bytes` | 上传过大时的上限（413） |

## 部分成功：`gitcode_sync_failures`

`issue-edit` / `issue-assign` / `issue-bulk-edit` / `issue-assign-sync` 修改负责人后，服务端会把负责人写回 GitCode。写回失败时本地修改**已保存**，响应的 `gitcode_sync_failures[]`（`issue_id` `issue_no` `issue_url` `code`）列出失败项。

处理：不要重提原修改；对每个失败项执行 `issue-assign-sync <issue_id>` 重试同步，仍失败则把 `issue_url` 与 `code` 交给用户。

## `null` 的语义

- 文档化：`assignee_id` 为 `null` 清除负责人，`gitcode_issue_url` 为 `null` 清除链接（`PATCH /issues/{id}` 的 `description`）。
- 未文档化：`IssueEdit` 其余字段的 `null`（以及 `BulkChanges` 的 `null`）是「不修改」还是「清除」没有说明。`--null FIELD` 会照发 `null`，发完用 `issue-get` 核对实际效果。
- 未传的可选字段一律不进请求体（`additionalProperties: false` 的模型里多余的 `null` 可能改变语义）。

## 一次性密钥

`POST /credentials`（`IssuedCredential.token`）与 `POST /personal-tokens`（`IssuedToken.token`）只在创建响应里返回一次明文。`request` 默认把任意 `token` 字段输出成 `***`；确需显示才加 `--reveal-token`，且仅在用户明确要求时，输出会进入终端与对话上下文。
