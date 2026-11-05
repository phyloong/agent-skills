#!/usr/bin/env python3
"""
GitCode PR 信息获取脚本
获取指定 Pull Request 的详细信息和审查上下文

支持功能：
- 获取 PR 基本信息（标题、描述、状态等）
- 获取 PR 文件变更列表
- 获取 PR commits 信息
- 输出审查上下文（用于代码审查）
"""

import requests
import json
import os
import sys
import argparse
import re
from typing import List, Dict, Optional
from dataclasses import dataclass, field


from gitcode_common import (  # noqa: E402  (与脚本同目录的共享模块)
    BASE_URL,
    TOKEN_ENV_VARS,
    TOKEN_HINT,
    api_request,
    parse_pr_url,
    resolve_token,
)

# 文件过大没有 patch 时的统一提示；人类可读列表和结构化数据共用一份措辞
TOO_LARGE_NOTE = "diff 过大，GitCode 未返回 patch；请直接读本地文件"

# 当前请求用的令牌。None = 匿名：只读接口默认不发令牌，
# 只有被 401/403 拒绝、且环境里确实有令牌时才重试一次。
TOKEN: Optional[str] = None
TOKEN_ENV_NAME: Optional[str] = None


def _get_json(url: str):
    """GET 一个接口并返回 JSON；匿名被拒时按需带令牌重试一次。"""
    global TOKEN

    response = api_request("GET", url, TOKEN)
    if response.status_code in (401, 403) and TOKEN is None:
        fallback = resolve_token(TOKEN_ENV_NAME)
        if fallback:
            TOKEN = fallback
            print(f"提示: 匿名读取被拒（HTTP {response.status_code}），改用环境变量里的令牌重试")
            response = api_request("GET", url, TOKEN)

    if response.status_code >= 400:
        # 不用 raise_for_status：它的消息会带完整 URL，回退请求里含 access_token
        raise requests.exceptions.HTTPError(f"HTTP {response.status_code}", response=response)
    return response.json()




@dataclass
class PRFile:
    """PR 文件变更信息"""
    filename: str
    status: str  # added, modified, removed, renamed
    additions: int
    deletions: int
    changes: int
    patch: Optional[str] = None
    # GitCode 对超大文件不给 patch（patch.too_large=true），此时 diff 为空，
    # 只能靠本地文件内容审查。不显式暴露会让 --show-patch 静默无输出。
    too_large: bool = False


@dataclass
class PRCommit:
    """PR commit 信息"""
    sha: str
    message: str
    author: str
    date: str


@dataclass
class PRInfo:
    """PR 基本信息"""
    number: int
    title: str
    state: str
    body: str
    user: str
    created_at: str
    updated_at: str
    head_branch: str
    head_sha: str
    base_branch: str
    base_sha: str
    merged: bool
    merged_at: Optional[str] = None
    merged_by: Optional[str] = None
    html_url: str = ""
    labels: List[str] = field(default_factory=list)
    assignees: List[str] = field(default_factory=list)


def get_pull_request(owner: str, repo: str, pr_number: int) -> PRInfo:
    """
    获取 GitCode Pull Request 基本信息

    Args:
        owner: 仓库所属空间地址（组织或个人）
        repo: 仓库名称
        pr_number: PR 编号

    Returns:
        PRInfo 对象
    """
    url = f"{BASE_URL}/repos/{owner}/{repo}/pulls/{pr_number}"
    data = _get_json(url)

    return PRInfo(
        number=data.get("number", 0),
        title=data.get("title", ""),
        state=data.get("state", ""),
        body=data.get("body", "") or "",
        user=data.get("user", {}).get("login", "N/A"),
        created_at=data.get("created_at", ""),
        updated_at=data.get("updated_at", ""),
        head_branch=data.get("head", {}).get("ref", ""),
        head_sha=data.get("head", {}).get("sha", ""),
        base_branch=data.get("base", {}).get("ref", ""),
        base_sha=data.get("base", {}).get("sha", ""),
        merged=bool(data.get("merged") or data.get("merged_at")),
        merged_at=data.get("merged_at"),
        merged_by=data.get("merged_by", {}).get("login") if data.get("merged_by") else None,
        html_url=data.get("html_url", ""),
        labels=[label.get("name", "") for label in data.get("labels", [])],
        assignees=[a.get("login", "") for a in data.get("assignees", [])]
    )


def _normalize_file(item: Dict) -> PRFile:
    """把 GitCode /pulls/{n}/files 的原始条目归一成 PRFile。

    真实接口的形态（2026-10 实测）：
      {"sha":..., "filename":..., "additions":..., "deletions":...,
       "patch": {"diff": "...", "old_path": ..., "new_file": false,
                 "renamed_file": false, "deleted_file": false, "too_large": false, ...}}

    注意两点，原实现都踩了：
      1. 没有 status 字段，新增/删除/重命名在 patch.new_file / renamed_file / deleted_file 里；
      2. patch 是 dict 而不是 diff 字符串，直接 .split() 会 AttributeError。
    """
    raw_patch = item.get("patch")
    meta: Dict = raw_patch if isinstance(raw_patch, dict) else {}

    def flag(key: str) -> bool:
        return bool(item.get(key) or meta.get(key))

    if flag("new_file"):
        status = "added"
    elif flag("renamed_file"):
        status = "renamed"
    elif flag("deleted_file"):
        status = "removed"
    else:
        status = item.get("status") or "modified"

    if isinstance(raw_patch, dict):
        diff = raw_patch.get("diff")
    else:
        diff = raw_patch

    return PRFile(
        filename=item.get("filename", ""),
        status=status,
        additions=item.get("additions", 0),
        deletions=item.get("deletions", 0),
        changes=item.get("changes", item.get("additions", 0) + item.get("deletions", 0)),
        patch=diff,
        too_large=bool(item.get("too_large") or meta.get("too_large")),
    )


def get_pr_files(owner: str, repo: str, pr_number: int) -> List[PRFile]:
    """
    获取 PR 文件变更列表

    Args:
        owner: 仓库所属空间地址
        repo: 仓库名称
        pr_number: PR 编号

    Returns:
        PRFile 列表
    """
    url = f"{BASE_URL}/repos/{owner}/{repo}/pulls/{pr_number}/files"
    data = _get_json(url)

    files = [_normalize_file(item) for item in data]

    return files


def get_pr_commits(owner: str, repo: str, pr_number: int) -> List[PRCommit]:
    """
    获取 PR commits 信息

    Args:
        owner: 仓库所属空间地址
        repo: 仓库名称
        pr_number: PR 编号

    Returns:
        PRCommit 列表
    """
    url = f"{BASE_URL}/repos/{owner}/{repo}/pulls/{pr_number}/commits"
    data = _get_json(url)

    commits = []
    for item in data:
        commit_data = item.get("commit", {})
        commits.append(PRCommit(
            sha=item.get("sha", "")[:7],
            message=commit_data.get("message", "").split("\n")[0],  # 只取第一行
            author=commit_data.get("author", {}).get("name", "N/A"),
            date=commit_data.get("author", {}).get("date", "")
        ))

    return commits


CHECKBOX_PREFIX = re.compile(r"^\s*(?:[-*+]\s+)?\[[ xX]\]")
NOISE_MARKERS = ("请勿修改", "请在保存后点击")


def _is_noise(line: str) -> bool:
    """PR 模板里的复选框、表格、引用块、代码围栏、分隔线都不算修改点。"""
    if line.startswith(("#", "|", ">", "<", "```", "~~~", "---", "***")):
        return True
    if CHECKBOX_PREFIX.match(line):
        return True
    return any(marker in line for marker in NOISE_MARKERS)


def extract_modification_points(body: str) -> List[str]:
    """
    从 PR 描述中提取声称的修改点

    原实现用宽松的列表匹配 + DOTALL，在真实 PR 上 8 条里有 7 条是噪声：
      1. `-apc=N` 这类命令行参数被当成列表项（`-` 后不要求空白也能匹配）；
      2. PR 模板的复选框 `[ ] 新增需求` / `[X] 问题修复` 全部被收进来；
      3. 跨行贪婪匹配会把整段正文切碎，产出半句话。
    现改为逐行判定：必须是行首列表项，且显式排除复选框/表格/引用等噪声。

    Args:
        body: PR 描述内容

    Returns:
        修改点列表
    """
    if not body:
        return []

    points = []
    for raw in body.splitlines():
        line = raw.strip()
        if len(line) < 8 or _is_noise(line):
            continue
        match = re.match(r"^[-*+]\s+(.+)$", line) or re.match(r"^\d+[.)]\s+(.+)$", line)
        if not match:
            continue
        point = match.group(1).strip()
        if len(point) >= 8 and point not in points:
            points.append(point)

    if points:
        return points[:10]

    # 没有列表项时退回按行扫描，只保留包含改写动词的自由文本
    keywords = ("修改", "修复", "新增", "删除", "更新", "优化", "重构",
                "fix", "add", "update", "remove", "change")
    for raw in body.splitlines():
        line = raw.strip()
        if len(line) < 12 or _is_noise(line):
            continue
        if any(kw in line for kw in keywords):
            points.append(line)

    return points[:10]


def print_pr_basic_info(pr_info: PRInfo):
    """打印 PR 基本信息"""
    print("=" * 60)
    print(f"PR #{pr_info.number}: {pr_info.title}")
    print("=" * 60)
    print(f"状态: {pr_info.state}")
    print(f"创建者: {pr_info.user}")
    print(f"创建时间: {pr_info.created_at}")
    print(f"更新时间: {pr_info.updated_at}")
    print(f"源分支: {pr_info.head_branch} ({pr_info.head_sha[:7]})")
    print(f"目标分支: {pr_info.base_branch} ({pr_info.base_sha[:7]})")

    if pr_info.merged:
        print(f"已合并: 是")
        if pr_info.merged_at:
            print(f"合并时间: {pr_info.merged_at}")
        if pr_info.merged_by:
            print(f"合并者: {pr_info.merged_by}")
    else:
        print(f"已合并: 否")

    if pr_info.labels:
        print(f"标签: {', '.join(pr_info.labels)}")

    if pr_info.assignees:
        print(f"审查者: {', '.join(pr_info.assignees)}")

    print(f"\n链接: {pr_info.html_url}")

    if pr_info.body:
        print(f"\n描述:\n{pr_info.body}")


def print_pr_files(files: List[PRFile], show_patch: bool = False):
    """打印 PR 文件变更列表"""
    print("\n" + "=" * 60)
    print(f"文件变更 ({len(files)} 个文件)")
    print("=" * 60)

    # 统计
    added = [f for f in files if f.status == "added"]
    modified = [f for f in files if f.status == "modified"]
    removed = [f for f in files if f.status == "removed"]
    renamed = [f for f in files if f.status == "renamed"]

    total_additions = sum(f.additions for f in files)
    total_deletions = sum(f.deletions for f in files)

    print(f"\n统计:")
    print(f"  新增: {len(added)} | 修改: {len(modified)} | 删除: {len(removed)} | 重命名: {len(renamed)}")
    print(f"  +{total_additions} 行, -{total_deletions} 行")

    print(f"\n文件列表:")
    for f in files:
        status_icon = {
            "added": "[+]",
            "modified": "[~]",
            "removed": "[-]",
            "renamed": "[>]"
        }.get(f.status, "[?]")

        print(f"  {status_icon} {f.filename} (+{f.additions}/-{f.deletions})")
        if f.too_large:
            print(f"      ({TOO_LARGE_NOTE})")

        if show_patch and f.patch:
            print(f"    Patch preview:")
            for line in f.patch.split("\n")[:5]:  # 只显示前 5 行
                print(f"      {line}")
            if len(f.patch.split("\n")) > 5:
                print(f"      ...")
        elif show_patch and f.too_large:
            print(f"      Patch preview: (无，{TOO_LARGE_NOTE})")


def print_pr_commits(commits: List[PRCommit]):
    """打印 PR commits 信息"""
    print("\n" + "=" * 60)
    print(f"Commits ({len(commits)} 个)")
    print("=" * 60)

    for c in commits:
        print(f"  [{c.sha}] {c.message}")
        print(f"          by {c.author} at {c.date}")


def print_review_context(pr_info: PRInfo, files: List[PRFile], commits: List[PRCommit]):
    """
    打印审查上下文信息
    用于代码审查时了解 PR 的修改内容和声称的修改点
    """
    print("=" * 60)
    print("[PR 审查上下文]")
    print("=" * 60)

    # PR 基本信息
    print(f"\n【基本信息】")
    print(f"PR #{pr_info.number}: {pr_info.title}")
    print(f"作者: {pr_info.user}")
    print(f"状态: {pr_info.state}")
    print(f"源分支: {pr_info.head_branch} -> 目标分支: {pr_info.base_branch}")

    # 提取并显示声称的修改点
    print(f"\n【声称的修改点】")
    modification_points = extract_modification_points(pr_info.body)

    if modification_points:
        for i, point in enumerate(modification_points, 1):
            print(f"  {i}. {point}")
    else:
        print("  (无法从描述中提取明确的修改点，请手动分析)")

    # 文件变更统计
    print(f"\n【文件变更统计】")
    added = [f for f in files if f.status == "added"]
    modified = [f for f in files if f.status == "modified"]
    removed = [f for f in files if f.status == "removed"]

    total_additions = sum(f.additions for f in files)
    total_deletions = sum(f.deletions for f in files)

    print(f"  新增: {len(added)} | 修改: {len(modified)} | 删除: {len(removed)}")
    print(f"  +{total_additions} 行, -{total_deletions} 行")

    # 按文件类型分组
    print(f"\n【变更文件列表】")
    by_ext = {}
    for f in files:
        ext = f.filename.rsplit(".", 1)[-1] if "." in f.filename else "other"
        if ext not in by_ext:
            by_ext[ext] = []
        by_ext[ext].append(f)

    for ext, file_list in sorted(by_ext.items()):
        print(f"\n  .{ext} 文件 ({len(file_list)} 个):")
        for f in file_list:
            status_icon = {
                "added": "🟢",
                "modified": "🟡",
                "removed": "🔴",
                "renamed": "🔵"
            }.get(f.status, "[?]")
            note = f"  ({TOO_LARGE_NOTE})" if f.too_large else ""
            print(f"    {status_icon} {f.filename}{note}")

    # Commits 信息
    print(f"\n【Commits ({len(commits)} 个)】")
    for c in commits[:5]:  # 最多显示 5 个
        print(f"  [{c.sha}] {c.message}")
    if len(commits) > 5:
        print(f"  ... 还有 {len(commits) - 5} 个 commits")

    # 审查提示
    print(f"\n【审查提示】")
    print(f"  1. 请对照声称的修改点，检查是否都已实现")
    print(f"  2. 检查是否有遗漏的文件或代码路径")
    print(f"  3. 验证修改的逻辑正确性")
    print(f"  4. 检查是否需要添加测试用例")

    # 输出用于 AI 审查的结构化数据
    print("\n" + "=" * 60)
    print("[结构化数据] (供 AI 审查使用)")
    print("=" * 60)

    context_data = {
        "pr_number": pr_info.number,
        "title": pr_info.title,
        "author": pr_info.user,
        "state": pr_info.state,
        "description": pr_info.body,
        "modification_points": modification_points,
        "files": [
            {
                "filename": f.filename,
                "status": f.status,
                "additions": f.additions,
                "deletions": f.deletions,
                "too_large": f.too_large
            }
            for f in files
        ],
        "commits": [
            {
                "sha": c.sha,
                "message": c.message,
                "author": c.author
            }
            for c in commits
        ]
    }

    print(json.dumps(context_data, indent=2, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(
        description="GitCode PR 信息获取工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  # 公开仓库：匿名即可，不需要令牌
  python get_pr_info.py --url https://gitcode.com/<owner>/<repo>/merge_requests/<n>

  # 私有仓库：把已探测可用的变量名交给脚本（探测步骤见 SKILL.md §Token）
  python get_pr_info.py <owner> <repo> <pr_number> --files --token-env GITCODE_TOKEN
"""
    )

    parser.add_argument("owner", nargs="?", help="仓库所有者")
    parser.add_argument("repo", nargs="?", help="仓库名称")
    parser.add_argument("pr_number", nargs="?", type=int, help="PR 编号")

    parser.add_argument("--url", help="直接给 PR 链接，自动拆出 owner/repo/编号"
                                     "（https://gitcode.com/<owner>/<repo>/merge_requests/<n>）")
    parser.add_argument("--token-env", metavar="NAME",
                        help="从哪个环境变量读令牌（只收变量名，不收令牌值）；默认匿名，"
                             "仅当读取被 401/403 拒绝时才回退到 "
                             + " / ".join(TOKEN_ENV_VARS))

    parser.add_argument("--review-context", action="store_true",
                        help="输出完整审查上下文（默认）")
    parser.add_argument("--files", action="store_true",
                        help="输出文件变更列表")
    parser.add_argument("--commits", action="store_true",
                        help="输出 commits 信息")
    parser.add_argument("--show-patch", action="store_true",
                        help="显示文件 patch 预览")
    parser.add_argument("--json", action="store_true",
                        help="输出 JSON 格式")

    args = parser.parse_args()

    global TOKEN, TOKEN_ENV_NAME

    owner, repo, pr_number = args.owner, args.repo, args.pr_number

    if args.url:
        try:
            owner, repo, pr_number = parse_pr_url(args.url)
        except ValueError as e:
            print(f"错误: {e}")
            sys.exit(1)

    owner = owner or os.environ.get("REPO_OWNER")
    repo = repo or os.environ.get("REPO_NAME")
    pr_number = pr_number or os.environ.get("PR_NUMBER")

    if not all([owner, repo, pr_number]):
        print("错误: 需要提供 owner, repo 和 pr_number，或用 --url 给整条 PR 链接")
        print("用法: python get_pr_info.py <owner> <repo> <pr_number>")
        print("      python get_pr_info.py --url https://gitcode.com/<owner>/<repo>/merge_requests/<n>")
        sys.exit(1)

    # 只读默认匿名。显式给了变量名才从一开始就带令牌；否则等 401/403 再回退，
    # 避免把凭据发给不需要它的公开接口。
    TOKEN_ENV_NAME = args.token_env
    if TOKEN_ENV_NAME:
        TOKEN = resolve_token(TOKEN_ENV_NAME)
        if not TOKEN:
            print(f"错误: 环境变量 {TOKEN_ENV_NAME} 未设置或为空；先用 probe_token.py 确认它可用")
            sys.exit(1)

    pr_number = int(pr_number)

    try:
        print(f"正在获取 PR 信息: {owner}/{repo}#{pr_number}...")

        # 获取 PR 基本信息
        pr_info = get_pull_request(owner, repo, pr_number)

        # 根据参数决定输出内容
        if args.files:
            files = get_pr_files(owner, repo, pr_number)
            print_pr_files(files, show_patch=args.show_patch)
        elif args.commits:
            commits = get_pr_commits(owner, repo, pr_number)
            print_pr_commits(commits)
        elif args.json:
            files = get_pr_files(owner, repo, pr_number)
            commits = get_pr_commits(owner, repo, pr_number)
            context_data = {
                "pr_number": pr_info.number,
                "title": pr_info.title,
                "author": pr_info.user,
                "state": pr_info.state,
                "description": pr_info.body,
                "modification_points": extract_modification_points(pr_info.body),
                "files": [{"filename": f.filename, "status": f.status, "additions": f.additions,
                           "deletions": f.deletions, "too_large": f.too_large} for f in files],
                "commits": [{"sha": c.sha, "message": c.message, "author": c.author} for c in commits]
            }
            print(json.dumps(context_data, indent=2, ensure_ascii=False))
        else:
            # 默认输出审查上下文
            files = get_pr_files(owner, repo, pr_number)
            commits = get_pr_commits(owner, repo, pr_number)
            print_review_context(pr_info, files, commits)

    except requests.exceptions.HTTPError as e:
        print(f"HTTP 错误: {e}")
        if hasattr(e, 'response') and e.response is not None:
            if e.response.status_code == 401:
                print("认证失败：" + TOKEN_HINT)
            elif e.response.status_code == 404:
                print("PR 不存在或无权访问；私有仓库请用 --token-env <变量名>（" + TOKEN_HINT + "）")
        sys.exit(1)
    except requests.exceptions.RequestException as e:
        print(f"请求错误: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"错误: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()