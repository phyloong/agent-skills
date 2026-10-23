#!/usr/bin/env python3
"""
GitCode PR 评论发布工具

支持两种评论模式：
1. 整体评论：普通 PR 评论
2. 行级评论：针对特定文件和代码行的评论

可以解析代码审查报告，自动将潜在问题发布为行级评论，将改进建议发布为整体评论。
"""

import os
import re
# requests 延迟导入：--dry-run 与报告解析不需要 HTTP 库（见 post_comment_to_gitcode）
import sys
import argparse
from typing import List, Dict, Optional, Tuple

# GitCode API 基础 URL
BASE_URL = "https://api.gitcode.com/api/v5"

# 报告章节标题允许的前缀标记：[-] [*] [!] [✓] 或单个 emoji（⚠️ ✅ 💡 📊 …）。
# 不逐个枚举具体标记，避免换一种写法就解析不到。
# 历史 bug：这里原本硬编码 (?:\[✓\]|✅)?，导致模板里用的 [!] 不被识别，
# 整个「总体评价」章节被并入「改进建议」。
HEADING_TAG = r"(?:\[[^\]\n]{1,4}\]|[\U0001F300-\U0001FAFF\u2600-\u27BF][\ufe0f\u200d]?)?"

# --dry-run：只打印将要发布的评论体，不调用 API。方便发布前先核对格式。
DRY_RUN = False

# 问题块编号：`#### 1. 标题`。中文输入法容易打出 ．／、／。 作序号分隔符，
# 只认半角点会导致整块切不出来、问题被静默丢弃。
ISSUE_NO_PATTERN = r"####\s*\d+\s*[.．、。]"

# 评论尾部标识：默认不加。多数仓库不需要"AI 生成"之类的说明，加了反而淹没结论。
# 需要时用 --sign 打开，或把 SIGN_COMMENT 改成 True。
SIGN_COMMENT = False
SIGNATURE = "*此评论由自动化代码审查工具生成*"

# 章节内容等于这些占位值时视为"没有新增内容"，不单独发整体评论
PLACEHOLDER_VALUES = {"", "无", "无。", "暂无", "略", "N/A", "n/a", "-", "--"}


def post_comment_to_gitcode(repo_owner: str, repo_name: str, pr_number: str, 
                            comment_body: str, token: str,
                            path: Optional[str] = None, 
                            position: Optional[int] = None) -> bool:
    """
    发布评论到 GitCode PR
    
    Args:
        repo_owner: 仓库所有者
        repo_name: 仓库名称
        pr_number: PR 编号
        comment_body: 评论内容
        token: GitCode Token
        path: 文件路径（行级评论时需要）
        position: 代码行号（行级评论时需要）
    
    Returns:
        是否发布成功
    """
    if DRY_RUN:
        target = f"行级评论 {path}#L{position}" if (path and position) else "整体评论"
        print(f"\n[dry-run] 将发布{target}，内容如下（未调用 API）：")
        print("-" * 60)
        print(comment_body)
        print("-" * 60)
        return True

    url = f"{BASE_URL}/repos/{repo_owner}/{repo_name}/pulls/{pr_number}/comments"
    try:
        import requests
    except ImportError:
        print("缺少 requests 库：pip install requests（--dry-run 模式不需要它）")
        return False

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"
    }
    data = {
        "body": comment_body
    }
    
    # 如果提供了 path 和 position，添加到请求数据中（行级评论）
    if path and position:
        data["path"] = path
        data["position"] = position
    
    response = requests.post(url, headers=headers, json=data)
    if response.status_code in [200, 201]:
        if path and position:
            print(f"行级评论发布成功！文件: {path}, 行号: {position}")
        else:
            print("整体评论发布成功！")
        return True
    else:
        print(f"发布失败: {response.status_code}")
        print(response.text)
        return False


def parse_code_block(code_block: str) -> Tuple[Optional[str], Optional[int], Optional[int], str]:
    """
    解析代码块，提取文件路径、行号和代码内容

    代码块格式示例：
    ```cj:src/main.cj#L20-L25
    代码内容
    ```

    或简单格式：
    ```cj:src/main.cj#L20
    代码内容
    ```

    支持行号范围格式（#L34-35 或 #L34-L35），返回起始行号和结束行号。
    发布行级评论时使用起始行号。

    Args:
        code_block: 代码块字符串

    Returns:
        (文件路径, 起始行号, 结束行号, 代码内容)
    """
    # 匹配代码块开头：```语言:文件路径#L行号
    # 支持格式：#L34、#L34-L35、#L34-35
    pattern = r"```(\w+)?(?::([^#\n]+))?(?:#L(\d+)(?:-(?:L)?(\d+))?)?\n([\s\S]*?)```"
    # 首行里的全角冒号统一成半角：中文输入法极易打出 "```cpp：src/a.cpp#L50"，
    # 原正则只认半角，遇到全角会静默解析不到路径、降级成整体评论。
    head, sep, rest = code_block.partition(chr(10))
    code_block = head.replace("：", ":") + sep + rest

    match = re.search(pattern, code_block)

    if match:
        language = match.group(1)
        file_path = match.group(2)
        start_line = int(match.group(3)) if match.group(3) else None
        end_line = int(match.group(4)) if match.group(4) else None
        code_content = match.group(5).strip()

        # 如果有范围但未显式指定结束行，结束行等于起始行
        if start_line and not end_line:
            end_line = start_line

        # 冒号后带空格（如 ```c: src/a.c#L5）会产出 " src/a.c"，
        # 直接拿去调 API 会 404，这里统一 strip。
        if file_path:
            file_path = file_path.strip()

        return file_path or None, start_line, end_line, code_content

    return None, None, None, code_block


def _sign_enabled(sign: Optional[bool]) -> bool:
    """尾部标识是否追加。sign=None 时取全局默认（SIGN_COMMENT）。"""
    return SIGN_COMMENT if sign is None else sign


def _strip_trailing_rule(text: str) -> str:
    """去掉末尾的 --- 分隔线。

    问题块按 `#### N.` 切分后，下一个章节的 `---` 会被并进上一个块，
    直接输出会出现两条连续分隔线（正文一条 + format_issue_comment 自己补的一条）。
    """
    lines = text.rstrip().splitlines()
    while lines and lines[-1].strip() in {"---", "***", "___"}:
        lines.pop()
    return chr(10).join(lines).strip()


def parse_issue_block(issue_text: str) -> Dict:
    """
    解析单个问题块
    
    Args:
        issue_text: 问题块文本
    
    Returns:
        包含问题信息的字典
    """
    issue = {
        "title": "",
        "code_block": "",
        "file_path": None,
        "line_number": None,
        "risk_level": "",
        "description": "",
        "suggestion": "",
        "raw_text": issue_text
    }
    
    # 提取标题（#### 数字. 标题）
    title_match = re.search(rf"{ISSUE_NO_PATTERN}\s*(.+)", issue_text)
    if title_match:
        issue["title"] = title_match.group(1).strip()
    
    # 提取代码块
    code_match = re.search(r"(```[\s\S]*?```)", issue_text)
    if code_match:
        issue["code_block"] = code_match.group(1)
        file_path, start_line, end_line, _ = parse_code_block(issue["code_block"])
        issue["file_path"] = file_path
        issue["line_number"] = start_line  # 使用起始行号发布评论
        issue["line_range_end"] = end_line  # 记录范围结束行（用于日志）
    
    # 提取风险等级
    risk_match = re.search(r"\*\*风险等级\*\*[：:](\s*)(高|中|低)", issue_text)
    if risk_match:
        issue["risk_level"] = risk_match.group(2)
    
    # 提取问题描述
    desc_match = re.search(r"\*\*问题描述\*\*[：:](.+?)(?=\*\*建议\*\*|$)", issue_text, re.DOTALL)
    if desc_match:
        issue["description"] = _strip_trailing_rule(desc_match.group(1))
    
    # 提取建议
    suggest_match = re.search(r"\*\*建议\*\*[：:](.+?)(?=####|$)", issue_text, re.DOTALL)
    if suggest_match:
        issue["suggestion"] = _strip_trailing_rule(suggest_match.group(1))
    
    return issue


def parse_review_report(report_content: str) -> Tuple[List[Dict], str]:
    """
    解析代码审查报告，提取潜在问题和改进建议（含总体评价）

    Args:
        report_content: 审查报告内容

    Returns:
        (潜在问题列表, 整体评论文本)
    """
    issues = []
    overall_comment = ""

    # 提取潜在问题部分
    # 前缀标记由 HEADING_TAG 统一容忍："### [-] 潜在问题" / "### ⚠️ 潜在问题" / "### 潜在问题" 均可
    issues_section_match = re.search(
        rf"###\s*{HEADING_TAG}\s*潜在问题([\s\S]*?)"
        rf"(?=###\s*{HEADING_TAG}\s*改进建议|###\s*{HEADING_TAG}\s*总体评价|---\s*$|$)",
        report_content
    )

    if issues_section_match:
        issues_section = issues_section_match.group(1)
        # 分割各个问题块（以 #### 数字. 开头）
        issue_blocks = re.split(rf"(?={ISSUE_NO_PATTERN})", issues_section)
        for block in issue_blocks:
            block = block.strip()
            if block and re.match(ISSUE_NO_PATTERN, block):
                issue = parse_issue_block(block)
                issues.append(issue)

    # 提取改进建议部分
    # "### [*] 改进建议" / "### 💡 改进建议" / "### 改进建议" 均可
    suggestions_match = re.search(
        rf"###\s*{HEADING_TAG}\s*改进建议([\s\S]*?)"
        rf"(?=###\s*{HEADING_TAG}\s*总体评价|---\s*$|$)",
        report_content
    )

    # 提取总体评价部分
    # "### [!] 总体评价" / "### [✓] 总体评价" / "### ✅ 总体评价" / "### 总体评价" 均可
    # （report-template.md 用的正是 [!]，此前不被识别，是本文件最严重的问题）
    evaluation_match = re.search(
        rf"###\s*{HEADING_TAG}\s*总体评价([\s\S]*?)(?=###\s*📊|---\s*$|$)",
        report_content
    )

    # 合并改进建议和总体评价为整体评论
    comment_parts = []

    if suggestions_match:
        suggestions = _strip_trailing_rule(suggestions_match.group(1))
        if suggestions in PLACEHOLDER_VALUES:
            print("  -> 改进建议为空/占位，跳过")
        else:
            comment_parts.append(f"### 💡 改进建议\n\n{suggestions}")

    if evaluation_match:
        evaluation = _strip_trailing_rule(evaluation_match.group(1))
        if evaluation in PLACEHOLDER_VALUES:
            print("  -> 总体评价为空/占位，跳过")
        else:
            comment_parts.append(f"### 📊 总体评价\n\n{evaluation}")

    if comment_parts:
        overall_comment = "\n\n".join(comment_parts)

    return issues, overall_comment


def format_issue_comment(issue: Dict, sign: Optional[bool] = None) -> str:
    """
    格式化问题为评论内容
    
    Args:
        issue: 问题字典
        sign: 是否追加尾部标识；None 时跟随全局 SIGN_COMMENT
    
    Returns:
        格式化后的评论内容
    """
    comment_parts = []
    
    # 标题
    if issue["title"]:
        comment_parts.append(f"## ⚠️ {issue['title']}")
    
    # 代码块
    if issue["code_block"]:
        comment_parts.append(f"\n{issue['code_block']}\n")
    
    # 风险等级
    if issue["risk_level"]:
        risk_emoji = {"高": "🔴", "中": "🟡", "低": "🟢"}.get(issue["risk_level"], "⚪")
        comment_parts.append(f"**风险等级**：{risk_emoji} {issue['risk_level']}")
    
    # 问题描述
    if issue["description"]:
        comment_parts.append(f"\n**问题描述**：{issue['description']}")
    
    # 建议
    if issue["suggestion"]:
        comment_parts.append(f"\n**建议**：\n{issue['suggestion']}")
    
    # 尾部标识默认不加
    if _sign_enabled(sign):
        comment_parts.append("\n---\n" + SIGNATURE)

    return "\n".join(comment_parts)


def format_overall_comment(overall_comment: str, sign: Optional[bool] = None) -> str:
    """
    格式化整体评论内容（改进建议 + 总体评价）

    Args:
        overall_comment: 整体评论文本
        sign: 是否追加尾部标识；None 时跟随全局 SIGN_COMMENT

    Returns:
        格式化后的评论内容
    """
    if not _sign_enabled(sign):
        return overall_comment
    return f"{overall_comment}\n\n---\n{SIGNATURE}"


def publish_review_comments(repo_owner: str, repo_name: str, pr_number: str, 
                           token: str, report_content: str) -> Tuple[int, int]:
    """
    发布代码审查评论
    
    Args:
        repo_owner: 仓库所有者
        repo_name: 仓库名称
        pr_number: PR 编号
        token: GitCode Token
        report_content: 审查报告内容
    
    Returns:
        (成功数, 失败数)
    """
    success_count = 0
    fail_count = 0
    
    # 解析审查报告
    issues, overall_comment = parse_review_report(report_content)

    # 一个章节都没解析到 = 标题写法不对，此时静默返回"成功 0 失败 0"会误导用户
    if not issues and not overall_comment:
        print("\n未从报告中解析到任何可发布章节，未发布任何评论。")
        print("请检查标题是否为：### 潜在问题 / ### 改进建议 / ### 总体评价")
        print("（前缀标记 [-] [*] [!] [✓] 或 emoji 均可；格式见 references/comment-format.md）")
        return 0, 1
    
    print(f"\n解析到 {len(issues)} 个潜在问题")
    
    # 发布每个问题的评论
    for i, issue in enumerate(issues, 1):
        print(f"\n处理问题 {i}/{len(issues)}: {issue['title']}")
        
        comment_body = format_issue_comment(issue)
        
        # 如果有文件路径和行号，发布行级评论
        if issue["file_path"] and issue["line_number"]:
            # 构建日志信息
            line_info = f"{issue['file_path']}#L{issue['line_number']}"
            range_end = issue.get("line_range_end")
            if range_end and range_end != issue["line_number"]:
                line_info += f" (范围: L{issue['line_number']}-L{range_end}，自动取首行)"
            print(f"  -> 发布行级评论: {line_info}")
            success = post_comment_to_gitcode(
                repo_owner, repo_name, pr_number, comment_body, token,
                path=issue["file_path"],
                position=issue["line_number"]
            )
        else:
            # 否则发布为整体评论
            print(f"  -> 发布整体评论（未找到文件路径或行号）")
            success = post_comment_to_gitcode(
                repo_owner, repo_name, pr_number, comment_body, token
            )
        
        if success:
            success_count += 1
        else:
            fail_count += 1
    
    # 发布整体评论（改进建议 + 总体评价）—— 两者都没有新增内容时就不发
    if overall_comment:
        print(f"\n发布整体评论...")
        comment_body = format_overall_comment(overall_comment)
        success = post_comment_to_gitcode(
            repo_owner, repo_name, pr_number, comment_body, token
        )
        if success:
            success_count += 1
        else:
            fail_count += 1
    
    return success_count, fail_count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="发布评论到 GitCode PR",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例：
  # 发布简单评论
  python3 pr-comment.py -c "这是一条评论"
  
  # 从文件读取评论
  python3 pr-comment.py -f comment.md
  
  # 解析审查报告并发布（潜在问题逐条发为行级评论；改进建议/总体评价合并为一条，可选）
  python3 pr-comment.py -f review_report.md --parse-report

  # 只预览将发布的评论体，不调用 API（发布前核对格式）
  python3 pr-comment.py -f review_report.md --parse-report --dry-run

  # 需要在评论尾部标注"由自动化工具生成"时
  python3 pr-comment.py -f review_report.md --parse-report --sign
  
  # 发布行级评论
  python3 pr-comment.py -c "问题描述" --path src/main.cj --position 20
"""
    )
    parser.add_argument("-c", "--comment", help="评论内容")
    parser.add_argument("-f", "--file", help="从文件读取评论内容")
    parser.add_argument("--parse-report", action="store_true", 
                        help="解析审查报告格式，自动拆分问题和建议发布")
    parser.add_argument("--path", help="文件路径（用于行级评论）")
    parser.add_argument("--position", type=int, help="代码行号（用于行级评论）")
    parser.add_argument("--sign", action="store_true",
                        help="在评论尾部追加\"此评论由自动化代码审查工具生成\"（默认不加）")
    parser.add_argument("--dry-run", action="store_true",
                        help="只打印将要发布的评论体，不调用 API")
    args = parser.parse_args()
    
    # 从环境变量获取 PR 信息
    owner = os.environ.get("REPO_OWNER")
    repo = os.environ.get("REPO_NAME")
    pr_num = os.environ.get("PR_NUMBER")
    token = os.environ.get("GITCODE_TOKEN")
    
    if not all([owner, repo, pr_num]):
        print("请设置 REPO_OWNER, REPO_NAME, PR_NUMBER 环境变量")
        sys.exit(1)

    if not token and not args.dry_run:
        print("需要 GITCODE_TOKEN 才能发布评论；只想预览请加 --dry-run")
        sys.exit(1)
    
    # 获取评论内容
    content = None
    if args.file:
        try:
            with open(args.file, "r", encoding="utf-8") as f:
                content = f.read()
        except Exception as e:
            print(f"读取文件失败: {e}")
            sys.exit(1)
    elif args.comment:
        content = args.comment
    elif not sys.stdin.isatty():
        content = sys.stdin.read()
    else:
        print("请通过 -c/--comment 或 -f/--file 或管道提供评论内容")
        sys.exit(1)
    
    if not content or not content.strip():
        print("评论内容不能为空")
        sys.exit(1)
    
    content = content.strip()

    DRY_RUN = args.dry_run
    SIGN_COMMENT = args.sign
    
    # 根据模式发布评论
    if args.parse_report:
        # 解析审查报告模式
        print("正在解析审查报告并发布评论...")
        success_count, fail_count = publish_review_comments(
            owner, repo, pr_num, token, content
        )
        print(f"\n发布完成：成功 {success_count} 条，失败 {fail_count} 条")
        sys.exit(0 if fail_count == 0 else 1)
    else:
        # 普通评论模式
        success = post_comment_to_gitcode(
            owner, repo, pr_num, content, token,
            path=args.path,
            position=args.position
        )
        sys.exit(0 if success else 1)