#!/usr/bin/env python3
"""GitCode breaking-change application helper.

Subcommands:
    collect  --url <issue-or-pr-url> | --repo <owner/repo> --number <n> --kind issue|pr
    validate <application.json> [--evidence evidence.json] [--strict] [--json]
    render   <application.json> [--evidence evidence.json] [--out form.md]
    self-test

All GitCode reads go through the `gitcode` CLI (never `gc` on Windows).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_DIR = HERE.parent
APPLICATION_SCHEMA = SKILL_DIR / "schemas" / "application.schema.json"
EVIDENCE_SCHEMA = SKILL_DIR / "schemas" / "evidence.schema.json"


class BcrError(Exception):
    """Base error for the CLI."""


class UsageError(BcrError):
    """Bad command line / unparseable input."""


class GitcodeError(BcrError):
    """A `gitcode` CLI invocation failed."""


class GitcodeAuthError(GitcodeError):
    """Authentication failed (gitcode exit 4)."""


class IncompleteEvidenceError(BcrError):
    """Evidence is incomplete (e.g. a PR has no linked issue)."""


# --------------------------------------------------------------------------
# Target parsing
# --------------------------------------------------------------------------

_TARGET_RE = re.compile(
    r"(?:https?://gitcode\.com/)?"
    r"(?P<owner>[A-Za-z0-9_.-]+)/(?P<repo>[A-Za-z0-9_.-]+)/"
    r"(?P<kind>issues|issue|merge_requests|merge_request|pulls|pull)/"
    r"(?P<number>\d+)",
    re.IGNORECASE,
)

_ISSUE_URL_RE = re.compile(
    r"https?://gitcode\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/issues/\d+"
)

_FALLBACK_LINKED_ISSUE_RE = re.compile(
    r"(?P<url>https?://gitcode\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/issues/\d+)"
    r"|(?<![A-Za-z0-9_.\-/])(?P<repo>[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)[#＃](?P<repo_number>\d+)"
    r"|(?<![A-Za-z0-9_.\-/])[#＃](?P<bare_number>\d+)"
)


def canonical_url(repo: str, kind: str, number: int) -> str:
    segment = "issues" if kind == "issue" else "merge_requests"
    return f"https://gitcode.com/{repo}/{segment}/{number}"


def parse_target(text: str) -> dict:
    """Parse a GitCode issue/PR URL or `owner/repo/<kind>/<n>` path."""
    if not isinstance(text, str) or not text.strip():
        raise UsageError("空的 issue/PR 链接")
    raw = text.strip()
    cleaned = raw.split("#", 1)[0].split("?", 1)[0].rstrip("/")
    match = _TARGET_RE.search(cleaned)
    if not match:
        raise UsageError(f"无法解析 GitCode issue/PR 链接: {text!r}")
    kind_raw = match.group("kind").lower()
    kind = "issue" if kind_raw in ("issue", "issues") else "pr"
    repo = f"{match.group('owner')}/{match.group('repo')}"
    number = int(match.group("number"))
    return {
        "url": canonical_url(repo, kind, number),
        "input_url": raw,
        "kind": kind,
        "repo": repo,
        "number": number,
    }


# --------------------------------------------------------------------------
# gitcode CLI wrapper
# --------------------------------------------------------------------------


def default_runner(args: list[str]):
    binary = os.environ.get("GITCODE_BIN", "gitcode")
    try:
        proc = subprocess.run(
            [binary, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except FileNotFoundError as exc:
        raise GitcodeError(
            "找不到 gitcode 命令。安装并登录：bun add -g --trust atomgit-cli@latest；"
            "gitcode auth login（Windows 上命令名是 gitcode，不是 gc）"
        ) from exc
    return proc.returncode, proc.stdout, proc.stderr


def _parse_json_text(text: str):
    text = (text or "").strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        starts = [i for i in (text.find("{"), text.find("[")) if i != -1]
        if not starts:
            return None
        try:
            return json.loads(text[min(starts):])
        except json.JSONDecodeError:
            return None


def gitcode_json(args: list[str], runner, allow_partial: bool = False):
    rc, out, err = runner(args)
    data = _parse_json_text(out)
    if rc != 0:
        if rc == 4:
            detail = (err or out or "").strip()
            raise GitcodeAuthError(
                f"gitcode {' '.join(args)} 鉴权失败 (exit 4): {detail[:500]}"
            )
        if allow_partial and data is not None:
            return data, rc, err
        detail = (err or out or "").strip()
        raise GitcodeError(
            f"gitcode {' '.join(args)} 失败 (exit {rc}): {detail[:500]}"
        )
    if data is None:
        raise GitcodeError(
            f"gitcode {' '.join(args)} 未返回合法 JSON: {out[:300]!r}"
        )
    return data, rc, err


def gitcode_text(args: list[str], runner) -> str:
    rc, out, err = runner(args)
    if rc != 0:
        detail = (err or out or "").strip()
        raise GitcodeError(
            f"gitcode {' '.join(args)} 失败 (exit {rc}): {detail[:500]}"
        )
    return out


# --------------------------------------------------------------------------
# Normalization
# --------------------------------------------------------------------------


def _login(user) -> str:
    if isinstance(user, dict):
        return str(user.get("login") or user.get("name") or "")
    if isinstance(user, str):
        return user
    return ""


def _label_names(labels) -> list[str]:
    names = []
    for label in labels or []:
        if isinstance(label, dict):
            name = label.get("name")
        else:
            name = label
        if name:
            names.append(str(name))
    return names


def _normalize_issue_comments(raw) -> list[dict]:
    comments = []
    if not isinstance(raw, list):
        return comments
    for item in raw:
        if not isinstance(item, dict):
            continue
        comments.append(
            {
                "id": item.get("id"),
                "author": _login(item.get("user")),
                "created_at": str(item.get("created_at") or ""),
                "body": str(item.get("body") or ""),
                "comment_type": str(item.get("comment_type") or ""),
            }
        )
    return comments


def _normalize_pr_comments(raw) -> list[dict]:
    comments = []
    if not isinstance(raw, list):
        return comments
    for item in raw:
        if not isinstance(item, dict):
            continue
        comments.append(
            {
                "id": item.get("id"),
                "author": _login(item.get("user")),
                "created_at": str(item.get("created_at") or ""),
                "body": str(item.get("body") or ""),
                "comment_type": str(item.get("comment_type") or ""),
                "diff_file": str(item.get("diff_file") or ""),
                "resolved": bool(item.get("resolved")),
            }
        )
    return comments


def normalize_issue(data, ref: dict) -> dict:
    if isinstance(data, dict) and isinstance(data.get("issue"), dict):
        issue = data["issue"]
        comments_raw = data.get("comments")
    else:
        issue = data if isinstance(data, dict) else {}
        comments_raw = issue.get("comments")
    return {
        "url": str(issue.get("html_url") or ref["url"]),
        "repo": ref["repo"],
        "number": int(issue.get("number") or ref["number"]),
        "title": str(issue.get("title") or ""),
        "body": str(issue.get("body") or ""),
        "state": str(issue.get("state") or ""),
        "author": _login(issue.get("user")),
        "created_at": str(issue.get("created_at") or ""),
        "updated_at": str(issue.get("updated_at") or ""),
        "labels": _label_names(issue.get("labels")),
        "comments": _normalize_issue_comments(comments_raw),
    }


_IR_RECORD_PKG_RE = re.compile(
    r'%"record\.([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*):'
)
_HUNK_HEADER_RE = re.compile(r"^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")
_CJ_IDENT_SEG = r"(?:`[A-Za-z_][A-Za-z0-9_]*`|[A-Za-z_][A-Za-z0-9_]*)"
_CJ_PKG_NAME = rf"(?:{_CJ_IDENT_SEG}(?:\.{_CJ_IDENT_SEG})*)"
_CJ_PACKAGE_RE = re.compile(
    rf"(?m)^\s*(?:(?:public|protected|internal)\s+)?(?:macro\s+)?package\s+({_CJ_PKG_NAME})"
)
_CJ_IMPORT_RE = re.compile(
    rf"(?m)^\s*(?:(?:public|protected|internal|private)\s+)?import\s+(?:\{{([^}}]*)\}}|({_CJ_PKG_NAME}))"
)
_CJ_IMPORT_ITEM_RE = re.compile(rf"^\s*({_CJ_PKG_NAME})")
_REASON_TRAIL_RE = re.compile(r"[\s。；;.]+$")
_GIT_C_ESCAPES = {
    "a": 0x07,
    "b": 0x08,
    "f": 0x0C,
    "n": 0x0A,
    "r": 0x0D,
    "t": 0x09,
    "v": 0x0B,
    "\\": ord("\\"),
    '"': ord('"'),
}


def _strip_reason_part(text: str) -> str:
    return _REASON_TRAIL_RE.sub("", text.strip())


def _is_stdlib_pkg(pkg: str) -> bool:
    return pkg in ("std", "stdx") or pkg.startswith(("std.", "stdx."))


def _unescape_git_path(raw: str) -> str:
    if len(raw) >= 2 and raw[0] == '"' and raw[-1] == '"':
        inner = raw[1:-1]
        out = bytearray()
        i = 0
        n = len(inner)
        while i < n:
            ch = inner[i]
            if ch == "\\" and i + 1 < n:
                nxt = inner[i + 1]
                if nxt in "01234567" and i + 3 < n and all(
                    c in "01234567" for c in inner[i + 1 : i + 4]
                ):
                    byte_val = int(inner[i + 1 : i + 4], 8)
                    if byte_val <= 0xFF:
                        out.append(byte_val)
                        i += 4
                        continue
                    out.extend(ch.encode("utf-8"))
                    i += 1
                    continue
                if nxt in _GIT_C_ESCAPES:
                    out.append(_GIT_C_ESCAPES[nxt])
                    i += 2
                    continue
            out.extend(ch.encode("utf-8"))
            i += 1
        return out.decode("utf-8", errors="replace")
    return raw


def _extract_unified_path(raw: str, prefix: str) -> str:
    cleaned = raw.split("\t", 1)[0].strip()
    if not cleaned:
        return ""
    path = _unescape_git_path(cleaned)
    if path == "/dev/null":
        return ""
    if prefix and path.startswith(prefix):
        path = path[len(prefix) :]
    return path


def _scan_quoted_token(text: str, start: int) -> tuple[str, int] | None:
    i = start + 1
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == '"':
            return text[start : i + 1], i + 1
        i += 1
    return None


def _parse_diff_git_header(line: str) -> str:
    rest = line[len("diff --git ") :]
    if not rest:
        return ""
    if rest.startswith('"'):
        first = _scan_quoted_token(rest, 0)
        if first is None:
            return ""
        first_tok, pos = first
        while pos < len(rest) and rest[pos] == " ":
            pos += 1
        second_raw = rest[pos:]
        if second_raw.startswith('"'):
            second = _scan_quoted_token(second_raw, 0)
            second_tok = second[0] if second is not None else second_raw
        else:
            second_tok = second_raw
        return _extract_unified_path(second_tok, "b/") or _extract_unified_path(
            first_tok, "a/"
        )

    if len(rest) % 2 == 1:
        mid = len(rest) // 2
        if rest[mid] == " ":
            left = rest[:mid]
            right = rest[mid + 1 :]
            if left.startswith("a/") and right.startswith("b/") and left[2:] == right[2:]:
                return right[2:]

    quoted_b = rest.rfind(' "b/')
    if quoted_b != -1:
        second_raw = rest[quoted_b + 1 :]
        second = _scan_quoted_token(second_raw, 0)
        second_tok = second[0] if second is not None else second_raw
        return _extract_unified_path(second_tok, "b/")

    b_idx = rest.rfind(" b/")
    if b_idx != -1:
        return _extract_unified_path(rest[b_idx + 1 :], "b/")
    return _extract_unified_path(rest, "a/")


def _strip_cj_comments_and_strings(code: str) -> str:
    out: list[str] = []
    i = 0
    n = len(code)
    while i < n:
        ch = code[i]
        nxt = code[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            i += 2
            while i < n and code[i] != "\n":
                i += 1
            continue
        if ch == "/" and nxt == "*":
            depth = 1
            i += 2
            while i < n and depth > 0:
                if code[i] == "/" and i + 1 < n and code[i + 1] == "*":
                    depth += 1
                    i += 2
                elif code[i] == "*" and i + 1 < n and code[i + 1] == "/":
                    depth -= 1
                    i += 2
                else:
                    if code[i] == "\n":
                        out.append("\n")
                    i += 1
            continue
        if ch == "#":
            j = i
            while j < n and code[j] == "#":
                j += 1
            if j < n and code[j] in ('"', "'"):
                quote = code[j]
                hashes = j - i
                closer = quote + "#" * hashes
                i = j + 1
                while i < n:
                    if code.startswith(closer, i):
                        i += len(closer)
                        break
                    if code[i] == "\n":
                        out.append("\n")
                    i += 1
                out.append(" ")
                continue
        if code.startswith('"""', i) or code.startswith("'''", i):
            delim = code[i : i + 3]
            i += 3
            while i < n:
                if code[i] == "\\" and i + 1 < n:
                    if code[i + 1] == "\n":
                        out.append("\n")
                    i += 2
                    continue
                if code.startswith(delim, i):
                    i += 3
                    break
                if code[i] == "\n":
                    out.append("\n")
                i += 1
            out.append(" ")
            continue
        if ch in ('"', "'"):
            quote = ch
            i += 1
            while i < n:
                if code[i] == "\\" and i + 1 < n:
                    if code[i + 1] == "\n":
                        out.append("\n")
                    i += 2
                    continue
                if code[i] == quote:
                    i += 1
                    break
                if code[i] == "\n":
                    out.append("\n")
                i += 1
            out.append(" ")
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _add_pkg_prefixes(pkgs: set[str], raw_path: str):
    parts = raw_path.replace("`", "").split(".")
    for end in range(1, len(parts) + 1):
        pkgs.add(".".join(parts[:end]))


def _extract_cj_example_packages(code: str) -> set[str]:
    cleaned = _strip_cj_comments_and_strings(code)
    pkgs: set[str] = set()
    declared = _CJ_PACKAGE_RE.findall(cleaned)
    if declared:
        for raw_pkg in declared:
            pkgs.add(raw_pkg.replace("`", ""))
    else:
        pkgs.add("default")
    for group_body, single_imp in _CJ_IMPORT_RE.findall(cleaned):
        if single_imp:
            _add_pkg_prefixes(pkgs, single_imp)
            continue
        for item in group_body.split(","):
            match = _CJ_IMPORT_ITEM_RE.match(item)
            if match:
                _add_pkg_prefixes(pkgs, match.group(1))
    return pkgs


def parse_diff_files(diff: str) -> list[str]:
    """Extract changed file paths from unified diff headers, deduplicated in order."""
    if not isinstance(diff, str) or not diff:
        return []
    files: list[str] = []
    seen: set[str] = set()

    def add(path: str | None):
        if not path or path == "/dev/null" or path in seen:
            return
        seen.add(path)
        files.append(path)

    lines = diff.splitlines()
    git_indices = [i for i, line in enumerate(lines) if line.startswith("diff --git ")]
    if git_indices:
        for idx, start in enumerate(git_indices):
            end = git_indices[idx + 1] if idx + 1 < len(git_indices) else len(lines)
            header_path = ""
            rename_or_copy = ""
            minus_path = ""
            plus_path = ""
            for line in lines[start + 1 : end]:
                if line.startswith("@@ "):
                    break
                if line.startswith("rename to "):
                    rename_or_copy = _extract_unified_path(line[len("rename to ") :], "")
                elif line.startswith("copy to ") and not rename_or_copy:
                    rename_or_copy = _extract_unified_path(line[len("copy to ") :], "")
                elif line.startswith("--- ") and not minus_path:
                    minus_path = _extract_unified_path(line[4:], "a/")
                elif line.startswith("+++ ") and not plus_path:
                    plus_path = _extract_unified_path(line[4:], "b/")
            header_path = (
                rename_or_copy
                or plus_path
                or minus_path
                or _parse_diff_git_header(lines[start])
            )
            add(header_path)
        return files

    i = 0
    n = len(lines)
    old_rem = 0
    new_rem = 0
    while i < n:
        line = lines[i]
        if old_rem > 0 or new_rem > 0:
            if line.startswith("\\ "):
                i += 1
                continue
            if line.startswith("-"):
                old_rem = max(0, old_rem - 1)
                i += 1
                continue
            if line.startswith("+"):
                new_rem = max(0, new_rem - 1)
                i += 1
                continue
            if line == "" or line.startswith(" "):
                old_rem = max(0, old_rem - 1)
                new_rem = max(0, new_rem - 1)
                i += 1
                continue
            old_rem = 0
            new_rem = 0

        hunk_match = _HUNK_HEADER_RE.match(line)
        if hunk_match:
            old_rem = int(hunk_match.group(1)) if hunk_match.group(1) is not None else 1
            new_rem = int(hunk_match.group(2)) if hunk_match.group(2) is not None else 1
            i += 1
            continue

        if i + 1 < n and line.startswith("--- ") and lines[i + 1].startswith("+++ "):
            minus_raw = line[4:].split("\t", 1)[0].strip()
            plus_raw = lines[i + 1][4:].split("\t", 1)[0].strip()
            minus_unesc = _unescape_git_path(minus_raw)
            plus_unesc = _unescape_git_path(plus_raw)
            looks_like_pair = (
                minus_unesc.startswith("a/")
                or minus_unesc == "/dev/null"
                or plus_unesc.startswith("b/")
                or plus_unesc == "/dev/null"
                or (i + 2 < n and lines[i + 2].startswith("@@ "))
            )
            if looks_like_pair:
                plus_path = _extract_unified_path(lines[i + 1][4:], "b/")
                minus_path = _extract_unified_path(line[4:], "a/")
                add(plus_path or minus_path)
                i += 2
                continue
        i += 1
    return files


def normalize_pr(data, ref: dict, diff: str) -> dict:
    if isinstance(data, dict) and isinstance(data.get("pull_request"), dict):
        pr = data["pull_request"]
        comments_raw = data.get("comments")
    else:
        pr = data if isinstance(data, dict) else {}
        comments_raw = pr.get("comments")
    head = pr.get("head") if isinstance(pr.get("head"), dict) else {}
    base = pr.get("base") if isinstance(pr.get("base"), dict) else {}

    def _int(value) -> int:
        try:
            return int(value or 0)
        except (TypeError, ValueError):
            return 0

    return {
        "url": str(pr.get("html_url") or ref["url"]),
        "repo": ref["repo"],
        "number": int(pr.get("number") or ref["number"]),
        "title": str(pr.get("title") or ""),
        "body": str(pr.get("body") or pr.get("description") or ""),
        "state": str(pr.get("state") or ""),
        "author": _login(pr.get("user")),
        "created_at": str(pr.get("created_at") or ""),
        "updated_at": str(pr.get("updated_at") or ""),
        "head_branch": str(head.get("ref") or ""),
        "base_branch": str(base.get("ref") or ""),
        "commits": _int(pr.get("commits")),
        "additions": _int(pr.get("additions")),
        "deletions": _int(pr.get("deletions")),
        "changed_files": _int(pr.get("changed_files")),
        "diff_files": parse_diff_files(diff or ""),
        "labels": _label_names(pr.get("labels")),
        "diff": diff or "",
        "comments": _normalize_pr_comments(comments_raw),
    }


def _pr_body(data) -> str:
    if not isinstance(data, dict):
        return ""
    pr = data.get("pull_request") if isinstance(data.get("pull_request"), dict) else data
    return str(pr.get("body") or pr.get("description") or "")


def resolve_linked_issues(
    pr_repo: str, pr_number: int, pr_body: str, runner, warnings: list[str]
) -> list[dict]:
    linked: list[dict] = []
    try:
        data, _rc, _err = gitcode_json(
            ["api", f"repos/{pr_repo}/pulls/{pr_number}/issues"], runner
        )
        items = data if isinstance(data, list) else []
    except GitcodeAuthError:
        raise
    except GitcodeError as exc:
        warnings.append(f"读取 PR 关联 issue 失败，回退解析 PR 描述: {exc}")
        items = []
    for item in items:
        if not isinstance(item, dict):
            continue
        url = item.get("html_url") or item.get("url")
        if not url:
            continue
        try:
            ref = parse_target(str(url))
        except UsageError:
            continue
        if ref["kind"] == "issue":
            entry = {"url": ref["url"], "repo": ref["repo"], "number": ref["number"]}
            if entry not in linked:
                linked.append(entry)
    if not linked:
        seen = set()

        def add_fallback(repo: str, number: int):
            key = (repo, number)
            if key in seen:
                return
            seen.add(key)
            linked.append(
                {
                    "url": canonical_url(repo, "issue", number),
                    "repo": repo,
                    "number": number,
                }
            )

        for match in _FALLBACK_LINKED_ISSUE_RE.finditer(pr_body or ""):
            if match.group("url"):
                try:
                    ref = parse_target(match.group("url"))
                except UsageError:
                    continue
                if ref["kind"] == "issue":
                    add_fallback(ref["repo"], ref["number"])
            elif match.group("repo"):
                add_fallback(match.group("repo"), int(match.group("repo_number")))
            else:
                add_fallback(pr_repo, int(match.group("bare_number")))
        if linked:
            warnings.append(
                "PR 关联 issue 接口未返回 issue，已回退解析 PR 描述中的 issue 链接"
            )
    if not linked:
        raise IncompleteEvidenceError(
            f"PR {pr_repo}#{pr_number} 未关联 issue，无法确定 PR 族；"
            "请传入 issue 链接或在 PR 描述中补充 issue 链接后重试"
        )
    return linked


def resolve_pr_family(
    issues, input_target: dict, runner, warnings: list[str]
) -> list[dict]:
    if isinstance(issues, dict):
        issues = [issues]
    if len(issues) > 1:
        warnings.append(
            f"PR 关联多个 issue（{len(issues)} 个），已合并全部 issue 的 PR 族"
        )
    family: list[dict] = []
    seen = set()
    for index, issue in enumerate(issues):
        try:
            data, _rc, _err = gitcode_json(
                [
                    "issue",
                    "prs",
                    str(issue["number"]),
                    "-R",
                    issue["repo"],
                    "--json",
                ],
                runner,
            )
        except GitcodeError as exc:
            if index == 0:
                raise
            warnings.append(
                f"读取关联 issue {issue.get('repo')}#{issue.get('number')} "
                f"的 PR 族失败，已跳过: {exc}"
            )
            continue
        items = data if isinstance(data, list) else []
        for item in items:
            if not isinstance(item, dict):
                continue
            url = item.get("html_url")
            if not url:
                continue
            try:
                ref = parse_target(str(url))
            except UsageError:
                continue
            if ref["kind"] != "pr":
                continue
            key = (ref["repo"], ref["number"])
            if key in seen:
                continue
            seen.add(key)
            family.append(
                {"url": ref["url"], "repo": ref["repo"], "number": ref["number"]}
            )
    if input_target["kind"] == "pr":
        key = (input_target["repo"], input_target["number"])
        if key not in seen:
            warnings.append("issue prs 未返回输入 PR，已将其补入 PR 族")
            family.insert(
                0,
                {
                    "url": canonical_url(input_target["repo"], "pr", input_target["number"]),
                    "repo": input_target["repo"],
                    "number": input_target["number"],
                },
            )
        else:
            family.sort(
                key=lambda r: 0 if (r["repo"], r["number"]) == key else 1
            )
    return family


# --------------------------------------------------------------------------
# Compatibility conclusion
# --------------------------------------------------------------------------

COMPAT_MARKER_RE = re.compile(
    r"【\s*兼容性(?:结论|检查)\s*】|^\s*兼容性结论\s*[：:]", re.MULTILINE
)
SHARED_ACROSS_FAMILY_RE = re.compile(r"同\s*Issue\s*关联\s*PR\s*共享")


def parse_iso(value: str):
    if not value:
        return datetime.min.replace(tzinfo=timezone.utc)
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)


def _comment_sort_key(comment: dict):
    return (parse_iso(comment.get("created_at", "")), comment.get("id") or 0)


def _comment_id_sort_key(value):
    if isinstance(value, int) and not isinstance(value, bool):
        return (1, value)
    if value is None:
        return (0, 0)
    return (2, str(value))


def _candidate_sort_key(candidate: dict):
    return (
        parse_iso(candidate.get("created_at") or ""),
        _comment_id_sort_key(candidate.get("comment_id")),
        str(candidate.get("pr_url") or ""),
    )


def collect_conclusion_candidates(family_prs: list[dict]) -> dict:
    candidates: list[dict] = []
    for pr in family_prs:
        pr_url = pr.get("url") or ""
        for comment in pr.get("comments") or []:
            if not isinstance(comment, dict):
                continue
            body = str(comment.get("body") or "")
            if not COMPAT_MARKER_RE.search(body):
                continue
            candidates.append(
                {
                    "comment_id": comment.get("id"),
                    "pr_url": pr_url,
                    "author": comment.get("author") or "",
                    "created_at": comment.get("created_at") or "",
                    "body": body,
                    "shared_across_family": bool(
                        SHARED_ACROSS_FAMILY_RE.search(body)
                    ),
                }
            )

    if not candidates:
        return {
            "found": False,
            "candidates": [],
            "latest_candidate": None,
            "warnings": [
                "PR 族评论中未找到【兼容性结论】/【兼容性检查】标记；"
                "不要编造结论，请等待结论评论或向用户确认"
            ],
        }

    candidates.sort(key=_candidate_sort_key)
    warnings: list[str] = []
    if len(candidates) > 1:
        warnings.append(
            "存在多条候选结论评论，请按内容与时间核对冲突、通常以最新为准"
        )
    return {
        "found": True,
        "candidates": candidates,
        "latest_candidate": dict(candidates[-1]),
        "warnings": warnings,
    }


# --------------------------------------------------------------------------
# collect
# --------------------------------------------------------------------------


def collect(target: dict, runner=None) -> dict:
    runner = runner or default_runner
    warnings: list[str] = []
    input_target = target
    prefetched = {}

    if input_target["kind"] == "pr":
        pr_data = None
        try:
            pr_data, rc, err = gitcode_json(
                [
                    "pr",
                    "view",
                    str(input_target["number"]),
                    "-R",
                    input_target["repo"],
                    "--comments",
                    "--json",
                ],
                runner,
                allow_partial=True,
            )
            if rc != 0:
                warnings.append(
                    f"输入 PR 详情/评论部分获取失败: {(err or '').strip()[:200]}"
                )
            prefetched[(input_target["repo"], input_target["number"])] = pr_data
        except GitcodeAuthError:
            raise
        except GitcodeError as exc:
            warnings.append(f"读取输入 PR 失败: {exc}")
        linked_issues = resolve_linked_issues(
            input_target["repo"],
            input_target["number"],
            _pr_body(pr_data),
            runner,
            warnings,
        )
        issue_ref = linked_issues[0]
    else:
        issue_ref = {
            "url": input_target["url"],
            "repo": input_target["repo"],
            "number": input_target["number"],
        }
        linked_issues = [issue_ref]

    issue_data, issue_rc, issue_err = gitcode_json(
        [
            "issue",
            "view",
            str(issue_ref["number"]),
            "-R",
            issue_ref["repo"],
            "--comments",
            "--json",
        ],
        runner,
        allow_partial=True,
    )
    if issue_rc != 0:
        warnings.append(
            f"issue 评论部分获取失败: {(issue_err or '').strip()[:200]}"
        )
    issue = normalize_issue(issue_data, issue_ref)

    family = resolve_pr_family(linked_issues, input_target, runner, warnings)
    if not family:
        warnings.append("该 issue 未关联任何 PR，无法获取修复代码与兼容性结论")

    family_prs = []
    for ref in family:
        key = (ref["repo"], ref["number"])
        data = prefetched.get(key)
        if data is None:
            data, rc, err = gitcode_json(
                [
                    "pr",
                    "view",
                    str(ref["number"]),
                    "-R",
                    ref["repo"],
                    "--comments",
                    "--json",
                ],
                runner,
                allow_partial=True,
            )
            if rc != 0:
                warnings.append(
                    f"PR {ref['url']} 详情/评论部分获取失败: {(err or '').strip()[:200]}"
                )
        diff = ""
        try:
            diff = gitcode_text(
                ["pr", "diff", str(ref["number"]), "-R", ref["repo"]], runner
            )
        except GitcodeError as exc:
            warnings.append(f"PR {ref['url']} diff 获取失败: {exc}")
        family_prs.append(normalize_pr(data, ref, diff))

    conclusion = collect_conclusion_candidates(family_prs)

    evidence = {
        "schema_version": "1.0",
        "input": {
            "url": input_target.get("input_url") or input_target["url"],
            "kind": input_target["kind"],
            "repo": input_target["repo"],
            "number": input_target["number"],
        },
        "issue": issue,
        "linked_issues": linked_issues,
        "pr_family": family_prs,
        "compatibility_conclusion": conclusion,
        "warnings": warnings,
    }
    return evidence


# --------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------


def load_schema(path: Path = APPLICATION_SCHEMA) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


_TYPE_LABELS = {
    "object": "对象",
    "array": "数组",
    "string": "字符串",
    "integer": "整数",
    "number": "数字",
    "boolean": "布尔值",
    "null": "null",
}

_PATTERN_CACHE: dict[str, re.Pattern] = {}


def _json_type_name(value) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def _json_type_matches(value, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    return False


def _json_equal(left, right) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left == right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return left == right
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(
            _json_equal(left[key], right[key]) for key in left
        )
    if isinstance(left, list):
        return len(left) == len(right) and all(
            _json_equal(a, b) for a, b in zip(left, right)
        )
    return left == right


def _has_unescaped_trailing_dollar(pattern: str) -> bool:
    if not pattern.endswith("$"):
        return False
    backslashes = 0
    index = len(pattern) - 2
    while index >= 0 and pattern[index] == "\\":
        backslashes += 1
        index -= 1
    return backslashes % 2 == 0


def _compile_pattern(pattern: str):
    cached = _PATTERN_CACHE.get(pattern)
    if cached is not None:
        return cached
    source = pattern
    if _has_unescaped_trailing_dollar(source):
        # ECMA-262 `$` matches only at end of input; Python's `$` also matches
        # before a trailing newline, so anchor strictly at end of string.
        source = source[:-1] + r"\Z"
    compiled = re.compile(source)
    _PATTERN_CACHE[pattern] = compiled
    return compiled


def _resolve_schema_ref(ref: str, root):
    if ref == "#":
        return root
    if not isinstance(ref, str) or not ref.startswith("#/"):
        return None
    node = root
    for raw_part in ref[2:].split("/"):
        part = raw_part.replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict) and part in node:
            node = node[part]
        else:
            return None
    return node


def schema_errors(value, schema, path: str = "", root=None) -> list[str]:
    """Validate value against the JSON Schema subset used by this skill's schemas."""
    if root is None:
        root = schema
    return _schema_errors(value, schema, path, root)


def _schema_errors(value, schema, path: str, root) -> list[str]:
    if not isinstance(schema, dict):
        return []
    label = path or "application"
    errors: list[str] = []

    if "$ref" in schema:
        target = _resolve_schema_ref(schema["$ref"], root)
        if target is None:
            errors.append(f"{label} 无法解析 schema 引用 {schema['$ref']!r}")
            return errors
        errors.extend(_schema_errors(value, target, path, root))

    if "type" in schema:
        expected = schema["type"]
        expected_types = [expected] if isinstance(expected, str) else list(expected)
        if not any(_json_type_matches(value, item) for item in expected_types):
            expected_text = " / ".join(
                f"{_TYPE_LABELS.get(item, item)}（{item}）" for item in expected_types
            )
            current = _json_type_name(value)
            errors.append(
                f"{label} 必须是{expected_text}，当前为"
                f"{_TYPE_LABELS.get(current, current)}（{current}）"
            )

    if "const" in schema and not _json_equal(value, schema["const"]):
        errors.append(f"{label} 必须等于 {schema['const']!r}，当前为 {value!r}")

    if "enum" in schema and not any(
        _json_equal(value, item) for item in schema["enum"]
    ):
        allowed = ", ".join(repr(item) for item in schema["enum"])
        errors.append(f"{label} 取值 {value!r} 不在可选值中: {allowed}")

    if isinstance(value, str):
        length = len(value)
        if "minLength" in schema and length < schema["minLength"]:
            errors.append(
                f"{label} 长度不足（至少 {schema['minLength']} 个字符，当前 {length}）"
            )
        if "maxLength" in schema and length > schema["maxLength"]:
            errors.append(
                f"{label} 超过最大长度 {schema['maxLength']}（当前 {length} 个字符）"
            )
        if "pattern" in schema:
            compiled = _compile_pattern(schema["pattern"])
            if not compiled.search(value):
                errors.append(f"{label} 不符合格式 {schema['pattern']}: {value!r}")

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{label} 不能小于 {schema['minimum']}，当前为 {value!r}")

    if isinstance(value, dict):
        properties = schema.get("properties")
        properties = properties if isinstance(properties, dict) else {}
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{label} 缺少必填字段: {key}")
        for key, item in value.items():
            child_path = f"{path}.{key}" if path else key
            if key in properties:
                errors.extend(_schema_errors(item, properties[key], child_path, root))
                continue
            additional = schema.get("additionalProperties", True)
            if additional is False:
                errors.append(
                    f"{child_path} 不是允许的字段（additionalProperties: false）"
                )
            elif isinstance(additional, dict):
                errors.extend(_schema_errors(item, additional, child_path, root))

    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(
                f"{label} 至少需要 {schema['minItems']} 个元素，当前为 {len(value)} 个"
            )
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(
                f"{label} 最多允许 {schema['maxItems']} 个元素，当前为 {len(value)} 个"
            )
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for index, item in enumerate(value, 1):
                errors.extend(
                    _schema_errors(item, item_schema, f"{path}[{index}]", root)
                )

    if "allOf" in schema:
        for subschema in schema["allOf"]:
            errors.extend(_schema_errors(value, subschema, path, root))

    if "if" in schema:
        condition_ok = not _schema_errors(value, schema["if"], path, root)
        branch = schema.get("then") if condition_ok else schema.get("else")
        if isinstance(branch, dict):
            errors.extend(_schema_errors(value, branch, path, root))

    for keyword in ("anyOf", "oneOf"):
        if keyword not in schema:
            continue
        subschemas = schema.get(keyword)
        if not isinstance(subschemas, list) or not subschemas:
            errors.append(
                f"{label} 的 {keyword} 必须是至少包含一个子 schema 的数组"
            )
            continue
        passed = sum(
            1
            for subschema in subschemas
            if not _schema_errors(value, subschema, path, root)
        )
        if keyword == "anyOf":
            if passed < 1:
                errors.append(f"{label} 不满足 anyOf 中任一子 schema")
        elif passed != 1:
            errors.append(
                f"{label} 必须恰好满足 oneOf 中一个子 schema（当前匹配 {passed} 个）"
            )

    return errors


def _is_blank_str(value) -> bool:
    return isinstance(value, str) and not value.strip()


def _is_whitespace_only(value) -> bool:
    return isinstance(value, str) and bool(value) and not value.strip()


_UNSET = object()


def validate_application(app, evidence=_UNSET, schema=None):
    schema = schema or load_schema()
    errors: list[str] = []
    warnings: list[str] = []

    def err(message: str):
        errors.append(message)

    def warn(message: str):
        warnings.append(message)

    if not isinstance(app, dict):
        return ["application 必须是 JSON 对象"], []

    errors.extend(schema_errors(app, schema))

    title = app.get("title")
    if isinstance(title, str):
        if "\n" in title or "\r" in title:
            err("title 必须是一句话，不能包含换行")
        if len(title) > 60:
            warn(f"title 较长（{len(title)} 字符），建议压缩为一句话")

    related_prs = app.get("related_prs")
    if isinstance(related_prs, list):
        seen_prs = set()
        for i, pr_url in enumerate(related_prs, 1):
            prefix = f"related_prs[{i}]"
            if _is_whitespace_only(pr_url):
                err(f"{prefix} 不能为空白")
            elif isinstance(pr_url, str):
                if "\n" in pr_url or "\r" in pr_url:
                    err(f"{prefix} 必须是单行 PR 链接，不能包含换行")
                elif pr_url.strip() != pr_url:
                    err(f"{prefix} 不能包含首尾空白")
                elif pr_url in seen_prs:
                    err(f"related_prs 包含重复的 PR 链接: {pr_url}")
                seen_prs.add(pr_url)

    reason_necessity = app.get("reason_necessity")
    if isinstance(reason_necessity, dict):
        for field in ("problem", "impact_if_unchanged", "necessity_rationale"):
            if _is_whitespace_only(reason_necessity.get(field)):
                err(f"reason_necessity.{field} 不能为空白")
        for field in ("problem", "impact_if_unchanged"):
            val = reason_necessity.get(field)
            if isinstance(val, str) and val.strip() and not _strip_reason_part(val):
                err(f"reason_necessity.{field} 不能仅包含标点")
        problem_val = reason_necessity.get("problem")
        impact_val = reason_necessity.get("impact_if_unchanged")
        has_multiline_or_fence = any(
            isinstance(val, str) and ("\n" in val or "\r" in val or "```" in val or "~~~" in val)
            for val in (problem_val, impact_val)
        )
        if has_multiline_or_fence:
            warn(
                "reason_necessity 应为单行简明概述，不要包含换行或代码块；"
                "技术细节请放到二选一或适配指导"
            )
        if (
            isinstance(problem_val, str)
            and isinstance(impact_val, str)
            and problem_val.strip()
            and impact_val.strip()
        ):
            clean_problem = _strip_reason_part(problem_val)
            clean_impact = _strip_reason_part(impact_val)
            if clean_problem and clean_impact:
                combined_len = len(clean_problem) + len(clean_impact)
                if combined_len > 160:
                    warn(
                        f"reason_necessity 合并后较长（{combined_len} 字符），"
                        "建议 ≤ 150 字符（超过 160 字符触发 warning），从用户视角简明概括现象与直接影响；"
                        "原理、测试数值与未验证平台备注放到二选一或适配指导"
                    )

    is_compatible = app.get("is_compatible")
    response = app.get("incompatibility_response")
    response_dict = response if isinstance(response, dict) else {}
    mode = response_dict.get("mode")
    points = response_dict.get("points")
    points_list = points if isinstance(points, list) else []

    indices = []
    for i, point in enumerate(points_list, 1):
        prefix = f"incompatibility_response.points[{i}]"
        if not isinstance(point, dict):
            continue
        idx = point.get("index")
        if isinstance(idx, int) and not isinstance(idx, bool) and idx >= 1:
            indices.append(idx)
        point_text = point.get("incompatibility_point")
        if _is_whitespace_only(point_text):
            err(f"{prefix}.incompatibility_point 不能为空白")
        elif isinstance(point_text, str) and ("\n" in point_text or "\r" in point_text):
            err(f"{prefix}.incompatibility_point 必须是一行，不能包含换行")
        resp = point.get("response")
        if not isinstance(resp, dict):
            continue
        if mode == "breaking_justification":
            for field in (
                "why_must_change",
                "impact_if_unchanged",
                "developer_benefit",
            ):
                if _is_blank_str(resp.get(field)):
                    err(f"{prefix}.response.{field} 不能为空白（不兼容申请必须逐条说明）")
        elif mode == "compatible_clarification":
            if _is_blank_str(resp.get("clarification")):
                err(f"{prefix}.response.clarification 不能为空白（误报必须逐条澄清）")
    if indices and indices != list(range(1, len(points_list) + 1)):
        err(f"points.index 必须从 1 连续递增，当前为 {indices}")

    guide = app.get("adaptation_guide")
    if isinstance(guide, dict):
        scenarios = guide.get("affected_scenarios")
        if isinstance(scenarios, list):
            for i, scenario in enumerate(scenarios, 1):
                if _is_whitespace_only(scenario):
                    err(f"adaptation_guide.affected_scenarios[{i}] 不能为空白")
        examples = guide.get("examples")
        example_pkgs: set[str] = set()
        if isinstance(examples, list):
            for i, example in enumerate(examples, 1):
                if not isinstance(example, dict):
                    continue
                prefix = f"adaptation_guide.examples[{i}]"
                for field in ("title", "language", "code"):
                    if _is_whitespace_only(example.get(field)):
                        err(f"{prefix}.{field} 不能为空白")
                if "source" in example and _is_whitespace_only(example.get("source")):
                    err(f"{prefix}.source 不能为空白")
                lang = example.get("language")
                code = example.get("code")
                if (
                    isinstance(lang, str)
                    and lang.strip().lower() in ("cangjie", "cj")
                    and isinstance(code, str)
                    and code.strip()
                ):
                    example_pkgs.update(_extract_cj_example_packages(code))
        changes = guide.get("behavior_changes")
        ir_pkgs: set[str] = set()
        if isinstance(changes, list):
            for i, change in enumerate(changes, 1):
                if not isinstance(change, dict):
                    continue
                prefix = f"adaptation_guide.behavior_changes[{i}]"
                for field in ("scenario", "before", "after"):
                    if _is_whitespace_only(change.get(field)):
                        err(f"{prefix}.{field} 不能为空白")
                if "context" in change and _is_whitespace_only(change.get("context")):
                    err(f"{prefix}.context 不能为空白")
                before_text = change.get("before")
                after_text = change.get("after")
                before_pkgs = (
                    {
                        pkg
                        for pkg in _IR_RECORD_PKG_RE.findall(before_text)
                        if not _is_stdlib_pkg(pkg)
                    }
                    if isinstance(before_text, str)
                    else set()
                )
                after_pkgs = (
                    {
                        pkg
                        for pkg in _IR_RECORD_PKG_RE.findall(after_text)
                        if not _is_stdlib_pkg(pkg)
                    }
                    if isinstance(after_text, str)
                    else set()
                )
                if before_pkgs and after_pkgs and before_pkgs != after_pkgs:
                    warn(
                        f"{prefix} 的 before 与 after 使用了不同的包前缀 "
                        f"（before: {sorted(before_pkgs)}，after: {sorted(after_pkgs)}），"
                        "请确认是否同源同口径对照"
                    )
                ir_pkgs.update(before_pkgs)
                ir_pkgs.update(after_pkgs)
        if example_pkgs and ir_pkgs:
            missing_pkgs = sorted(ir_pkgs - example_pkgs)
            if missing_pkgs:
                warn(
                    "行为对比表 IR 中的包前缀 "
                    f"（{missing_pkgs}）与仓颉示例代码声明的包名 "
                    f"（{sorted(example_pkgs)}）不一致，请核对示例代码的 package 声明"
                )
        guidance = guide.get("guidance")
        if isinstance(guidance, list):
            for i, item in enumerate(guidance, 1):
                if _is_whitespace_only(item):
                    err(f"adaptation_guide.guidance[{i}] 不能为空白")
        verification = guide.get("verification")
        if isinstance(verification, list):
            for i, item in enumerate(verification, 1):
                if _is_whitespace_only(item):
                    err(f"adaptation_guide.verification[{i}] 不能为空白")

    analysis = app.get("analysis")
    if isinstance(analysis, dict):
        if _is_whitespace_only(analysis.get("behavior_summary")):
            err("analysis.behavior_summary 不能为空白（修复代码的实际行为总结）")
        open_questions = analysis.get("open_questions")
        if isinstance(open_questions, list):
            blanks = [
                i for i, question in enumerate(open_questions, 1)
                if _is_whitespace_only(question)
            ]
            for i in blanks:
                err(f"analysis.open_questions[{i}] 不能为空白")
            if (
                open_questions
                and not blanks
                and all(isinstance(q, str) for q in open_questions)
            ):
                warn(f"仍有 {len(open_questions)} 个待确认项，交付时需向用户列出")

    change_type = app.get("change_type")
    reason_category = app.get("reason_category")
    basis = analysis.get("change_type_basis") if isinstance(analysis, dict) else None
    if change_type == "语言规则变更" and (
        reason_category in ("实现缺陷bug", "方案设计问题")
        or basis == "实现缺陷修正"
    ):
        warn(
            "change_type 为「语言规则变更」，但原因分类/判定依据指向实现问题："
            "通常为编译器/工具实现问题；若语言规范未变，应改用 SDK变更 + SDK中编译工具变更"
        )
    if change_type == "SDK变更" and basis == "规范修订":
        warn(
            "change_type 为「SDK变更」但 analysis.change_type_basis 为「规范修订」："
            "若语言规范本身已修订，应改用 语言规则变更（工具链实施取 工具链行为变更）"
        )

    if evidence is not _UNSET:
        if not isinstance(evidence, dict):
            err("evidence 必须是 JSON 对象")
        else:
            conclusion = evidence.get("compatibility_conclusion")
            candidates = []
            if not isinstance(conclusion, dict):
                err("evidence.compatibility_conclusion 必须是 JSON 对象")
            else:
                found = conclusion.get("found")
                raw_candidates = conclusion.get("candidates")
                candidates = raw_candidates if isinstance(raw_candidates, list) else []
                reasons = []
                if found is not True:
                    reasons.append("compatibility_conclusion.found 不为 true")
                if not isinstance(raw_candidates, list):
                    reasons.append("compatibility_conclusion.candidates 不是数组")
                elif not candidates:
                    reasons.append("compatibility_conclusion.candidates 为空数组")
                if reasons:
                    err(
                        "evidence 中没有兼容性结论（"
                        + "；".join(reasons)
                        + "），不得填表或渲染"
                    )

                source_raw = app.get("source")
                source = source_raw if isinstance(source_raw, dict) else {}
                source_cc = source.get("compatibility_conclusion")
                if not isinstance(source_raw, dict) or not isinstance(source_cc, dict):
                    err(
                        "提供 --evidence 时 application.source.compatibility_conclusion 必填"
                    )
                else:
                    verdict = source_cc.get("verdict")
                    source_cid = source_cc.get("comment_id")
                    source_pr_url = source_cc.get("pr_url")
                    matched = None
                    has_identity_keys = (
                        "comment_id" in source_cc and "pr_url" in source_cc
                    )
                    if candidates and has_identity_keys:
                        for candidate in candidates:
                            if not isinstance(candidate, dict):
                                continue
                            if (
                                candidate.get("comment_id") == source_cid
                                and candidate.get("pr_url") == source_pr_url
                            ):
                                matched = candidate
                                break
                        if matched is None:
                            err(
                                "source.compatibility_conclusion 未匹配 evidence 候选结论评论"
                            )
                    if matched is not None:
                        latest = conclusion.get("latest_candidate")
                        if (
                            not isinstance(latest, dict)
                            or matched.get("comment_id") != latest.get("comment_id")
                            or matched.get("pr_url") != latest.get("pr_url")
                        ):
                            warn(
                                "所选结论评论不是最新候选 latest_candidate，"
                                "请核对冲突并以 open_questions 说明"
                            )
                    if verdict == "incompatible" and is_compatible not in (
                        "不兼容变更",
                        "废弃变更",
                    ):
                        err("兼容性结论为不兼容，is_compatible 必须为「不兼容变更」或「废弃变更」")
                    if verdict == "compatible" and is_compatible != "兼容变更":
                        err("兼容性结论为兼容/误报，is_compatible 必须为「兼容变更」")
                    if matched is not None:
                        body = matched.get("body")
                        normalized_body = re.sub(
                            r"\s+", "", body if isinstance(body, str) else ""
                        )
                        quotes = (
                            analysis.get("evidence_quotes")
                            if isinstance(analysis, dict)
                            else None
                        )
                        quotes_valid = isinstance(quotes, list) and all(
                            isinstance(quote, str) and len(quote) >= 1
                            for quote in quotes
                        )
                        if quotes_valid:
                            matched_quotes = set()
                            for quote in quotes:
                                normalized_quote = re.sub(r"\s+", "", quote)
                                if (
                                    normalized_quote
                                    and normalized_quote in normalized_body
                                ):
                                    matched_quotes.add(normalized_quote)
                            required_quotes = 1 + len(points_list)
                            if len(matched_quotes) < required_quotes:
                                err(
                                    "analysis.evidence_quotes 逐字摘录不足：至少需要 "
                                    "verdict 行 1 条 + 每个不兼容点 1 条逐字摘录"
                                    f"（共 {required_quotes} 条），当前匹配 "
                                    f"{len(matched_quotes)} 条"
                                )

            ev_issue = evidence.get("issue") or {}
            source_for_issue = (
                app.get("source") if isinstance(app.get("source"), dict) else {}
            )
            if (
                isinstance(ev_issue, dict)
                and source_for_issue.get("issue_url")
                and ev_issue.get("url")
                and source_for_issue["issue_url"] != ev_issue["url"]
            ):
                warn(
                    f"source.issue_url ({source_for_issue['issue_url']}) 与 "
                    f"evidence.issue.url ({ev_issue['url']}) 不一致"
                )

    return errors, warnings


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------


def _table_cell(value) -> str:
    return str(value).replace("|", "\\|").replace("\r\n", "<br>").replace("\n", "<br>")


def render_application(app: dict, schema: dict | None = None) -> str:
    schema = schema or load_schema()
    props = schema["properties"]
    form = schema["x-form"]
    labels = {
        key: prop["x-form"]["label"]
        for key, prop in props.items()
        if isinstance(prop, dict) and "x-form" in prop
    }
    lines: list[str] = []

    lines.append(f"## {labels['title']}：{app['title']}")
    for key in form["field_order"][1:]:
        value = app.get(key)
        meta = props.get(key, {}).get("x-form", {})
        if isinstance(value, list) and meta.get("kind") == "multiline":
            lines.append(f"- {labels[key]}：")
            for item in value:
                lines.append(f"  {item}")
            continue
        if value is None:
            text = ""
        elif isinstance(value, bool):
            text = "是" if value else "否"
        else:
            text = str(value)
        lines.append(f"- {labels[key]}：{text}")

    lines.append("")
    lines.append(form["section_headings"]["reason"])
    lines.append("")
    reason_necessity = app["reason_necessity"]
    reason_prop = props["reason_necessity"]
    reason_label = reason_prop["x-form"]["reason_label"]
    parts = [
        _strip_reason_part(str(reason_necessity[field]))
        for field in reason_prop["x-form"]["parts"]
    ]
    lines.append(f"【{reason_label}】：{'；'.join(parts)}。")
    lines.append("")
    level = reason_necessity["necessity_level"]
    necessity_prop = reason_prop["properties"]["necessity_level"]
    necessity_label = necessity_prop["x-form"]["label"]
    option = necessity_prop["x-form"]["options"][level]
    lines.append(f"【{necessity_label}】：{level}：{option}")
    lines.append("")

    response = app["incompatibility_response"]
    mode = response["mode"]
    lines.append(form["response_headings"][mode])
    lines.append("")
    response_labels = form["response_labels"]
    if mode == "breaking_justification":
        detail_fields = (
            "why_must_change",
            "impact_if_unchanged",
            "developer_benefit",
        )
    else:
        detail_fields = ("clarification",)
    for number, point in enumerate(response["points"], 1):
        lines.append(
            f"#### {number}. 不兼容点：{str(point['incompatibility_point']).strip()}"
        )
        lines.append("")
        detail = point["response"]
        for field in detail_fields:
            lines.append(f"**{response_labels[field]}**")
            lines.append("")
            lines.append(str(detail[field]).strip())
            lines.append("")

    lines.append(form["section_headings"]["adaptation"])
    lines.append("")
    guide = app["adaptation_guide"]
    adaptation_labels = form["adaptation_labels"]

    lines.append(f"**{adaptation_labels['affected_scenarios']}**")
    lines.append("")
    for scenario in guide["affected_scenarios"]:
        lines.append(f"- {scenario}")
    lines.append("")

    lines.append(f"**{adaptation_labels['examples']}**")
    lines.append("")
    for example in guide["examples"]:
        code = str(example["code"]).rstrip("\n")
        longest_run = max(
            (len(run) for run in re.findall(r"`+", code)), default=0
        )
        fence = "`" * max(3, longest_run + 1)
        lines.append(f"#### {example['title']}")
        lines.append("")
        lines.append(f"{fence}{example['language']}")
        lines.append(code)
        lines.append(fence)
        if example.get("note"):
            lines.append("")
            lines.append(str(example["note"]))
        lines.append("")

    lines.append(f"**{adaptation_labels['behavior_changes']}**")
    lines.append("")
    lines.append("| 场景 | 阶段 | 变更前 | 变更后 |")
    lines.append("|---|---|---|---|")
    for change in guide["behavior_changes"]:
        cells = [
            _table_cell(change[key])
            for key in ("scenario", "phase", "before", "after")
        ]
        lines.append("| " + " | ".join(cells) + " |")
    lines.append("")

    lines.append(f"**{adaptation_labels['guidance']}**")
    lines.append("")
    for item in guide["guidance"]:
        lines.append(f"- {item}")
    lines.append("")

    verification = guide.get("verification") or []
    if verification:
        lines.append(f"**{adaptation_labels['verification']}**")
        lines.append("")
        for item in verification:
            lines.append(f"- {item}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def _read_json(path: str):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise UsageError(f"文件不存在: {path}") from exc
    except json.JSONDecodeError as exc:
        raise UsageError(f"JSON 解析失败 {path}: {exc}") from exc


def _write_text(path: str, text: str):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")


WORKSPACE_DOT_DIRS = (".local", ".agents", ".agent")


def resolve_workspace_output_dir(target: dict, workspace=None) -> Path:
    """Return <workspace>/<dot-dir>/cangjie-bcr/<issueN|prN>, creating dirs as needed.

    dot-dir search order: .local, .agents, .agent; if none exists, create .local.
    """
    workspace_path = Path(workspace).resolve() if workspace else Path.cwd().resolve()
    dot_dir = None
    for name in WORKSPACE_DOT_DIRS:
        candidate = workspace_path / name
        if candidate.is_dir():
            dot_dir = candidate
            break
        # 已存在但不是目录（普通文件、悬空链接等）：视为不可用，继续查找下一项
    if dot_dir is None:
        dot_dir = workspace_path / ".local"
        if dot_dir.exists() and not dot_dir.is_dir():
            raise UsageError(
                f"工作区产物目录不可用：{dot_dir} 已存在但不是目录；"
                "请移走该文件，或改用 --workspace 指定其他工作区"
            )
        dot_dir.mkdir(parents=True, exist_ok=True)
    slot = f"{target['kind']}{target['number']}"
    out_dir = dot_dir / "cangjie-bcr" / slot
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir


def cmd_workdir(args) -> int:
    target = _target_from_args(args)
    out_dir = resolve_workspace_output_dir(target, args.workspace)
    sys.stdout.write(str(out_dir) + "\n")
    return 0


def _target_from_args(args) -> dict:
    if args.url:
        return parse_target(args.url)
    if not (args.repo and args.number and args.kind):
        raise UsageError("需要 --url，或同时提供 --repo、--number、--kind")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", args.repo.strip()):
        raise UsageError(f"--repo 必须是 owner/repo，当前为 {args.repo!r}")
    if args.number < 1:
        raise UsageError("--number 必须为正整数")
    repo = args.repo.strip()
    return {
        "url": canonical_url(repo, args.kind, args.number),
        "input_url": f"{repo}#{args.number}",
        "kind": args.kind,
        "repo": repo,
        "number": args.number,
    }


def cmd_collect(args) -> int:
    target = _target_from_args(args)
    evidence = collect(target)
    text = json.dumps(evidence, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        _write_text(args.out, text)
        print(f"[cangjie-bcr] evidence -> {args.out}", file=sys.stderr)
    else:
        sys.stdout.write(text)
    for warning in evidence["warnings"]:
        print(f"[warn] {warning}", file=sys.stderr)
    for warning in evidence["compatibility_conclusion"]["warnings"]:
        print(f"[warn] {warning}", file=sys.stderr)
    if not evidence["pr_family"] or not evidence["compatibility_conclusion"]["found"]:
        print(
            "[cangjie-bcr] 证据不完整：缺少关联 PR 或带标记的候选结论评论；不要编造，先向用户说明缺失项",
            file=sys.stderr,
        )
        return 4
    return 0


def cmd_validate(args) -> int:
    app = _read_json(args.application)
    evidence = _read_json(args.evidence) if args.evidence is not None else _UNSET
    errors, warnings = validate_application(app, evidence)
    effective_failed = bool(errors) or (args.strict and bool(warnings))
    if args.json:
        sys.stdout.write(
            json.dumps(
                {"ok": not effective_failed, "errors": errors, "warnings": warnings},
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        )
    else:
        for message in warnings:
            print(f"[WARN] {message}")
        for message in errors:
            print(f"[ERROR] {message}")
        if errors:
            print(f"校验失败：{len(errors)} 个错误，{len(warnings)} 个警告")
        elif args.strict and warnings:
            print(f"校验失败（--strict）：0 个错误，{len(warnings)} 个警告")
        else:
            print(f"校验通过：0 个错误，{len(warnings)} 个警告")
    return 3 if effective_failed else 0


def cmd_render(args) -> int:
    app = _read_json(args.application)
    evidence = _read_json(args.evidence) if args.evidence is not None else _UNSET
    errors, warnings = validate_application(app, evidence)
    if errors:
        for message in errors:
            print(f"[ERROR] {message}", file=sys.stderr)
        print(f"校验失败：{len(errors)} 个错误，未生成申请表", file=sys.stderr)
        return 3
    for message in warnings:
        print(f"[WARN] {message}", file=sys.stderr)
    markdown = render_application(app)
    if args.out:
        _write_text(args.out, markdown)
        print(f"[cangjie-bcr] 申请表 -> {args.out}", file=sys.stderr)
    else:
        sys.stdout.write(markdown)
    return 0


def cmd_self_test(_args) -> int:
    sys.path.insert(0, str(HERE))
    import test_bcr  # noqa: PLC0415

    return test_bcr.main()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bcr",
        description="GitCode 不兼容变更申请：collect / validate / render",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    collect_parser = sub.add_parser("collect", help="收集 issue、PR 族、diff 与兼容性结论候选评论（保留原文）")
    collect_parser.add_argument("--url", help="GitCode issue 或 PR 链接")
    collect_parser.add_argument("--repo", help="owner/repo（与 --number/--kind 同用）")
    collect_parser.add_argument("--number", type=int, help="issue/PR 编号")
    collect_parser.add_argument("--kind", choices=["issue", "pr"], help="输入类型")
    collect_parser.add_argument("--out", help="输出 evidence.json 路径（默认 stdout）")
    collect_parser.set_defaults(func=cmd_collect)

    validate_parser = sub.add_parser("validate", help="按 schema 与证据校验 application.json")
    validate_parser.add_argument("application", help="application.json")
    validate_parser.add_argument("--evidence", help="evidence.json（用于核对候选评论、分支一致性与逐字摘录）")
    validate_parser.add_argument("--strict", action="store_true", help="warning 也视为失败")
    validate_parser.add_argument("--json", action="store_true", help="输出 JSON 结果")
    validate_parser.set_defaults(func=cmd_validate)

    render_parser = sub.add_parser("render", help="校验并渲染 Markdown 申请表")
    render_parser.add_argument("application", help="application.json")
    render_parser.add_argument("--evidence", help="evidence.json（用于核对候选评论、分支一致性与逐字摘录）")
    render_parser.add_argument("--out", help="输出 Markdown 路径（默认 stdout）")
    render_parser.set_defaults(func=cmd_render)

    workdir_parser = sub.add_parser(
        "workdir", help="创建并输出工作区内本 skill 的产物目录 <dot-dir>/cangjie-bcr/<issueN|prN>"
    )
    workdir_parser.add_argument("--url", help="GitCode issue 或 PR 链接")
    workdir_parser.add_argument("--repo", help="owner/repo（与 --number/--kind 同用）")
    workdir_parser.add_argument("--number", type=int, help="issue/PR 编号")
    workdir_parser.add_argument("--kind", choices=["issue", "pr"], help="输入类型")
    workdir_parser.add_argument(
        "--workspace", help="工作区根目录（默认当前目录）"
    )
    workdir_parser.set_defaults(func=cmd_workdir)

    self_test_parser = sub.add_parser("self-test", help="运行离线契约测试")
    self_test_parser.set_defaults(func=cmd_self_test)

    return parser


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except UsageError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2
    except GitcodeError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1
    except IncompleteEvidenceError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 4
    except BcrError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())