---
name: gitcode-pr-review
metadata:
  version: "1.5.0"
description: GitCode 平台 Pull Request 自动化代码审查技能。当用户提供 GitCode PR URL 或提到"审查 GitCode PR"、"GitCode 代码评审"时触发。支持自动获取 PR 信息、执行安全/质量审查、发布行级评论到 GitCode。只读审查与 --dry-run 无需 Token；发布走 REST 需 Token，走 gitcode CLI 则用其登录态。
---

# GitCode PR Review

对 GitCode 平台的 Pull Request 进行自动化代码审查，识别潜在问题、安全漏洞并提供改进建议。

## 使用前提

- Git 一定需要；发布评论二选一：
  - **路径 A**：Python3 + requests（发布时才需要令牌）
  - **路径 B**：`gitcode` CLI（`bun add -g --trust atomgit-cli@latest`），登录态来自 `gitcode auth login` 或 `GC_TOKEN` / `GITCODE_TOKEN`

## 两条执行路径

| 环节 | 路径 A：REST 脚本 | 路径 B：gitcode CLI |
|------|-------------------|---------------------|
| 取 PR 信息 | `scripts/get_pr_info.py --url <PR链接>` | `gitcode pr view <n> -R <owner>/<repo> --json` |
| 取改动文件 | 同上加 `--files` | `gitcode pr diff <n> -R <owner>/<repo>` |
| 检出 PR | `git fetch` + `merge-requests/<n>/head`（见步骤 2） | `gitcode pr checkout <n> -R <owner>/<repo> --branch review-<n>` |
| 发评论 | `scripts/pr-comment.py --parse-report` | 同一条命令加 `--transport cli` |

报告解析、行级评论格式化只有一份实现（脚本），路径 B 只替换"怎么发"，两条路径不会各自漂移。

> Windows 上命令名必须写 `gitcode`。`gc` 与 Git 自带的 git-content 别名冲突，本文一律不写 `gc`。

### Token：只在需要时才用

只读公开仓库不需要令牌：`get_pr_info.py` 默认匿名，只有请求被 401/403 拒绝时才回退到环境里的默认变量名（`GITCODE_TOKEN` → `GC_TOKEN` → `GITCODE_ACCESS_TOKEN`）。`gitcode` CLI 用自己那两个名字。

确需令牌（私有仓库、REST 发布）时按顺序处理，**令牌值不进命令行、不进日志**：

1. 先看默认名字是否存在：`[ -n "$GITCODE_TOKEN" ]` 之类；三个都试一遍。
2. 一个都不存在，就从现有变量里找名字：`env | cut -d= -f1 | grep -iE 'token|gitcode|atomgit'`——只看名字，不看值。
3. 用探测脚本确认可用性：`python3 scripts/probe_token.py <变量名>`。退出码 0 可用、1 不可用（两种通道都被 401/403 拒绝）、2 未设置、3 网络或非鉴权错误（不代表令牌无效）。
4. 把**变量名**交给脚本：`--token-env <变量名>`。脚本内部读值，命令行上只有名字。
   探测和发布都先走 `Authorization` 头（令牌不进 URL）；被 401/403 拒绝时再用 `access_token` query 重试，两条通道都覆盖。
5. 以上都拿不到可用令牌，才向用户索取；拿到后先 `export` 再跑探测，不要让对方把令牌贴进对话。

## 输入参数

| 参数 | 说明 | 必填 | 示例 |
|------|------|------|------|
| PR 链接 | 页面地址，最省事 | 是* | `https://gitcode.com/user/repo/merge_requests/123` |
| 仓库 Clone 地址 | GitCode 仓库克隆地址 | 是* | `https://gitcode.com/user/repo.git` |
| PR 编号 | Pull Request 编号 | 是* | `123` |
| 本地仓库路径 | 已有的仓库目录 | 否 | `/home/user/myproject` |

> *注：给 PR 链接就够（`--url` 自动拆出 owner/repo/编号）；也可分开给 Clone 地址 + 编号；有本地仓库时 Clone 地址可从本地获取。

## 流程变量

执行中需记录以下变量：

| 变量名 | 说明 | 示例 |
|--------|------|------|
| `REPO_DIR` | 仓库绝对路径 | `/home/user/pr_review/myproject` |
| `HAS_LOCAL_REPO` | 是否使用已有仓库 | `true` / `false` |
| `ORIGINAL_BRANCH` | 原始分支名 | `main` |
| `HAS_STASH` | 是否执行了 stash | `true` / `false` |

> **重要**：`REPO_DIR` 最关键，后续 git 命令都必须使用 `git -C "$REPO_DIR"` 语法。

## 缓存机制

缓存文件：`~/.gitcode-pr-review/repo_cache.json`

格式：`{"repos": {"<仓库URL>": "<本地路径>"}}`

用途：下次审查相同仓库时自动使用缓存路径，无需重复询问。

---

## 审查流程

### 步骤 0: 确认工作环境

**先解析 PR 链接**：现网形态是 `https://gitcode.com/<owner>/<repo>/merge_requests/<n>`，接口路径是 `/pulls/<n>`，两种都认。仓库名上的 `.git`、链接上的查询串与锚点会自动丢掉；路径 A 直接把整条链接交给 `--url`，不要手工拆。

**首先检查缓存**：
1. 从 PR URL 提取仓库 URL
2. 读取缓存文件，检查是否有匹配路径
3. 验证路径有效性：有效则自动使用，无效则清理缓存

**缓存未命中时询问**：用户是否有仓库目录？

---

**情况 A：用户已有仓库**

1. 记录仓库绝对路径：`pwd` → `REPO_DIR`
2. 记录原始分支：`git -C "$REPO_DIR" branch --show-current`
3. 检查工作区状态，如有未提交修改则 stash
4. 继续步骤 2

---

**情况 B：用户没有仓库**

执行步骤 1 克隆仓库，然后继续步骤 2。

---

### 步骤 1: 克隆仓库

```bash
mkdir -p pr_review && cd pr_review && git clone <仓库地址> && pwd
```

**立即记录**：`REPO_DIR = <pwd输出>/<项目名>`

### 步骤 2: 获取 PR 分支

```bash
# 路径 A：强制 refspec，并先落到远端跟踪引用再建本地分支
#   - merge-requests/<n>/head 在 PR 被 force-push 后不是快进，普通 refspec 会被拒绝
#   - 上一轮残留的 review-<n> 若正被检出，直接 fetch 到同名分支会报 refusing to fetch into branch
git -C "$REPO_DIR" fetch <仓库地址> +merge-requests/<PR编号>/head:refs/remotes/pr-review/<PR编号>
git -C "$REPO_DIR" checkout -B review-<PR编号> refs/remotes/pr-review/<PR编号>

# 路径 B：交给 CLI，fork 与重复检出由它处理
gitcode pr checkout <PR编号> -R <owner>/<repo> --branch review-<PR编号>
```

> 同一个 PR 复查必须用上面的写法。`git fetch ... merge-requests/<n>/head:review-<n>` 在本地分支已存在时会被拒绝，报错看起来像"分支拉不下来"。

### 步骤 3: 验证变更范围（关键！）

> **常见错误**：`git diff origin/dev review-<PR>` 会显示所有累积差异，而非 PR 实际变更。

**正确方法**（任选其一，方法 0/1 最省事）：

```bash
# 方法 0：路径 B，diff 直接给出新侧行号
gitcode pr diff <PR编号> -R <owner>/<repo>

# 方法 1：通过 API（推荐）
python3 <技能目录>/scripts/get_pr_info.py --url <PR链接> --files
# 或分开给：python3 <技能目录>/scripts/get_pr_info.py <owner> <repo> <PR编号> --files

# 方法 2：merge-base —— 必须先更新 base 分支，否则合并基会退化成本地分支尖端
git -C "$REPO_DIR" fetch <仓库地址> <base分支>:refs/remotes/origin/<base分支>
git -C "$REPO_DIR" diff $(git -C "$REPO_DIR" merge-base origin/<base分支> review-<PR编号>) review-<PR编号> --stat

# 方法 3：查看 commits
git -C "$REPO_DIR" log origin/<base分支>..review-<PR编号> --oneline
```

> **实测坑**：本地 base 分支过期时，`merge-base` 会等于本地 base 尖端，`git diff` 退化成"全部累积差异"。实测某 PR 真实变更是 1 文件 +35 行，但过期 base 上算出来是 4.5MB、上百个文件。**先用方法 1 拿到权威文件列表**，merge-base 只用于交叉验证。

> 文件过大时 GitCode 只给 `too_large: true` 而不给 patch，脚本会在文件列表里打印提示。这类文件必须读本地完整内容再判断，行级评论要挑 diff 里确实出现的新侧行号。

### 步骤 4: 获取审查上下文

```bash
# 路径 A
python3 <技能目录>/scripts/get_pr_info.py --url <PR链接>
# 路径 B
gitcode pr view <PR编号> -R <owner>/<repo> --json
gitcode pr view <PR编号> -R <owner>/<repo> --comments   # 已有评论，避免重复发
```

输出包含：PR 基本信息、声称的修改点、文件变更、commits 信息。

**关键用途**：理解 PR 目的，验证修改是否全面覆盖声称的问题。

### 步骤 5: 执行代码审查

> **重要**：基于**完整文件内容**审查，而非仅看 diff。

**审查步骤**：
1. 获取变更文件列表（API）
2. 使用 Read 工具读取完整文件
3. 查看 diff 了解具体修改
4. **逐项执行审查清单**（见 `references/checklists.md`）
5. 综合分析输出报告

**详细审查清单**请参阅：[checklists.md](references/checklists.md)

### 步骤 6: 展示报告并确认发布

**先展示完整报告**，然后询问是否发布到 GitCode PR。

**用户确认后执行**：

**路径 A（REST）**——只有这条路径要令牌：

```bash
# 1. 确认变量可用（值不打印）；换了变量名就替换这里和下一行的名字
python3 <技能目录>/scripts/probe_token.py GITCODE_TOKEN

# 2. 传变量名，不传令牌值；PR 定位给链接即可
python3 <技能目录>/scripts/pr-comment.py -f <技能目录>/pr_review_report.md --parse-report \
  --url <PR链接> --token-env GITCODE_TOKEN
```

也可用 `REPO_OWNER` / `REPO_NAME` / `PR_NUMBER` 三个环境变量代替 `--url`。

**路径 B（gitcode CLI）**——不探测令牌、不需要 GITCODE_TOKEN：

```bash
gitcode auth status        # 未登录先 gitcode auth login，或设置 GC_TOKEN / GITCODE_TOKEN
python3 <技能目录>/scripts/pr-comment.py -f <技能目录>/pr_review_report.md --parse-report \
  --transport cli --url <PR链接>
```

> 报告里只有「潜在问题 / 改进建议 / 总体评价」三章会发布到 PR，前 4 章（PR 描述分析、修改全面性评估、变更概述、优点）只在本地展示。
>
> 「改进建议 / 总体评价」是**选填**的：没有行级评论之外的新内容就别写，脚本会跳过、不发整体评论。
>
> 评论尾部默认不加任何"由工具生成"之类的标识；需要时加 `--sign`。
>
> 想先核对评论体、不真的发出去：加 `--dry-run`，只打印将发布的内容，不调用 API。

**行级评论格式规范**请参阅：[comment-format.md](references/comment-format.md)

### 步骤 7: 清理和恢复

**情况 B（新克隆仓库）**：询问是否删除临时目录。只删本轮克隆出来的**仓库目录本身**：

```bash
# 先确认 REPO_DIR 指向的是本轮新建的 pr_review 下的仓库，再删
case "$REPO_DIR" in
  pr_review/*|*/pr_review/*) rm -rf "$REPO_DIR" ;;   # 相对路径与绝对路径都覆盖
  *) echo "跳过删除：$REPO_DIR 不在 pr_review 下" ;;
esac
```

> 不要写 `rm -rf "$(dirname "$REPO_DIR")"`：那会删掉仓库的整个上级目录，用户在情况 A 照抄会误删自己的工程目录。

**情况 A（用户已有仓库）**：
1. 切换回原分支：`git -C "$REPO_DIR" checkout <ORIGINAL_BRANCH>`
2. 恢复 stash（如有）：`git -C "$REPO_DIR" stash pop`
3. 删除一次性审查分支：`git -C "$REPO_DIR" branch -D review-<PR编号>`（可选）
4. 确认恢复成功

---

## 审查报告格式

报告包含以下章节（6、7 为选填）：

1. PR 描述分析 - 验证声称的修改点
2. 修改全面性评估 - 检查遗漏项
3. 变更概述 - 简要描述变更
4. 优点 - 值得肯定的方面
5. 潜在问题 - 必须包含文件路径和行号
6. 改进建议 - 推荐的改进项（选填）
7. 总体评价 - 多维度评分（选填）

**详细格式规范**：[report-template.md](references/report-template.md)

**行级评论格式**：[comment-format.md](references/comment-format.md)

---

## 注意事项

- **必须首先询问本地仓库**，避免重复克隆
- **必须记录 REPO_DIR**：后续命令使用 `git -C "$REPO_DIR"`
- **必须保护工作区**：有未提交修改时自动 stash
- **必须基于完整文件审查**，而非仅看 diff
- **必须执行审查清单**：逐项检查，不得遗漏
- **行级评论只能引用实际代码**：严禁虚构代码片段
- **行号支持范围格式**：`#L10` 或 `#L10-15`（脚本自动取首行号，GitCode 只吃新侧单个行号）
- **同一 PR 复查要强制 refspec**：普通 `fetch ... :review-N` 在分支已存在时会被拒绝
- **token 名可不同**：先试默认三个名字，再列变量名找，用 probe_token.py 确认可用后以 `--token-env` 传名字，绝不打印值
- **Windows 用 `gitcode`**：不要用 `gc`（与 Git 的 git-content 别名冲突）
- **必须验证变更范围**：使用 API 或 merge-base，避免累积差异

---

## 参考文件

| 文件 | 用途 |
|------|------|
| [checklists.md](references/checklists.md) | 完整审查清单 |
| [comment-format.md](references/comment-format.md) | 行级评论格式规范 |
| [report-template.md](references/report-template.md) | 报告格式模板 |
| [examples.md](references/examples.md) | 完整执行示例 |
| `scripts/probe_token.py` | 探测某个环境变量里的令牌是否可用（只收变量名，不打印值） |
| `scripts/test_parse.py` | 离线自测：校验报告 → 评论体的解析契约，不联网、不需要 Token |