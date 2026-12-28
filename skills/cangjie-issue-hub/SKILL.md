---
name: cangjie-issue-hub
description: 操作仓颉 Issue Hub（cangjie-issue-hub.99se.cn）：查询与分诊问题、改字段/负责人、备注、报告附件、闭环评价、改 RN 审批、GitCode 联动、导入、计划报表导出。用环境变量里的 Bearer 令牌调 REST API。
metadata:
  version: "0.3.0"
---

# Cangjie Issue Hub

仓颉 Issue Hub 是仓颉项目（`cangjie`、`bscangjie`）的问题汇总与分诊平台：多来源报告导入后归并为问题，再分配负责人、改状态、走 RN 与闭环评价审批，并与 GitCode issue 联动。本 skill 通过 `scripts/hub.py` 调它的 REST API（OpenAPI 0.3.0，60 路径 / 75 操作）。

触发词：Issue Hub、仓颉问题、问题分诊、问题单、row_version、闭环评价、改 RN、RN 审批、导入问题包、解决计划、plan-reports、GitCode issue 联动、cangjie-issue-hub.99se.cn。

## 调用方式

`hub` 在下文代表本 skill 目录下的 `run.sh`（macOS/Linux）、`run.cmd`（Windows cmd）或 `pwsh -File run.ps1`。不要直接写 `python`：Windows 上它可能只是 Microsoft Store 占位别名，封装会依次探测 `$PYTHON`、`python`、`py -3`、`python3`、`uv`。

```bash
hub probe-token                       # 令牌可用吗
hub issues --status pending_fix --component runtime --page-size 50
hub issue-get <issue_id> --with-notes
hub --help                            # 全部命令；hub <命令> --help 看选项
```

全局选项 `--json` `--base-url` `--token-env` `--timeout` 放在子命令前后都行。基址默认 `https://cangjie-issue-hub.99se.cn`，只接受 https（本机调试可用 `http://localhost`）。

## 令牌

认证是 `Authorization: Bearer <令牌>`。令牌有两种：个人令牌（继承个人角色）和来源凭证（只有创建时选的 scope：`import:write` `imports:read` `issues:read` `reports:read`）。令牌只从环境变量读取，**值不进命令行、不进输出、不进对话**。

1. 默认依次查找 `CANGJIE_ISSUE_HUB_TOKEN`、`ISSUE_HUB_TOKEN`、`CIH_TOKEN`。
2. 都没有时只列变量**名**去找：`Get-ChildItem Env: | Where-Object Name -match 'token|hub|cangjie' | Select-Object -ExpandProperty Name`（bash：`env | cut -d= -f1 | grep -iE 'token|hub|cangjie'`）。
3. `hub probe-token [变量名]` 确认：退出码 0 可用、1 被拒、2 未设置、3 网络或服务端错误（不代表令牌无效）。个人令牌或来源凭证访问 `/auth/session` 返回 401/403 但 `/projects` 通过时也算可用（`/auth/session` 面向浏览器会话）。
4. 其他命令用 `--token-env <变量名>` 传**名字**；`--token-env` 只接受变量名，传了令牌值会报错，且错误信息不回显它。
5. 以上都没有，请用户在自己的 shell 里 `export` / `setx` 后再继续；令牌在网页端「个人令牌」里创建，不要让用户把令牌贴进对话。

## 工作流

### 查询与读取

- `issues` 默认输出 TSV 摘要（`id issue_no status nature severity component assignee_display_name title`）和分页脚注；要完整字段加 `--json`。24 个筛选项见 `hub issues --help`，枚举见 [references/enums-and-schemas.md](references/enums-and-schemas.md)。
- 按北京日期筛创建时间时加 `--created-timezone Asia/Shanghai`（默认 UTC）。
- `issue-get <id> --with-notes --with-reports --with-history` 一次取全；`report-get <report_id>` 读正文，`attachment-download <attachment_id> --out <path>` 取附件（附件 id 在 `report-get` 的 `files[].id`）。
- `summary` 看计数，`plan-reports` 看解决计划与每日进展，`plan-xlsx --out plan.xlsx` 导出 Excel，`issue-export --out x.zip` 导出筛选结果（`--admin` 全量，仅管理员）。

### 修改：读 → 预览 → 确认 → 写 → 核对

1. `issue-get <id>` 读到 `row_version` 和当前值。
2. `issue-edit <id> --row-version <n> --status fixed --dry-run`，把将发送的请求展示给用户。
3. 用户确认后去掉 `--dry-run` 执行。
4. 再 `issue-get <id>` 核对结果（`--null` 清除类修改必须核对）。

负责人用 `issue-assign`；批量用 `issue-bulk-edit --item <id>:<row_version>`（≤100）；追加备注用 `note-add --body @note.md`。`@文件` / `@@`（以 `@` 开头读 UTF-8 文件，字面量 `@` 写成 `@@`）仅适用于多行/正文文本字段（`description_md`、`expected_behavior`、`actual_behavior`、`analysis_md`、`note_body`、`body`、`detail`、`reason`、`comment`、`problem_summary`、`impact_analysis`、`workaround`、`gitcode-create --value`），不适用于单行搜索/标识/URL 字段（`--q`、`--title`、`--submodule`、`--revision` 及各类 URL），因此 `--q "@Test"` 会原样按字面量发送。

### 审批与评价

- 闭环评价：`closure-review-set <id> --result thorough|incomplete|rejected`（仅管理员），`--clear` 清除评价、`--clear-detail` 发送 `detail: null`；PoC 用 `closure-poc-upload/download/delete`。改动已有评价走人工修正：`closure-correction-submit`，管理员 `closure-correction-review --decision approve|reject`。
- 改 RN：`rn-approval-submit <id> --problem-summary … --impact-analysis …`（服务端自动预审），撤回 `rn-approval-withdraw`，PM 审批 `rn-approval-review`。列表筛选用 `issues --rn-approval pending`。

### GitCode 联动

`gitcode-template` 看仓库模板 → `gitcode-suggest <id> --repository <仓库> --revision <分支>` 取填充建议 → `gitcode-create` 建 issue（`--value KEY=VALUE` 重复同名键成列表，或单独用 `--body-file`）。已有链接用 `gitcode-tracking-set` 改（`--clear-manual-prs` 清空手工 PR）；`gitcode-refresh` 刷新单条状态。仓库枚举 35 个，见参考文档；发布流程类接口受 Bearer 令牌限制（见下方「已知局限」），CLI 主要用于 `gitcode-tracking` / `gitcode-tracking-set` / `gitcode-refresh`。

### 导入

`import-validate` → `import-preview`（记下输出里的 `package_sha256`，并把各条 `operation`/重复检测给用户看）→ 用户确认 → `import-commit --preview-sha256 <package_sha256>`。撤销用 `import-revoke --batch-id … --reason …`。`--project` 选 `cangjie` 或 `bscangjie`。

### 其他端点

用户、来源、凭证、个人令牌、GitCode 刷新设置、RN 审批人名单没有专用命令，用 `request`：

```bash
hub request GET /api/v1/users --query account_status=pending
hub request PATCH /api/v1/sources/<id> --body '{"enabled": false}' --dry-run
```

`request` 只接受 `/api/` 开头的路径，不跟随重定向，不允许覆盖 `Authorization`。完整端点表在 [references/api-reference.md](references/api-reference.md)。

## 写操作守则

每个写命令都有 `--dry-run`（不联网，Authorization 脱敏）。

- **先预览再执行**：写之前总是先 `--dry-run` 把请求体展示给用户。
- **需要用户明确确认后才执行**：`issue-merge`、`issue-split`、`issue-bulk-edit`、`import-commit`、`import-revoke`、`gitcode-create`、`closure-review-set`、`closure-correction-review`、`rn-approval-review`、任何带 `--force` 的命令，以及所有对用户/来源/凭证/令牌的 `request` 写调用。
- **row_version 过期（409）**：重新 `issue-get`，把差异告诉用户，由用户决定是否基于新数据重做；原样重试会覆盖别人的修改。响应带 `merged_into_id` 说明该问题已被合并，改用目标问题。`--fetch-version` 绕过了「基于看到的内容修改」这一保护，只在用户放行时使用。
- **部分成功**：修改负责人后若提示本地修改已保存但 GitCode 负责人写回失败（stderr 含 `GitCode assignee writeback failed`），不要重提修改；对失败项 `issue-assign-sync <id>`，仍失败就把 `issue_url` 与 `code` 交给用户。
- **一次性密钥**：创建来源凭证/个人令牌的响应里 `token` 默认显示为 `***`。只有用户明确要求才加 `--reveal-token`，并提醒他立刻保存。
- **字段差异**：`--severity` 筛选可用 `unrated`，写入不可；拆分问题的 `--component` 只有 12 个值（没有 `arkts_interop` `arkui` `system_api`）；`--null FIELD` 只有 `assignee_id`、`gitcode_issue_url` 的清除语义有文档，其余用后必核对。
- **上传下载**：`--out` 已存在时拒绝覆盖，确认后加 `--overwrite`；服务端 413 会给出 `limit_bytes`。

## 退出码

| 码 | 含义 |
|---|---|
| 0 | 成功 |
| 1 | 服务端拒绝或业务错误（401/403/404/409/413/422/5xx，`stderr` 有 `code` `location` 与提示） |
| 2 | 用法或配置错误（参数不合法、缺令牌、base URL 非 https），未发请求 |
| 3 | 网络错误（`probe-token` 另有含义，见上） |

## 已知局限

- 接口契约来自 OpenAPI 0.3.0 文件；25 个常用只读端点已于线上实测通过，写操作仍以离线契约测试为准；Bearer 方式由使用方确认，OpenAPI 未声明 `securitySchemes`。首次使用先 `probe-token`，再做一次只读 `issues --page-size 20`。
- 线上实测 `page_size` 只接受 `20 | 50 | 100`（OpenAPI 未写该枚举，`1/5/10/25/30/200` 均返回 422）。
- 线上实测 `gitcode-template` 等 GitCode 发布接口对 Bearer 令牌返回 `403 [browser_required]`，仅支持浏览器会话；管理员接口（如 `gitcode/settings`、`gitcode/refresh`、`batches`）对非授权令牌返回 `403 [forbidden]`。
- 站点位于 Cloudflare 后，新建 TLS 连接偶发握手超时、响应传输偶发中断；客户端仅在 TCP/TLS 握手阶段对所有方法自动重试最多 3 次（单次 8 秒），同时启用 `Accept-Encoding: gzip` 并对 `GET` 的传输中断（如 `IncompleteRead`）最多重试 3 次，绝不重试已发出的写请求。
- 网页登录走 GitCode OAuth（浏览器流程），CLI 不支持；令牌需在网页端创建。
- 38 个 GET 端点中有 8 个响应为 `{}` 空 schema（`projects`、`attachment-preview`、`auth/session`、`gitcode-template`、`users`、`gitcode-tracking`、`gitcode/settings`、`gitcode/refresh`），CLI 原样输出 JSON；其余 GET 均有类型化 schema（例如 `rn-approvals` 返回 `RnApprovalRow[]`，含 14 个类型化字段）。
- 附件、PoC、导入包的大小上限由服务端决定，本地不预判。

## 文件

| 路径 | 内容 |
|---|---|
| `run.sh` / `run.cmd` / `run.ps1` | 解释器探测封装 |
| `scripts/hub.py` | CLI：命令 → 端点映射的唯一实现 |
| `scripts/client.py` | 枚举、校验、请求构造、令牌解析、错误解析（纯标准库） |
| `scripts/test_hub.py` | 离线契约测试，改任何脚本后必跑：`hub self-test` |
| [references/api-reference.md](references/api-reference.md) | 全部 75 个操作：命令、端点、请求体、响应 |
| [references/enums-and-schemas.md](references/enums-and-schemas.md) | 枚举、上限、`row_version`、错误体、部分成功、`null` 语义 |
