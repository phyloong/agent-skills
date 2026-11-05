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
from typing import List, Dict, Optional, Tuple, NamedTuple

from gitcode_common import (  # noqa: E402  (与脚本同目录的共享模块)
    BASE_URL,
    TOKEN_HINT,
    api_request,
    parse_pr_url,
    resolve_token,
)

# 单条 gitcode 命令的超时（秒）
CLI_TIMEOUT = 120

# 报告章节标题允许的前缀标记：[-] [*] [!] [✓] 或单个 emoji（⚠️ ✅ 💡 📊 …）。
# 不逐个枚举具体标记，避免换一种写法就解析不到。
# 历史 bug：这里原本硬编码 (?:\[✓\]|✅)?，导致模板里用的 [!] 不被识别，
# 整个「总体评价」章节被并入「改进建议」。
HEADING_TAG = r"(?:\[[^\]\n]{1,4}\]|[\U0001F300-\U0001FAFF\u2600-\u27BF][\ufe0f\u200d]?)?"

# --dry-run：只打印将要发布的评论体，不调用 API。方便发布前先核对格式。
DRY_RUN = False

# 发布通道：api = REST（默认），cli = gitcode pr comment（由 gitcode CLI 管登录态）
TRANSPORT = "api"

# 问题块编号：`#### 1. 标题`。中文输入法容易打出 ．／、／。 作序号分隔符，
# 只认半角点会导致整块切不出来、问题被静默丢弃。
ISSUE_NO_PATTERN = r"####\s*\d+\s*[.．、。]"

# 评论尾部标识：默认不加。多数仓库不需要"AI 生成"之类的说明，加了反而淹没结论。
# 需要时用 --sign 打开，或把 SIGN_COMMENT 改成 True。
SIGN_COMMENT = False
SIGNATURE = "*此评论由自动化代码审查工具生成*"

# 章节内容等于这些占位值时视为"没有新增内容"，不单独发整体评论
PLACEHOLDER_VALUES = {"", "无", "无。", "暂无", "略", "N/A", "n/a", "-", "--"}


def _cli_comment_argv(repo_owner: str, repo_name: str, pr_number: str,
                      path: Optional[str] = None,
                      position: Optional[int] = None) -> List[str]:
    """构造 gitcode pr comment 命令。

    --position 要的是文件新侧行号（不是 diff hunk 内的偏移），
    与本脚本从代码块头解析出的行号语义一致。
    """
    argv = ["gitcode", "pr", "comment", str(pr_number),
            "--repo", f"{repo_owner}/{repo_name}", "--body-file", "-"]
    if path and position:
        argv += ["--path", path, "--position", str(position)]
    return argv


def _post_via_cli(argv: List[str], comment_body: str, inline: bool) -> bool:
    """把评论体从 stdin 交给 gitcode CLI 发布。

    走 CLI 时不需要 GITCODE_TOKEN：凭据由 gitcode auth（GC_TOKEN / GITCODE_TOKEN 或 ~/.config/gc/auth.json）提供。
    """
    import shutil
    import subprocess

    if not shutil.which(argv[0]):
        print("未找到 gitcode CLI：bun add -g --trust atomgit-cli@latest"
              "（Windows 上用 gitcode，不要用 gc）")
        return False

    try:
        proc = subprocess.run(argv, input=comment_body, text=True, encoding="utf-8",
                              capture_output=True, timeout=CLI_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"调用 gitcode CLI 失败: {e}")
        return False

    if proc.returncode == 0:
        target = "行级评论" if inline else "整体评论"
        print(f"{target}发布成功（via gitcode CLI）")
        return True

    print(f"发布失败（gitcode 退出码 {proc.returncode}）")
    detail = (proc.stderr or proc.stdout).strip()
    if detail:
        print(detail[-800:])
    return False


def post_comment_to_gitcode(repo_owner: str, repo_name: str, pr_number: str, 
                            comment_body: str, token: Optional[str],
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

    if TRANSPORT == "cli":
        return _post_via_cli(
            _cli_comment_argv(repo_owner, repo_name, pr_number, path, position),
            comment_body,
            inline=bool(path and position),
        )

    url = f"{BASE_URL}/repos/{repo_owner}/{repo_name}/pulls/{pr_number}/comments"
    try:
        import requests
    except ImportError:
        print("缺少 requests 库：pip install requests（--dry-run 模式不需要它）")
        return False

    headers = {"Content-Type": "application/json"}
    data = {
        "body": comment_body
    }
    
    # 如果提供了 path 和 position，添加到请求数据中（行级评论）
    if path and position:
        data["path"] = path
        data["position"] = position

    # 头优先；该接口文档把 access_token 列为必填 query，401/403 时由共用逻辑回退重试
    response = api_request("POST", url, token, headers=headers, json=data)
    if response.status_code in [200, 201]:
        if path and position:
            print(f"行级评论发布成功！文件: {path}, 行号: {position}")
        else:
            print("整体评论发布成功！")
        return True
    else:
        print(f"发布失败: {response.status_code}")
        print(response.text[:800])
        if response.status_code in (401, 403):
            print("提示: " + TOKEN_HINT + "；或改用 --transport cli 复用 gitcode 登录态。")
        elif response.status_code in (400, 422):
            print("提示: 行号可能不在本次改动的新侧范围内，或文件路径不是接口返回的 filename。")
        return False


class CodeRef(NamedTuple):
    """问题块里那一段代码：定位信息 + 内容。

    以前这一坨是 parse_code_block 的 4 元组、再摊成 6 个字典键，
    每个消费方都得记住位置顺序；收成一个记录后按名字取值。
    """

    path: Optional[str]
    start: Optional[int]
    end: Optional[int]
    content: str
    language: Optional[str]
    raw: str

    @property
    def anchored(self) -> bool:
        """能否挂到某一行。范围锚点也算——GitCode 只吃首行。"""
        return bool(self.path and self.start)

    @property
    def location(self) -> str:
        """`src/a.c#L5` 或 `src/a.c#L10-L14`。

        「相关代码」标签只会拿到没有行号的那种形态：能挂行时根本不发这一段。
        """
        if not self.path:
            return ""
        if not self.start:
            return self.path
        text = f"{self.path}#L{self.start}"
        if self.end and self.end != self.start:
            text += f"-L{self.end}"
        return text

    @property
    def log_location(self) -> str:
        """日志用：区间完整写出，并注明评论实际挂在首行。"""
        if self.end and self.start and self.end != self.start:
            return f"{self.location}（自动取首行 L{self.start}）"
        return self.location


def parse_code_block(code_block: str) -> CodeRef:
    """
    解析代码块，提取文件路径、行号、语言和代码内容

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

    语言单独解析，是因为发布评论时要用它重建一个干净的 fence：
    原 fence 头是 ```c:src/a.c#L5 这种「语言 + 定位信息」混排，
    渲染器把整串当语言标识、匹配不到就退化成无高亮的纯文本块。

    Args:
        code_block: 代码块字符串
    """
    # 匹配代码块开头：```语言:文件路径#L行号
    # 支持格式：#L34、#L34-L35、#L34-35
    # 语言不只 w：c++ / c# / f# / objective-c 都合法，用 w 会把它们整块判成解析失败
    pattern = r"```([\w+#.-]*)?(?::([^#\n]+))?(?:#L(\d+)(?:-(?:L)?(\d+))?)?\n([\s\S]*?)```"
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

        return CodeRef(file_path or None, start_line, end_line, code_content,
                       language or None, code_block)

    # 拆不出结构：content 留空，由 raw 原样输出，两个字段各管一件事
    return CodeRef(None, None, None, "", None, code_block)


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
        "code": CodeRef(None, None, None, "", None, ""),
        "risk_level": "",
        "description": "",
        "suggestion": "",
        "raw_text": issue_text
    }
    
    # 提取标题（#### 数字. 标题）
    title_match = re.search(rf"{ISSUE_NO_PATTERN}\s*(.+)", issue_text)
    if title_match:
        issue["title"] = title_match.group(1).strip()
    
    # 提取问题代码块：只认「建议」之前的那一个。
    # 写在「建议」里的是修复示例，不是问题定位——拿它当锚点会把评论贴到建议的位置，
    # 也会让它作为「相关代码」被贴第二遍。
    code_match = re.search(r"(```[\s\S]*?```)", issue_text)
    suggest_at = issue_text.find("**建议**")
    if code_match and (suggest_at == -1 or code_match.start() < suggest_at):
        issue["code"] = parse_code_block(code_match.group(1))
    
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


# 标题里的成对强调：**x** / __x__
_EMPHASIS = re.compile(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1")

# 风险等级 → 圆点。等级只以圆点形式出现在首行，不再单独写一行"风险等级：高"。
RISK_EMOJI = {"高": "🔴", "中": "🟡", "低": "🔵"}


def _bold_title(text: str) -> str:
    """把首行渲染成整行加粗：`**🔴 · 标题**`。

    标题是模型自由书写的文本，自带 `**` 会提前闭合外层加粗
    （`**🔴 · **x** y**` 渲染成三截），所以先把成对强调降级成纯文本，
    再把残余的孤立 `*` 转义，保证整行始终是一个加粗 span。
    """
    text = _EMPHASIS.sub(r"\2", text).strip()
    text = text.replace("*", r"\*")
    return f"**{text}**"


def _related_code_section(code: CodeRef) -> str:
    """评论末尾的「相关代码」段（按需，可能返回空串）。

    只要能挂到某一行上，那一行就在评论上方的 diff 里，代码不必复述——
    范围锚点（`#L10-L14`）也算挂上了：GitCode 只吃单个行号，取首行即可，
    终点不需要靠引用补。
    只有挂不到任何一行（整体评论）时才保留，那时代码是唯一的位置信息。

    能否挂锚点是 issue 自身的属性（`CodeRef.anchored`），由这里直接推导，
    不交给调用方传参——否则换一个调用点就会违约。
    """
    if code.anchored or not code.raw:
        return ""

    if not code.language or not code.content:
        # fence 头既不是「语言:路径#行号」也不是普通 fence，拆不出结构，原样贴回
        return code.raw

    prefix = f"**相关代码**（{code.location}）：" if code.location else "**相关代码**："
    return f"{prefix}\n```{code.language}\n{code.content}\n```"


def format_issue_comment(issue: Dict, sign: Optional[bool] = None) -> str:
    """
    格式化问题为评论内容

    信息层级：等级圆点 + 标题 → 问题描述 → 建议 → （按需）相关代码。
    结论前置，代码后置：能挂到 diff 那一行上时不再复述代码。

    Args:
        issue: 问题字典
        sign: 是否追加尾部标识；None 时跟随全局 SIGN_COMMENT

    Returns:
        格式化后的评论内容
    """
    risk_emoji = RISK_EMOJI.get(issue["risk_level"], "⚪")

    comment_parts = []

    # 首行：等级圆点 + 标题。用整行加粗而不是标题层级——行级评论是批注，
    # 标题层级会和整体评论的"### 💡 改进建议"抢视觉权重。
    head = f"{risk_emoji} · {issue['title']}" if issue["title"] else risk_emoji
    comment_parts.append(_bold_title(head))

    # 问题描述
    if issue["description"]:
        comment_parts.append(f"**问题描述**：{issue['description']}")

    # 建议
    if issue["suggestion"]:
        comment_parts.append(f"**建议**：\n{issue['suggestion']}")

    # 参考代码（按需）
    related_code = _related_code_section(issue["code"])
    if related_code:
        comment_parts.append(related_code)

    # 尾部标识默认不加
    if _sign_enabled(sign):
        comment_parts.append("---\n" + SIGNATURE)

    return "\n\n".join(comment_parts)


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

        code = issue["code"]
        comment_body = format_issue_comment(issue)

        # 能挂到某一行就发成行级评论，挂不上才降级为整体评论
        if code.anchored:
            print(f"  -> 发布行级评论: {code.log_location}")
            success = post_comment_to_gitcode(
                repo_owner, repo_name, pr_number, comment_body, token,
                path=code.path,
                position=code.start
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

  # 走 gitcode CLI 发布（复用 gitcode auth 登录态，不需要 GITCODE_TOKEN）
  python3 pr-comment.py -f review_report.md --parse-report --transport cli \
      --url https://gitcode.com/<owner>/<repo>/merge_requests/<n>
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
    parser.add_argument("--transport", choices=["api", "cli"], default="api",
                        help="发布通道：api=REST（默认，需要 Token），cli=gitcode pr comment（用 CLI 登录态）")
    parser.add_argument("--token-env", metavar="NAME",
                        help="从哪个环境变量读令牌（只收变量名，令牌值不进命令行）")
    parser.add_argument("--url", help="直接给 PR 链接，自动拆出 owner/repo/编号"
                                     "（https://gitcode.com/<owner>/<repo>/merge_requests/<n>）")
    args = parser.parse_args()
    
    # PR 定位：--url 优先，其次 REPO_OWNER / REPO_NAME / PR_NUMBER
    owner = os.environ.get("REPO_OWNER")
    repo = os.environ.get("REPO_NAME")
    pr_num = os.environ.get("PR_NUMBER")
    if args.url:
        try:
            owner, repo, pr_num = parse_pr_url(args.url)
        except ValueError as e:
            print(f"错误: {e}")
            sys.exit(1)

    if not all([owner, repo, pr_num]):
        print("请用 --url 给 PR 链接，或设置 REPO_OWNER, REPO_NAME, PR_NUMBER 环境变量")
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

    # 只在真正需要时读令牌：CLI 传输用 gitcode 自己的登录态，--dry-run 不发请求，
    # 报告里没有可发布章节时也不必先要令牌（否则用户会为一次空发布去配令牌）
    token = None
    if args.transport == "api" and not args.dry_run:
        will_publish = True
        if args.parse_report:
            _issues, _overall = parse_review_report(content)
            will_publish = bool(_issues or _overall)
        if will_publish:
            token = resolve_token(args.token_env)
            if not token:
                if args.token_env:
                    print(f"错误: 环境变量 {args.token_env} 未设置或为空；" + TOKEN_HINT)
                else:
                    print("通过 REST 发布需要令牌：用 --token-env <变量名> 指定（" + TOKEN_HINT + "）。")
                    print("也可用 --transport cli 复用 gitcode 登录态；只想预览请加 --dry-run。")
                sys.exit(1)
    
    content = content.strip()

    DRY_RUN = args.dry_run
    SIGN_COMMENT = args.sign
    TRANSPORT = args.transport
    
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