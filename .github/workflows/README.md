# Mirror to GitCode

GitHub（`phyloong/agent-skills`）是主仓库；本 workflow 在每次 push、分支/标签删除或手动触发时，把默认分支与标签镜像到 GitCode。

## 行为

- 从 GitHub 以 `--mirror` 克隆，认证用 `GITHUB_TOKEN`
- 把 GitHub 默认分支（`main`）强制推到 GitCode 的 `GITCODE_BRANCH`（`main`）
- 标签与 GitHub 对齐，多余的标签会删除
- 默认分支被删除时，同时删除 GitCode 上的对应分支

## 配置

在 GitHub 仓库 Settings → Secrets and variables → Actions 中配置：

| 名称 | 类型 | 说明 |
| --- | --- | --- |
| `GITCODE_TOKEN` | Secret | GitCode 访问令牌，需要仓库写权限 |
| `GITCODE_USER` | Variable | GitCode 用户名 |
| `GITCODE_REPO` | Variable | `owner/repo` 或完整仓库 URL 均可 |
| `GITCODE_BRANCH` | Variable | GitCode 侧分支名，默认 `main` |

GitCode 侧需要一个已存在的仓库；`--force` 会覆盖该分支，不要直接在 GitCode 上开发。

若返回 403，通常是令牌权限不足，或认证用户名需要改成 `oauth2`。
