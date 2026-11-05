# 完整示例

> **跨平台提示**：
> - Windows 用户将 `python3` 替换为 `python`
> - Windows 用户需要使用 Git Bash 或 WSL 执行 bash 命令

> **重要**：由于 Bash 会话隔离，每个 Bash 命令都是独立的 shell，`cd` 不会持久化。因此：
> - 所有 git 命令必须使用 `git -C "$REPO_DIR"` 语法
> - 克隆后必须立即使用 `pwd` 记录 `REPO_DIR` 绝对路径

## 示例 A：用户已有仓库目录

假设用户提供：
- 本地仓库路径: `/home/user/cangjie_runtime`
- PR 编号: `1028`

执行命令序列：

```bash
# 步骤 0: 确认工作环境（情况 A：用户已有仓库）
# 记录仓库绝对路径（关键！）
REPO_DIR="/home/user/cangjie_runtime"

# 记录原始状态
ORIGINAL_BRANCH=$(git -C "$REPO_DIR" branch --show-current)  # 例如: main
ORIGINAL_DIR="$REPO_DIR"

# 检查工作区状态
git -C "$REPO_DIR" status
# 如果有未提交的修改，执行 stash
git -C "$REPO_DIR" stash push -m "auto-stash-before-pr-review-$(date +%Y%m%d%H%M%S)"

# 步骤 2: 获取 PR 分支（跳过步骤 1，因为已有仓库）
git -C "$REPO_DIR" fetch https://gitcode.com/Cangjie/cangjie_runtime.git \
  +merge-requests/1028/head:refs/remotes/pr-review/1028
git -C "$REPO_DIR" checkout -B review-1028 refs/remotes/pr-review/1028

# 步骤 3: 验证变更范围（关键！）
python3 <技能目录>/scripts/get_pr_info.py --url https://gitcode.com/Cangjie/cangjie_runtime/merge_requests/1028 --files

# 步骤 4: 获取 PR 审查上下文（通过 API）
python3 <技能目录>/scripts/get_pr_info.py --url https://gitcode.com/Cangjie/cangjie_runtime/merge_requests/1028

# 步骤 5: 执行代码审查
# ...（参照 checklists.md 执行审查清单）

# 步骤 6: 展示审查报告并确认发布
# 展示完整报告给用户，询问是否发布到 PR

# 步骤 7: 清理和恢复（情况 A）
# 7.1 不需要清理（使用的是用户已有仓库）

# 7.2 恢复用户工作状态
git -C "$REPO_DIR" checkout main  # 切换回原分支
git -C "$REPO_DIR" stash pop      # 恢复未提交的修改

# 确认恢复
git -C "$REPO_DIR" status
git -C "$REPO_DIR" branch --show-current
```

---

## 示例 B：用户没有仓库目录

假设用户提供：
- 仓库地址: `https://gitcode.com/Cangjie/cangjie_runtime.git`
- PR 编号: `1028`

执行命令序列：

```bash
# 步骤 0: 确认工作环境（情况 B：用户没有仓库）
# → 执行步骤 1 克隆仓库

# 步骤 1: 克隆仓库（链式命令确保在同一 shell 执行）
mkdir -p pr_review && cd pr_review && git clone https://gitcode.com/Cangjie/cangjie_runtime.git

# 记录仓库绝对路径（关键！）
# 假设当前工作目录是 /home/user，克隆后仓库路径为：
REPO_DIR="/home/user/pr_review/cangjie_runtime"
# 或使用 pwd 获取：
# REPO_DIR="$(pwd)/cangjie_runtime"

# 验证克隆成功
git -C "$REPO_DIR" status

# 步骤 2: 获取 PR 分支
git -C "$REPO_DIR" fetch https://gitcode.com/Cangjie/cangjie_runtime.git \
  +merge-requests/1028/head:refs/remotes/pr-review/1028
git -C "$REPO_DIR" checkout -B review-1028 refs/remotes/pr-review/1028

# 步骤 3: 验证变更范围（关键！）
python3 <技能目录>/scripts/get_pr_info.py --url https://gitcode.com/Cangjie/cangjie_runtime/merge_requests/1028 --files

# 步骤 4: 获取 PR 审查上下文（通过 API）
python3 <技能目录>/scripts/get_pr_info.py --url https://gitcode.com/Cangjie/cangjie_runtime/merge_requests/1028
# 输出会显示 PR 的声称修改点、文件变更等信息

# 步骤 5: 执行代码审查
# 5.1 获取变更文件列表（公开仓库匿名即可读；私有仓库加 --token-env <已探测可用的变量名>）
python3 <技能目录>/scripts/get_pr_info.py --url https://gitcode.com/Cangjie/cangjie_runtime/merge_requests/1028 --files

# 5.2 读取变更文件的完整内容（使用 Read 工具）
# 例如：Read 文件路径 $REPO_DIR/stdlib/libs/std/net/native/socket_buffer.c

# 5.3 查看 diff 了解具体修改
git -C "$REPO_DIR" diff main...review-1028 --stat
git -C "$REPO_DIR" diff main...review-1028

# 5.4 执行审查清单检查（参照 checklists.md）
# 使用 Read 工具读取变更文件的完整内容，使用 Grep 工具搜索敏感关键词
# Grep 模式示例：(key|secret|password|token|iv)\s*=\s*["'] 或 (encrypt|decrypt|hash|crypto|auth)

# 5.5 输出审查报告（参照 report-template.md 格式）

# 步骤 6: 展示审查报告并确认发布
# 展示完整报告给用户，询问是否发布到 PR
# 如果用户确认发布：
# 先确认某个变量里的令牌可用（值不打印），再传变量名
python3 <技能目录>/scripts/probe_token.py GITCODE_TOKEN
python3 <技能目录>/scripts/pr-comment.py -f <技能目录>/pr_review_report.md --parse-report \
  --url https://gitcode.com/Cangjie/cangjie_runtime/merge_requests/1028 --token-env GITCODE_TOKEN
# 路径 B（已安装 gitcode CLI）不需要 Token：
# python3 <技能目录>/scripts/pr-comment.py -f <技能目录>/pr_review_report.md --parse-report \
#   --transport cli --url https://gitcode.com/Cangjie/cangjie_runtime/merge_requests/1028
# 发布成功后删除临时文件
rm -f <技能目录>/pr_review_report.md

# 步骤 7: 清理和恢复（情况 B）
# 询问用户是否删除临时目录；只删本轮克隆的仓库目录，不删它的上级
# 如果用户同意（路径必须确实在 pr_review 下）：
case "$REPO_DIR" in
  pr_review/*|*/pr_review/*) rm -rf "$REPO_DIR" ;;   # 相对路径与绝对路径都覆盖
  *) echo "跳过删除：$REPO_DIR 不在 pr_review 下" ;;
esac
# 如果用户拒绝，则保留目录
```

---

## 示例 C：用 gitcode CLI（路径 B）

一次性安装（bun 全局）：

```bash
bun add -g --trust atomgit-cli@latest
gitcode auth status        # 未登录则 gitcode auth login，或 export GC_TOKEN=...
```

> Windows 上写 `gitcode`，不要写 `gc`——`gc` 与 Git 的 git-content 别名冲突。

执行序列：

```bash
# 步骤 2: 检出 PR（fork、重复检出都由 CLI 处理）
gitcode pr checkout 1028 -R Cangjie/cangjie_runtime --branch review-1028

# 步骤 3: 变更范围（新侧行号直接出现在 diff 里）
gitcode pr diff 1028 -R Cangjie/cangjie_runtime
gitcode pr diff 1028 -R Cangjie/cangjie_runtime --json     # 需要结构化数据时

# 步骤 4: 审查上下文（含已有评论，避免重复发）
gitcode pr view 1028 -R Cangjie/cangjie_runtime --json
gitcode pr view 1028 -R Cangjie/cangjie_runtime --comments

# 步骤 6: 发布（解析仍走脚本，只把传输换成 CLI）
python3 <技能目录>/scripts/pr-comment.py -f <技能目录>/pr_review_report.md \
  --parse-report --transport cli \
  --url https://gitcode.com/Cangjie/cangjie_runtime/merge_requests/1028

# 也可以单条手发：
gitcode pr comment 1028 -R Cangjie/cangjie_runtime --body-file comment.md   # 或 --body "整体结论"，二选一
gitcode pr comment 1028 -R Cangjie/cangjie_runtime \
  --body "这一行有问题" --path stdlib/libs/std/net/native/socket_buffer.c --position 42
```

`--position` 是**新侧文件行号**（不是 diff hunk 内的偏移），与路径 A 从代码块头 `#L42` 解析出的行号含义相同；行号以 `gitcode pr diff` 显示的右栏为准。

---

## 示例 D：令牌不可见时的探测顺序

只读公开仓库跳过本节。规则与退出码见 SKILL.md §Token；这里只列可直接跑的命令（全程只传变量名）：

```bash
# 1. 默认名字是否存在（只判断空/非空，不打印值）
for n in GITCODE_TOKEN GC_TOKEN GITCODE_ACCESS_TOKEN; do
  [ -n "${!n}" ] && echo "存在: $n"
done

# 2. 都不存在，列出可能相关的变量名（只看名字）
env | cut -d= -f1 | grep -iE 'token|gitcode|atomgit'

# 3. 逐个探测；只要 exit 0 的
python3 <技能目录>/scripts/probe_token.py MY_GITCODE_TOKEN
#   0 可用 / 1 不可用 / 2 未设置 / 3 网络或非鉴权错误（不代表令牌无效）

# 4. 把变量名交给脚本，脚本内部读值
python3 <技能目录>/scripts/get_pr_info.py owner repo 123 --token-env MY_GITCODE_TOKEN
python3 <技能目录>/scripts/pr-comment.py -f report.md --parse-report \
  --url https://gitcode.com/owner/repo/merge_requests/123 --token-env MY_GITCODE_TOKEN
```

```bash
# 5. 一个可用的都没有，这时才向用户要；拿到后先 export，再探测，再传名字
```

---

## Claude Code 执行示例

在实际 Claude Code 会话中，执行流程如下：

### 用户没有仓库目录的情况

```
Claude: 我来审查这个 PR。首先克隆仓库并记录绝对路径。

Bash: mkdir -p pr_review && cd pr_review && git clone https://gitcode.com/xieyutian/xyt_commander.git && pwd
输出: Cloning into 'xyt_commander'...
      /c/code/xyt_skill/pr_review

Claude: 克隆完成。记录 REPO_DIR = /c/code/xyt_skill/pr_review/xyt_commander

Bash: git -C "/c/code/xyt_skill/pr_review/xyt_commander" fetch https://gitcode.com/xieyutian/xyt_commander.git "+merge-requests/3/head:refs/remotes/pr-review/3"
输出: From https://gitcode.com/xieyutian/xyt_commander
      * [new ref]         refs/merge-requests/3/head -> refs/remotes/pr-review/3

Bash: git -C "/c/code/xyt_skill/pr_review/xyt_commander" checkout -B review-3 refs/remotes/pr-review/3
输出: Switched to and reset branch 'review-3'

Claude: 已切换到审查分支，继续获取 PR 信息...
```

### 关键点

1. **链式命令**：`mkdir && cd && git clone && pwd` 确保在同一 shell 执行
2. **记录路径**：克隆后立即使用 `pwd` 获取绝对路径
3. **使用绝对路径**：后续所有 git 命令使用 `git -C "$REPO_DIR"` 语法