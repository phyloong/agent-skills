#!/usr/bin/env python3
"""Offline contract tests for cangjie-bcr (no network, no token).

Run after touching bcr.py, the schemas or the example:
    ../run.sh self-test
    ..\\run.cmd self-test
"""

from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bcr  # noqa: E402

SKILL_DIR = Path(__file__).resolve().parent.parent
EXAMPLE_APP = SKILL_DIR / "references" / "example-application.json"

FAILED: list[str] = []


def check(name: str, got, want):
    if got != want:
        FAILED.append(f"{name}: got {got!r}, want {want!r}")
        print(f"  FAIL {name}: got={got!r} want={want!r}")
    else:
        print(f"  ok   {name}")


def check_true(name: str, cond: bool, detail: str = ""):
    if not cond:
        FAILED.append(f"{name}: {detail}")
        print(f"  FAIL {name} {detail}")
    else:
        print(f"  ok   {name}")


def section(title: str):
    print(f"\n== {title}")


SAMPLE_CONCLUSION = """【兼容性检查】不兼容（未通过）

同 Issue 关联 PR 共享此结论。
依据：Cangjie/cangjie_compiler#2673
原因：1. 含非零长度浮点数组的 `@C struct` 可改用浮点寄存器按值传递和返回。以仅含 `VArray<Float64, $2>` 的结构体为例，旧版映射为 `[2 x i64]`，实测 sum=1.5；新版改用 `d0`、`d1`。
2. 零长度数组可让既有 HFA 退回通用寄存器。含两个 `Float64` 字段与末尾 `VArray<Float64, $0>` 的 16 字节结构体，旧版使用 `d0`、`d1`，新版改用 `[2 x i64]` 和 `x0`、`x1`。

1. An `@C struct` containing a nonempty floating-point array can move to FP registers. Old code used `[2 x i64]`; new code uses `d0` and `d1`.
2. A zero-length array can move an existing HFA to general-purpose registers. It now uses `[2 x i64]` in `x0` and `x1`.
申请破坏性变更：https://dx.example.com/submit
"""


def test_parse_target():
    section("parse_target")
    cases = [
        ("https://gitcode.com/Cangjie/cangjie_compiler/pull/2673", "pr", "Cangjie/cangjie_compiler", 2673),
        ("https://gitcode.com/Cangjie/cangjie_test/merge_requests/3048/", "pr", "Cangjie/cangjie_test", 3048),
        ("https://gitcode.com/Cangjie/cangjie_compiler/issues/1483?foo=1#note", "issue", "Cangjie/cangjie_compiler", 1483),
        ("Cangjie/cangjie_compiler/issues/1483", "issue", "Cangjie/cangjie_compiler", 1483),
    ]
    for url, kind, repo, number in cases:
        target = bcr.parse_target(url)
        check(f"parse {url} kind", target["kind"], kind)
        check(f"parse {url} repo", target["repo"], repo)
        check(f"parse {url} number", target["number"], number)
    try:
        bcr.parse_target("https://example.com/not-a-gitcode-link")
    except bcr.UsageError:
        print("  ok   invalid target raises UsageError")
    else:
        check_true("invalid target raises UsageError", False, "no exception")


def test_conclusion_candidates():
    section("conclusion candidate collection (mechanical metadata only)")

    def comment(cid, created_at, body, author="bot"):
        return {
            "id": cid,
            "author": author,
            "created_at": created_at,
            "body": body,
        }

    markers = [
        "【兼容性结论】兼容（通过）\n",
        "【兼容性检查】不兼容（未通过）\n",
        "兼容性结论：兼容（通过）\n",
    ]
    family = [
        {
            "url": "https://gitcode.com/o/a/merge_requests/1",
            "comments": [
                comment(1, "2026-12-01T10:00:00+08:00", markers[0]),
                comment(2, "2026-12-01T11:00:00+08:00", "普通评论，不含标记"),
                comment(3, "2026-12-01T12:00:00+08:00", markers[1]),
                comment(4, "2026-12-01T13:00:00+08:00", markers[2]),
            ],
        }
    ]
    result = bcr.collect_conclusion_candidates(family)
    check("found", result["found"], True)
    check("three marker candidates", len(result["candidates"]), 3)
    check(
        "candidate ids",
        [c["comment_id"] for c in result["candidates"]],
        [1, 3, 4],
    )
    check("latest is newest", result["latest_candidate"]["comment_id"], 4)
    check_true(
        "multi candidate warning",
        any("多条候选" in w and "最新为准" in w for w in result["warnings"]),
        str(result["warnings"]),
    )

    shared_body = (
        "【兼容性结论】不兼容（未通过）\n\n"
        "同 Issue 关联 PR 共享此结论。\n"
        "原因：1. A。\n"
    )
    plain_body = "【兼容性检查】兼容（通过）\n\n原因：1. B。\n"
    raw = bcr.collect_conclusion_candidates(
        [
            {
                "url": "https://gitcode.com/o/a/merge_requests/1",
                "comments": [
                    {
                        "id": 10,
                        "author": "alice",
                        "created_at": "2026-12-01T10:00:00+08:00",
                        "body": shared_body,
                    },
                    {
                        "id": 11,
                        "author": "bob",
                        "created_at": "2026-12-01T11:00:00+08:00",
                        "body": plain_body,
                    },
                ],
            }
        ]
    )
    first, second = raw["candidates"]
    check("raw body preserved", first["body"], shared_body)
    check(
        "candidate metadata",
        (
            first["comment_id"],
            first["pr_url"],
            first["author"],
            first["created_at"],
            first["shared_across_family"],
        ),
        (
            10,
            "https://gitcode.com/o/a/merge_requests/1",
            "alice",
            "2026-12-01T10:00:00+08:00",
            True,
        ),
    )
    check("plain shared false", second["shared_across_family"], False)
    check(
        "candidate fields exact",
        sorted(first.keys()),
        sorted(
            [
                "comment_id",
                "pr_url",
                "author",
                "created_at",
                "body",
                "shared_across_family",
            ]
        ),
    )

    cross = bcr.collect_conclusion_candidates(
        [
            {
                "url": "https://gitcode.com/o/b/merge_requests/2",
                "comments": [
                    comment(20, "2026-12-02T10:00:00+08:00", "【兼容性结论】兼容"),
                ],
            },
            {
                "url": "https://gitcode.com/o/a/merge_requests/1",
                "comments": [
                    comment(10, "2026-12-02T10:00:00+08:00", "【兼容性结论】不兼容"),
                    comment(5, "2026-12-01T10:00:00+08:00", "【兼容性检查】兼容"),
                ],
            },
        ]
    )
    check(
        "cross-PR sorted ids",
        [c["comment_id"] for c in cross["candidates"]],
        [5, 10, 20],
    )
    check("cross-PR latest id", cross["latest_candidate"]["comment_id"], 20)
    latest_snapshot = dict(cross["latest_candidate"])
    cross["candidates"][-1]["comment_id"] = 999
    cross["candidates"][-1]["body"] = "【兼容性结论】篡改"
    check(
        "latest_candidate unaffected by mutating candidate",
        cross["latest_candidate"],
        latest_snapshot,
    )
    check_true(
        "latest_candidate is independent dict",
        cross["latest_candidate"] is not cross["candidates"][-1],
        str(cross["latest_candidate"]),
    )

    tie = bcr.collect_conclusion_candidates(
        [
            {
                "url": "https://gitcode.com/o/z/merge_requests/9",
                "comments": [
                    comment(30, "2026-12-03T10:00:00+08:00", "【兼容性结论】兼容"),
                ],
            },
            {
                "url": "https://gitcode.com/o/a/merge_requests/1",
                "comments": [
                    comment(30, "2026-12-03T10:00:00+08:00", "【兼容性结论】不兼容"),
                ],
            },
        ]
    )
    check(
        "same time comment_id then pr_url deterministic",
        [c["pr_url"] for c in tie["candidates"]],
        [
            "https://gitcode.com/o/a/merge_requests/1",
            "https://gitcode.com/o/z/merge_requests/9",
        ],
    )

    for marker in markers:
        single = bcr.collect_conclusion_candidates(
            [
                {
                    "url": "https://gitcode.com/o/a/merge_requests/8",
                    "comments": [comment(9, "2026-12-04T10:00:00+08:00", marker)],
                }
            ]
        )
        check(f"single marker detected: {marker.splitlines()[0]}", len(single["candidates"]), 1)

    missing_meta = bcr.collect_conclusion_candidates(
        [
            {
                "url": "https://gitcode.com/o/a/merge_requests/7",
                "comments": [
                    {"author": "bot", "body": "【兼容性结论】兼容"},
                    {"id": 42, "author": "bot", "body": "【兼容性检查】不兼容"},
                ],
            }
        ]
    )
    check("missing id/created_at candidate found", missing_meta["found"], True)
    missing_meta_candidates = missing_meta["candidates"]
    check("missing id defaults to None", missing_meta_candidates[0]["comment_id"], None)
    check(
        "missing created_at defaults to empty string",
        missing_meta_candidates[0]["created_at"],
        "",
    )
    check(
        "missing time still deterministic",
        [c["comment_id"] for c in missing_meta_candidates],
        [None, 42],
    )

    same_time_ids = bcr.collect_conclusion_candidates(
        [
            {
                "url": "https://gitcode.com/o/a/merge_requests/1",
                "comments": [
                    comment(10, "2026-12-05T10:00:00+08:00", "【兼容性结论】兼容"),
                    comment(2, "2026-12-05T10:00:00+08:00", "【兼容性检查】不兼容"),
                ],
            }
        ]
    )
    check(
        "same time sorts by comment_id",
        [c["comment_id"] for c in same_time_ids["candidates"]],
        [2, 10],
    )

    evidence_schema = json.loads(bcr.EVIDENCE_SCHEMA.read_text(encoding="utf-8"))
    candidate_schema = {
        "$defs": evidence_schema["$defs"],
        "$ref": "#/$defs/conclusion_candidate",
    }
    candidate_errors = []
    for candidate in (
        result["candidates"]
        + raw["candidates"]
        + cross["candidates"]
        + tie["candidates"]
        + missing_meta_candidates
        + same_time_ids["candidates"]
    ):
        candidate_errors.extend(bcr.schema_errors(candidate, candidate_schema))
    check("candidate schema accepts collected shapes", candidate_errors, [])

    none = bcr.collect_conclusion_candidates(
        [
            {
                "url": "https://gitcode.com/o/a/merge_requests/1",
                "comments": [comment(1, "2026-12-01T10:00:00+08:00", "普通评论")],
            }
        ]
    )
    check("none found", none["found"], False)
    check("none candidates", none["candidates"], [])
    check("none latest", none["latest_candidate"], None)
    check_true(
        "none warning",
        any("未找到" in w and "兼容性结论" in w for w in none["warnings"]),
        str(none["warnings"]),
    )


class FakeRunner:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def __call__(self, args):
        self.calls.append(list(args))
        key = " ".join(args)
        if key in self.responses:
            return self.responses[key]
        return 1, "", f"unexpected gitcode call: {key}"


def _json(value):
    return 0, json.dumps(value, ensure_ascii=False), ""


def _pr_json(number, repo, title, body="", comments=None):
    return {
        "pull_request": {
            "number": number,
            "title": title,
            "body": body,
            "state": "open",
            "html_url": f"https://gitcode.com/{repo}/merge_requests/{number}",
            "user": {"login": "dev"},
            "created_at": "2026-12-25T16:46:24+08:00",
            "updated_at": "2026-12-28T15:11:08+08:00",
            "head": {"ref": "fix", "sha": "abc"},
            "base": {"ref": "main", "sha": "def"},
            "commits": 1,
            "additions": 10,
            "deletions": 1,
            "changed_files": 1,
            "labels": [{"name": "bug"}],
        },
        "comments": comments or [],
    }


def _issue_json(number, repo, title, body="", comments=None):
    return {
        "issue": {
            "number": number,
            "title": title,
            "body": body,
            "state": "open",
            "html_url": f"https://gitcode.com/{repo}/issues/{number}",
            "user": {"login": "tester"},
            "created_at": "2026-12-10T09:39:26+08:00",
            "updated_at": "2026-12-11T16:50:24+08:00",
            "labels": [{"name": "bug"}],
        },
        "comments": comments or [],
    }


def _compat_comment(cid, created_at):
    return {
        "id": cid,
        "body": SAMPLE_CONCLUSION,
        "user": {"login": "phyloong"},
        "created_at": created_at,
        "comment_type": "pr_comment",
        "resolved": False,
        "diff_file": "",
        "diff_position": None,
        "reply": None,
    }


def _responses_for_pr_family():
    compat = _compat_comment(214517400, "2026-12-28T15:11:08+08:00")
    return {
        "api repos/Cangjie/cangjie_compiler/pulls/2673/issues": _json(
            [
                {
                    "number": "1483",
                    "html_url": "https://gitcode.com/Cangjie/cangjie_compiler/issues/1483",
                    "title": "bug",
                }
            ]
        ),
        "pr view 2673 -R Cangjie/cangjie_compiler --comments --json": _json(
            _pr_json(
                2673,
                "Cangjie/cangjie_compiler",
                "fix(codegen): classify varray members in aarch64 hfas",
                "## 关联的issue\nhttps://gitcode.com/Cangjie/cangjie_compiler/issues/1483",
                [],
            )
        ),
        "pr view 3048 -R Cangjie/cangjie_test --comments --json": _json(
            _pr_json(
                3048,
                "Cangjie/cangjie_test",
                "test(cffi): cover aarch64 hfas containing varrays",
                "配套修复：https://gitcode.com/Cangjie/cangjie_compiler/merge_requests/2673",
                [compat],
            )
        ),
        "issue view 1483 -R Cangjie/cangjie_compiler --comments --json": _json(
            _issue_json(1483, "Cangjie/cangjie_compiler", "[Bug]: aarch64 HFA", "issue body")
        ),
        "issue prs 1483 -R Cangjie/cangjie_compiler --json": _json(
            [
                {
                    "number": 2673,
                    "html_url": "https://gitcode.com/Cangjie/cangjie_compiler/merge_requests/2673",
                },
                {
                    "number": 3048,
                    "html_url": "https://gitcode.com/Cangjie/cangjie_test/merge_requests/3048",
                },
            ]
        ),
        "pr diff 2673 -R Cangjie/cangjie_compiler": (0, "PR #2673 diff\n+ IsHomogeneousAggregate", ""),
        "pr diff 3048 -R Cangjie/cangjie_test": (0, "PR #3048 diff\n+ foreign011.cj", ""),
    }


def test_collect_pr_input():
    section("collect from PR input (cross-repo family)")
    runner = FakeRunner(_responses_for_pr_family())
    target = bcr.parse_target("https://gitcode.com/Cangjie/cangjie_compiler/pull/2673")
    evidence = bcr.collect(target, runner=runner)
    check("input kind", evidence["input"]["kind"], "pr")
    check("issue number", evidence["issue"]["number"], 1483)
    check("family size", len(evidence["pr_family"]), 2)
    check("family repos", [p["repo"] for p in evidence["pr_family"]], ["Cangjie/cangjie_compiler", "Cangjie/cangjie_test"])
    check("family numbers", [p["number"] for p in evidence["pr_family"]], [2673, 3048])
    check("diff collected", "IsHomogeneousAggregate" in evidence["pr_family"][0]["diff"], True)
    conclusion = evidence["compatibility_conclusion"]
    check("conclusion found", conclusion["found"], True)
    check("conclusion candidate count", len(conclusion["candidates"]), 1)
    latest = conclusion["latest_candidate"]
    check("latest comment_id", latest["comment_id"], 214517400)
    check(
        "latest pr_url",
        latest["pr_url"],
        "https://gitcode.com/Cangjie/cangjie_test/merge_requests/3048",
    )
    check("latest author", latest["author"], "phyloong")
    check("latest created_at", latest["created_at"], "2026-12-28T15:11:08+08:00")
    check("latest body", latest["body"], SAMPLE_CONCLUSION)
    check("latest shared", latest["shared_across_family"], True)
    check("latest matches last candidate", latest, conclusion["candidates"][-1])
    check("conclusion warnings", conclusion["warnings"], [])
    check("warnings empty", evidence["warnings"], [])
    evidence_schema = json.loads(bcr.EVIDENCE_SCHEMA.read_text(encoding="utf-8"))
    check("evidence matches schema", bcr.schema_errors(evidence, evidence_schema), [])


def test_collect_issue_input():
    section("collect from issue input")
    responses = _responses_for_pr_family()
    runner = FakeRunner(responses)
    target = bcr.parse_target("https://gitcode.com/Cangjie/cangjie_compiler/issues/1483")
    evidence = bcr.collect(target, runner=runner)
    check("issue kind", evidence["input"]["kind"], "issue")
    check("family size", len(evidence["pr_family"]), 2)
    check_true(
        "did not call pulls/issues for issue input",
        not any("pulls/2673/issues" in " ".join(call) for call in runner.calls),
    )
    conclusion = evidence["compatibility_conclusion"]
    check("conclusion found", conclusion["found"], True)
    check("conclusion candidate count", len(conclusion["candidates"]), 1)
    latest = conclusion["latest_candidate"]
    check("latest comment_id", latest["comment_id"], 214517400)
    check(
        "latest pr_url",
        latest["pr_url"],
        "https://gitcode.com/Cangjie/cangjie_test/merge_requests/3048",
    )
    check("latest author", latest["author"], "phyloong")
    check("latest created_at", latest["created_at"], "2026-12-28T15:11:08+08:00")
    check("latest body", latest["body"], SAMPLE_CONCLUSION)


def test_collect_fallback_body():
    section("collect falls back to PR body for linked issue")
    responses = _responses_for_pr_family()
    responses["api repos/Cangjie/cangjie_compiler/pulls/2673/issues"] = _json([])
    runner = FakeRunner(responses)
    target = bcr.parse_target("https://gitcode.com/Cangjie/cangjie_compiler/pull/2673")
    evidence = bcr.collect(target, runner=runner)
    check("fallback issue number", evidence["issue"]["number"], 1483)
    check_true("fallback warning recorded", any("回退解析" in w for w in evidence["warnings"]))


def test_collect_missing_conclusion():
    section("collect without compatibility conclusion")
    responses = _responses_for_pr_family()
    responses["pr view 2673 -R Cangjie/cangjie_compiler --comments --json"] = _json(
        _pr_json(2673, "Cangjie/cangjie_compiler", "fix", "issue link", [])
    )
    responses["pr view 3048 -R Cangjie/cangjie_test --comments --json"] = _json(
        _pr_json(3048, "Cangjie/cangjie_test", "test", "配套修复", [])
    )
    runner = FakeRunner(responses)
    target = bcr.parse_target("https://gitcode.com/Cangjie/cangjie_compiler/issues/1483")
    evidence = bcr.collect(target, runner=runner)
    conclusion = evidence["compatibility_conclusion"]
    check("found false", conclusion["found"], False)
    check("candidates empty", conclusion["candidates"], [])
    check("latest_candidate none", conclusion["latest_candidate"], None)
    check_true("warns missing", any("未找到" in w for w in conclusion["warnings"]))
    evidence_schema = json.loads(bcr.EVIDENCE_SCHEMA.read_text(encoding="utf-8"))
    check("missing-conclusion evidence matches schema", bcr.schema_errors(evidence, evidence_schema), [])


def _load_example():
    return json.loads(EXAMPLE_APP.read_text(encoding="utf-8"))


def _example_evidence():
    candidate = {
        "comment_id": 214517400,
        "pr_url": "https://gitcode.com/Cangjie/cangjie_test/merge_requests/3048",
        "author": "phyloong",
        "created_at": "2026-12-28T15:11:08+08:00",
        "body": SAMPLE_CONCLUSION,
        "shared_across_family": True,
    }
    issue_url = "https://gitcode.com/Cangjie/cangjie_compiler/issues/1483"
    return {
        "schema_version": "1.0",
        "input": {
            "url": "https://gitcode.com/Cangjie/cangjie_compiler/pull/2673",
            "kind": "pr",
            "repo": "Cangjie/cangjie_compiler",
            "number": 2673,
        },
        "issue": {
            "url": issue_url,
            "repo": "Cangjie/cangjie_compiler",
            "number": 1483,
            "title": "issue",
            "body": "issue body",
            "state": "open",
            "author": "tester",
            "created_at": "2026-12-10T09:39:26+08:00",
            "updated_at": "2026-12-11T16:50:24+08:00",
            "labels": [],
            "comments": [],
        },
        "linked_issues": [
            {
                "url": issue_url,
                "repo": "Cangjie/cangjie_compiler",
                "number": 1483,
            }
        ],
        "pr_family": [],
        "compatibility_conclusion": {
            "found": True,
            "candidates": [candidate],
            "latest_candidate": dict(candidate),
            "warnings": [],
        },
        "warnings": [],
    }


def test_validate_and_render_example():
    section("validate/render shipped example")
    schema = bcr.load_schema()
    app = _load_example()
    errors, warnings = bcr.validate_application(app, schema=schema)
    check("example errors", errors, [])
    check_true("example has open questions warning", any("待确认" in w for w in warnings))
    check("example change_type", app["change_type"], "SDK变更")
    check("example change_type_detail", app["change_type_detail"], "SDK中编译工具变更")
    check(
        "example change_type_basis",
        app["analysis"].get("change_type_basis"),
        "实现缺陷修正",
    )
    check_true(
        "example open_questions has change_type boundary item",
        any(
            "变更类型" in q and "SDK变更" in q and "语言规则变更" in q
            for q in app["analysis"].get("open_questions", [])
        ),
        str(app["analysis"].get("open_questions")),
    )

    rendered = bcr.render_application(app, schema)
    reference = (SKILL_DIR / "references" / "example.md").read_bytes()
    check_true(
        "rendered example matches references/example.md",
        rendered.encode("utf-8") == reference,
    )
    check_true("renders title heading", rendered.startswith("## 变更标题："))
    check_true("renders change type", "- 变更类型：" in rendered)
    check_true(
        "renders related PRs as multiline field",
        "- 关联 PR：\n"
        "  https://gitcode.com/Cangjie/cangjie_compiler/merge_requests/2673\n"
        "  https://gitcode.com/Cangjie/cangjie_test/merge_requests/3048\n" in rendered,
        rendered[:900],
    )
    check_true("renders empty project", "- 归属项目：\n" in rendered)
    check_true("renders breaking heading", "【该变更被检测为不兼容，请解释必须变更的理由，不变更会有什么影响？变更了对开发者带来的收益是什么？】：" in rendered)
    check_true("omits compatible heading", "【为什么认为是兼容的？】" not in rendered)
    check_true("renders selected necessity only", "2：1年内发布接口，极少量应用依赖，当前修改影响小" in rendered)
    check_true("omits other necessity options", "0：安全隐私类、合规类、或严重舆情" not in rendered and "3：1年以上发布接口，但暂无舆情反馈" not in rendered)
    check_true("renders adaptation heading", "### 适配指导" in rendered)
    check_true("renders code fence", "```cangjie" in rendered and "```c" in rendered)
    check_true("renders behavior table", "| 场景 | 阶段 | 变更前 | 变更后 |" in rendered)
    check_true("renders two points", "1. 不兼容点：" in rendered and "2. 不兼容点：" in rendered)
    expected_reason = (
        "【变更原因】：在 aarch64 Linux 和 macOS arm64 上，通过 C FFI 按值传递或返回含浮点 VArray 或零长度数组字段的 @C struct 时，"
        "仓颉侧与 C 侧调用约定不一致；受影响场景会持续产生错误结果，无法与 Clang/GCC 编译的 C 代码正确互操作。"
    )
    check_true("renders structured reason line", expected_reason in rendered, rendered)
    check_true(
        "example reason within 150 chars",
        len(app["reason_necessity"]["problem"]) + len(app["reason_necessity"]["impact_if_unchanged"]) <= 150,
    )
    check_true(
        "example source/context not rendered",
        "PR #3048 hfa_varray.cj" not in rendered
        and "cjc --target aarch64-linux-gnu（默认包 default）" not in rendered,
    )
    check_true(
        "example behavior_summary marks unverified platform",
        "macOS arm64" in app["analysis"]["behavior_summary"]
        and "尚未单独运行验证" in app["analysis"]["behavior_summary"],
    )
    check_true(
        "example omits internal C++ helper name in adaptation_guide",
        "UnwrapNonZeroArrays" not in rendered.split("### 适配指导", 1)[1],
    )
    check_true(
        "example has no reason_necessity length/format warning",
        not any("reason_necessity" in w for w in warnings),
        str(warnings),
    )
    check_true(
        "example has no record package mismatch warning",
        not any("包前缀" in w for w in warnings),
        str(warnings),
    )
    check_true("reason omits discovery activity", "数组审计组" not in rendered and "issue #1483" not in rendered)
    check_true(
        "renders breaking response sections",
        "#### 1. 不兼容点：" in rendered
        and "**必须变更的理由**" in rendered
        and "**不变更会有什么影响**" in rendered
        and "**变更了对开发者的收益**" in rendered,
    )
    check_true("renders one-line incompatibility point", "#### 1. 不兼容点：aarch64 上含非零长度浮点数组的" in rendered)
    check_true("omits necessity_rationale", "暂按 2 类填写" not in rendered, rendered)

    # Compatible branch rendering.
    compatible = copy.deepcopy(app)
    compatible["is_compatible"] = "兼容变更"
    compatible["incompatibility_response"]["mode"] = "compatible_clarification"
    for point in compatible["incompatibility_response"]["points"]:
        point["response"] = {"clarification": "该点属于误报：仅内部 ABI 细节，不涉及公开接口语义。"}
    errors, _warnings = bcr.validate_application(compatible, schema=schema)
    check("compatible branch validates", errors, [])
    rendered_compatible = bcr.render_application(compatible, schema)
    check_true("compatible heading rendered", "【为什么认为是兼容的？】：" in rendered_compatible)
    check_true("breaking heading omitted", "【该变更被检测为不兼容" not in rendered_compatible)
    check_true("renders compatible enum", "- 是否兼容变更：兼容变更" in rendered_compatible)
    check_true(
        "renders compatible point and clarification section",
        "#### 1. 不兼容点：" in rendered_compatible and "**澄清**" in rendered_compatible,
    )


def test_change_type_consistency_warnings():
    section("change_type cross-field consistency warnings")
    schema = bcr.load_schema()
    base = _load_example()

    spec_warn = "通常为编译器/工具实现问题；若语言规范未变，应改用 SDK变更 + SDK中编译工具变更"
    sdk_warn = "若语言规范本身已修订，应改用 语言规则变更（工具链实施取 工具链行为变更）"

    lang_bug = copy.deepcopy(base)
    lang_bug["change_type"] = "语言规则变更"
    lang_bug["change_type_detail"] = "工具链行为变更"
    lang_bug["reason_category"] = "实现缺陷bug"
    lang_bug["analysis"].pop("change_type_basis", None)
    errors, warnings = bcr.validate_application(lang_bug, schema=schema)
    check("language-rule + implementation bug validates", errors, [])
    check_true(
        "language-rule + implementation bug warns",
        any(spec_warn in w for w in warnings),
        str(warnings),
    )

    lang_basis = copy.deepcopy(base)
    lang_basis["change_type"] = "语言规则变更"
    lang_basis["change_type_detail"] = "工具链行为变更"
    lang_basis["reason_category"] = "语言规则变化"
    lang_basis["analysis"]["change_type_basis"] = "实现缺陷修正"
    errors, warnings = bcr.validate_application(lang_basis, schema=schema)
    check("language-rule + impl-fix basis validates", errors, [])
    check_true(
        "language-rule + impl-fix basis warns",
        any(spec_warn in w for w in warnings),
        str(warnings),
    )

    sdk_spec = copy.deepcopy(base)
    sdk_spec["change_type"] = "SDK变更"
    sdk_spec["change_type_detail"] = "SDK中编译工具变更"
    sdk_spec["analysis"]["change_type_basis"] = "规范修订"
    errors, warnings = bcr.validate_application(sdk_spec, schema=schema)
    check("sdk + spec-revision basis validates", errors, [])
    check_true(
        "sdk + spec-revision basis warns",
        any(sdk_warn in w for w in warnings),
        str(warnings),
    )

    sdk_fix = copy.deepcopy(base)
    sdk_fix["change_type"] = "SDK变更"
    sdk_fix["change_type_detail"] = "SDK中编译工具变更"
    sdk_fix["analysis"]["change_type_basis"] = "实现缺陷修正"
    errors, warnings = bcr.validate_application(sdk_fix, schema=schema)
    check("sdk + impl-fix basis validates", errors, [])
    check_true(
        "sdk + impl-fix basis does not warn on change_type",
        not any(spec_warn in w or sdk_warn in w for w in warnings),
        str(warnings),
    )


def test_validate_rejects_bad_input():
    section("validation rejects incomplete/invalid application")
    schema = bcr.load_schema()
    base = _load_example()

    bad_enum = copy.deepcopy(base)
    bad_enum["change_type"] = "不存在的类型"
    errors, _ = bcr.validate_application(bad_enum, schema=schema)
    check_true("invalid enum rejected", any("change_type" in e for e in errors))

    bad_mode = copy.deepcopy(base)
    bad_mode["is_compatible"] = "兼容变更"
    errors, _ = bcr.validate_application(bad_mode, schema=schema)
    check_true("mode mismatch rejected", any("mode" in e for e in errors))

    missing_benefit = copy.deepcopy(base)
    del missing_benefit["incompatibility_response"]["points"][0]["response"]["developer_benefit"]
    errors, _ = bcr.validate_application(missing_benefit, schema=schema)
    check_true("missing developer_benefit rejected", any("developer_benefit" in e for e in errors))

    multiline_point = copy.deepcopy(base)
    multiline_point["incompatibility_response"]["points"][0]["incompatibility_point"] = (
        "第一行不兼容点\n第二行细节"
    )
    errors, _ = bcr.validate_application(multiline_point, schema=schema)
    check_true(
        "multiline incompatibility_point rejected",
        any("incompatibility_point" in e and "一行" in e for e in errors),
        str(errors),
    )

    missing_code = copy.deepcopy(base)
    missing_code["adaptation_guide"]["examples"][0]["code"] = ""
    errors, _ = bcr.validate_application(missing_code, schema=schema)
    check_true("missing example code rejected", any("examples[1].code" in e for e in errors))

    evidence = _example_evidence()
    wrong_verdict = copy.deepcopy(base)
    wrong_verdict["is_compatible"] = "兼容变更"
    wrong_verdict["incompatibility_response"]["mode"] = "compatible_clarification"
    for point in wrong_verdict["incompatibility_response"]["points"]:
        point["response"] = {"clarification": "x"}
    errors, _ = bcr.validate_application(wrong_verdict, evidence=evidence, schema=schema)
    check_true("verdict mismatch rejected", any("is_compatible 必须为「不兼容变更」" in e for e in errors))


def test_related_prs_field():
    section("related_prs field contract")
    schema = bcr.load_schema()
    base = _load_example()

    missing = copy.deepcopy(base)
    del missing["related_prs"]
    errors, _ = bcr.validate_application(missing, schema=schema)
    check_true(
        "missing related_prs rejected",
        any("缺少必填字段: related_prs" in e for e in errors),
        str(errors),
    )

    empty = copy.deepcopy(base)
    empty["related_prs"] = []
    errors, _ = bcr.validate_application(empty, schema=schema)
    check_true(
        "empty related_prs rejected",
        any("related_prs" in e and "至少需要 1 个元素" in e for e in errors),
        str(errors),
    )

    for label, value, expected in (
        ("whitespace item", ["   "], "不能为空白"),
        ("multiline item", ["https://gitcode.com/o/r/merge_requests/1\nhttps://gitcode.com/o/r/merge_requests/2"], "单行"),
        ("padded item", [" https://gitcode.com/o/r/merge_requests/1 "], "首尾空白"),
        (
            "duplicate item",
            [
                "https://gitcode.com/o/r/merge_requests/1",
                "https://gitcode.com/o/r/merge_requests/1",
            ],
            "重复",
        ),
    ):
        app = copy.deepcopy(base)
        app["related_prs"] = value
        errors, _ = bcr.validate_application(app, schema=schema)
        check_true(
            f"related_prs rejects {label}",
            any("related_prs" in e and expected in e for e in errors),
            str(errors),
        )

    app = copy.deepcopy(base)
    app["related_prs"] = [
        "https://gitcode.com/o/a/merge_requests/1",
        "https://gitcode.com/o/b/merge_requests/2",
    ]
    rendered = bcr.render_application(app, schema)
    check_true(
        "related_prs renders one PR per line",
        "- 关联 PR：\n"
        "  https://gitcode.com/o/a/merge_requests/1\n"
        "  https://gitcode.com/o/b/merge_requests/2\n" in rendered,
        rendered[:900],
    )


def test_reason_necessity_contract():
    section("reason_necessity structure, semantics and rendering")
    schema = bcr.load_schema()
    base = _load_example()

    required_fields = (
        "problem",
        "impact_if_unchanged",
        "necessity_level",
        "necessity_rationale",
    )
    for field in required_fields:
        app = copy.deepcopy(base)
        del app["reason_necessity"][field]
        errors, _ = bcr.validate_application(app, schema=schema)
        check_true(
            f"missing reason_necessity.{field} rejected",
            any("reason_necessity" in e and field in e for e in errors),
            str(errors),
        )

    missing_block = copy.deepcopy(base)
    del missing_block["reason_necessity"]
    errors, _ = bcr.validate_application(missing_block, schema=schema)
    check_true(
        "missing reason_necessity rejected by validate",
        any(
            "reason_necessity" in e and "缺少必填字段" in e for e in errors
        ),
        str(errors),
    )
    errors = bcr.schema_errors(missing_block, schema)
    check_true(
        "missing reason_necessity rejected by schema_errors",
        any(
            "reason_necessity" in e and "缺少必填字段" in e for e in errors
        ),
        str(errors),
    )

    for legacy_field, legacy_value in (
        ("reason", "旧的平铺变更原因"),
        ("necessity_level", "2"),
    ):
        legacy = copy.deepcopy(base)
        legacy[legacy_field] = legacy_value
        errors, _ = bcr.validate_application(legacy, schema=schema)
        check_true(
            f"legacy top-level {legacy_field} rejected by validate",
            any(
                legacy_field in e and "additionalProperties" in e
                for e in errors
            ),
            str(errors),
        )
        errors = bcr.schema_errors(legacy, schema)
        check_true(
            f"legacy top-level {legacy_field} rejected by schema_errors",
            any(
                legacy_field in e and "additionalProperties" in e
                for e in errors
            ),
            str(errors),
        )

    for field in ("problem", "impact_if_unchanged", "necessity_rationale"):
        app = copy.deepcopy(base)
        app["reason_necessity"][field] = "   "
        errors, _ = bcr.validate_application(app, schema=schema)
        check_true(
            f"whitespace reason_necessity.{field} rejected",
            any(f"reason_necessity.{field}" in e and "空白" in e for e in errors),
            str(errors),
        )

    bad_level = copy.deepcopy(base)
    bad_level["reason_necessity"]["necessity_level"] = "9"
    errors, _ = bcr.validate_application(bad_level, schema=schema)
    check_true(
        "invalid necessity_level rejected",
        any("reason_necessity.necessity_level" in e for e in errors),
        str(errors),
    )

    bad_basis = copy.deepcopy(base)
    bad_basis["analysis"]["change_type_basis"] = "非法依据"
    errors, _ = bcr.validate_application(bad_basis, schema=schema)
    check_true(
        "invalid change_type_basis rejected by validate",
        any("analysis.change_type_basis" in e for e in errors),
        str(errors),
    )
    basis_errors = bcr.schema_errors(bad_basis, schema)
    check_true(
        "invalid change_type_basis rejected by schema_errors",
        any("analysis.change_type_basis" in e for e in basis_errors),
        str(basis_errors),
    )

    app = copy.deepcopy(base)
    app["reason_necessity"]["problem"] = "问题描述;"
    app["reason_necessity"]["impact_if_unchanged"] = "不修复的影响. "
    app["reason_necessity"]["necessity_rationale"] = "不该渲染的依据文本"
    rendered = bcr.render_application(app, schema)
    check_true(
        "reason parts stripped and joined",
        "【变更原因】：问题描述；不修复的影响。" in rendered,
        rendered,
    )
    check_true("necessity_rationale not rendered", "不该渲染的依据文本" not in rendered, rendered)

    # Conciseness / formatting warnings for reason_necessity.
    concise_app = copy.deepcopy(base)
    concise_app["reason_necessity"]["problem"] = "调用某 API 时参数传递错误"
    concise_app["reason_necessity"]["impact_if_unchanged"] = "导致跨语言调用结果不正确"
    concise_errors, concise_warnings = bcr.validate_application(concise_app, schema=schema)
    check("concise reason validates", concise_errors, [])
    check_true(
        "concise reason emits no reason_necessity warning",
        not any("reason_necessity" in w for w in concise_warnings),
        str(concise_warnings),
    )

    long_app = copy.deepcopy(base)
    long_app["reason_necessity"]["problem"] = "长问题" * 40
    long_app["reason_necessity"]["impact_if_unchanged"] = "长影响" * 20
    long_errors, long_warnings = bcr.validate_application(long_app, schema=schema)
    check("overlong reason still passes without errors", long_errors, [])
    check_true(
        "overlong reason emits length warning",
        any("reason_necessity 合并后较长" in w for w in long_warnings),
        str(long_warnings),
    )

    multiline_app = copy.deepcopy(base)
    multiline_app["reason_necessity"]["problem"] = "第一行问题\n第二行细节"
    ml_errors, ml_warnings = bcr.validate_application(multiline_app, schema=schema)
    check("multiline reason still passes without errors", ml_errors, [])
    check_true(
        "multiline reason emits single-line warning",
        any("不要包含换行或代码块" in w for w in ml_warnings),
        str(ml_warnings),
    )

    fence_app = copy.deepcopy(base)
    fence_app["reason_necessity"]["impact_if_unchanged"] = "影响包含 ```code``` 片段"
    fence_errors, fence_warnings = bcr.validate_application(fence_app, schema=schema)
    check("fenced reason still passes without errors", fence_errors, [])
    check_true(
        "fenced reason emits single-line/fence warning",
        any("不要包含换行或代码块" in w for w in fence_warnings),
        str(fence_warnings),
    )

    cr_app = copy.deepcopy(base)
    cr_app["reason_necessity"]["problem"] = "第一行问题\r第二行细节"
    cr_errors, cr_warnings = bcr.validate_application(cr_app, schema=schema)
    check("cr-only reason still passes without errors", cr_errors, [])
    check_true(
        "cr-only reason emits single-line warning",
        any("不要包含换行或代码块" in w for w in cr_warnings),
        str(cr_warnings),
    )

    tilde_app = copy.deepcopy(base)
    tilde_app["reason_necessity"]["problem"] = "影响包含 ~~~code~~~ 片段"
    tilde_errors, tilde_warnings = bcr.validate_application(tilde_app, schema=schema)
    check("tilde fence reason still passes without errors", tilde_errors, [])
    check_true(
        "tilde fence reason emits single-line/fence warning",
        any("不要包含换行或代码块" in w for w in tilde_warnings),
        str(tilde_warnings),
    )

    exact160 = copy.deepcopy(base)
    exact160["reason_necessity"]["problem"] = "问" * 100 + " 。"
    exact160["reason_necessity"]["impact_if_unchanged"] = "影" * 60 + "； "
    e160, w160 = bcr.validate_application(exact160, schema=schema)
    check("exact 160 chars after trim passes", e160, [])
    check_true(
        "exact 160 chars emits no length warning",
        not any("reason_necessity 合并后较长" in w for w in w160),
        str(w160),
    )
    r160 = bcr.render_application(exact160, schema)
    check_true(
        "trailing space before punctuation stripped on render",
        f"【变更原因】：{'问' * 100}；{'影' * 60}。" in r160,
    )

    over161 = copy.deepcopy(base)
    over161["reason_necessity"]["problem"] = "问" * 101
    over161["reason_necessity"]["impact_if_unchanged"] = "影" * 60
    e161, w161 = bcr.validate_application(over161, schema=schema)
    check("161 chars still passes without errors", e161, [])
    check_true(
        "161 chars emits length warning",
        any("reason_necessity 合并后较长（161 字符）" in w for w in w161),
        str(w161),
    )

    punct_only = copy.deepcopy(base)
    punct_only["reason_necessity"]["problem"] = "。。。"
    pe, _ = bcr.validate_application(punct_only, schema=schema)
    check_true(
        "punctuation-only problem rejected",
        any("reason_necessity.problem" in e and "标点" in e for e in pe),
        str(pe),
    )

    with tempfile.TemporaryDirectory() as tmp:
        over_path = Path(tmp) / "over_reason.json"
        over_path.write_text(json.dumps(over161, ensure_ascii=False), encoding="utf-8")
        out_buf, err_buf = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
            rc = bcr.main(["validate", str(over_path), "--strict"])
        check("overlong reason fails validate --strict with exit 3", rc, 3)
        check_true(
            "overlong reason strict output mentions length warning",
            "reason_necessity 合并后较长" in out_buf.getvalue(),
            out_buf.getvalue(),
        )


def test_change_type_detail_rules():
    section("change_type_detail depends on change_type")
    schema = bcr.load_schema()
    base = _load_example()
    mapping = schema["properties"]["change_type_detail"]["x-form"]["options_by_change_type"]
    for change_type, options in mapping.items():
        app = copy.deepcopy(base)
        app["change_type"] = change_type
        app["change_type_detail"] = options[0]
        errors, _ = bcr.validate_application(app, schema=schema)
        check(f"{change_type} accepts {options[0]!r}", errors, [])
        if len(options) > 1:
            other = "接口原型变更" if change_type != "API变更" else "工具链行为变更"
            bad = copy.deepcopy(app)
            bad["change_type_detail"] = other
            errors, _ = bcr.validate_application(bad, schema=schema)
            check_true(
                f"{change_type} rejects detail from another type",
                any("change_type_detail" in e and other in e for e in errors),
                str(errors),
            )
    for change_type in ("ROM变更", "三方库变更"):
        app = copy.deepcopy(base)
        app["change_type"] = change_type
        app["change_type_detail"] = "NA"
        errors, _ = bcr.validate_application(app, schema=schema)
        check(f"{change_type} accepts NA", errors, [])
        app["change_type_detail"] = "接口原型变更"
        errors, _ = bcr.validate_application(app, schema=schema)
        check_true(
            f"{change_type} rejects non-NA detail",
            any("change_type_detail" in e and "接口原型变更" in e for e in errors),
            str(errors),
        )


def test_schema_contract():
    section("schema contract")
    schema = bcr.load_schema()
    props = schema["properties"]
    check("change_type options", len(props["change_type"]["enum"]), 7)
    check("reason_category options", len(props["reason_category"]["enum"]), 7)
    check("component options", len(props["component"]["enum"]), 4)
    check("subsystem options", len(props["subsystem"]["enum"]), 10)
    check("trigger_source options", len(props["trigger_source"]["enum"]), 10)
    check(
        "is_compatible options",
        props["is_compatible"]["enum"],
        ["兼容变更", "不兼容变更", "废弃变更"],
    )
    necessity_props = props["reason_necessity"]["properties"]
    check("necessity options", len(necessity_props["necessity_level"]["enum"]), 5)
    check(
        "reason_necessity replaces flat reason fields",
        ("reason" not in props, "necessity_level" not in props, "reason_necessity" in schema["required"]),
        (True, True, True),
    )
    check("form field order starts with title", schema["x-form"]["field_order"][0], "title")
    check_true("related_prs required", "related_prs" in schema["required"], str(schema["required"]))
    check(
        "related_prs form label",
        props["related_prs"]["x-form"]["label"],
        "关联 PR",
    )
    check("related_prs form order", props["related_prs"]["x-form"]["order"], 14)
    check("related_prs form kind", props["related_prs"]["x-form"]["kind"], "multiline")
    check("related_prs minItems", props["related_prs"].get("minItems"), 1)
    check_true(
        "related_prs last in field order",
        schema["x-form"]["field_order"][-1] == "related_prs"
        and len(schema["x-form"]["field_order"]) == 15,
        str(schema["x-form"]["field_order"]),
    )
    mapping = props["change_type_detail"]["x-form"]["options_by_change_type"]
    check(
        "detail mapping covers change types",
        set(mapping),
        set(props["change_type"]["enum"]),
    )
    check(
        "detail option counts",
        [len(mapping[key]) for key in props["change_type"]["enum"]],
        [7, 4, 3, 5, 7, 1, 1],
    )
    union = set(props["change_type_detail"]["enum"])
    flat = {option for options in mapping.values() for option in options}
    check("detail union matches mapping", union, flat)
    conditional = {}
    for item in schema.get("allOf", []):
        if not isinstance(item, dict) or "if" not in item or "then" not in item:
            continue
        change_type = item["if"].get("properties", {}).get("change_type", {}).get("const")
        if change_type:
            conditional[change_type] = item["then"]["properties"][
                "change_type_detail"
            ]["enum"]
    check("allOf detail conditions match mapping", conditional, mapping)
    check(
        "analysis.change_type_basis enum",
        props["analysis"]["properties"]["change_type_basis"]["enum"],
        ["规范修订", "实现缺陷修正", "其他"],
    )
    source_cc = props["source"]["properties"]["compatibility_conclusion"]
    check(
        "source.compatibility_conclusion required",
        source_cc.get("required"),
        ["verdict", "comment_id", "pr_url", "author", "created_at"],
    )
    check(
        "source.compatibility_conclusion verdict enum",
        source_cc["properties"]["verdict"]["enum"],
        ["incompatible", "compatible"],
    )
    check_true(
        "source required at top level",
        "source" in schema["required"],
        str(schema["required"]),
    )
    check(
        "source.compatibility_conclusion required at source",
        props["source"].get("required"),
        ["compatibility_conclusion"],
    )
    check(
        "analysis.evidence_quotes required",
        props["analysis"].get("required"),
        ["behavior_summary", "evidence_quotes"],
    )
    evidence_quotes = props["analysis"]["properties"]["evidence_quotes"]
    check("evidence_quotes item minLength", evidence_quotes["items"]["minLength"], 1)
    check("evidence_quotes minItems", evidence_quotes.get("minItems"), 1)
    check_true(
        "evidence_quotes description",
        isinstance(evidence_quotes.get("description"), str)
        and bool(evidence_quotes["description"]),
    )
    evidence_schema = json.loads(bcr.EVIDENCE_SCHEMA.read_text(encoding="utf-8"))
    check_true(
        "evidence schema loads",
        isinstance(evidence_schema, dict),
    )
    conc_schema = evidence_schema["properties"]["compatibility_conclusion"]
    check(
        "evidence compatibility_conclusion required",
        set(conc_schema["required"]),
        {"found", "candidates", "latest_candidate", "warnings"},
    )
    check(
        "evidence compatibility_conclusion additionalProperties false",
        conc_schema.get("additionalProperties"),
        False,
    )
    candidate_def = evidence_schema["$defs"]["conclusion_candidate"]
    check(
        "evidence conclusion_candidate required",
        set(candidate_def["required"]),
        {"comment_id", "pr_url", "author", "created_at", "body", "shared_across_family"},
    )
    check(
        "evidence comment_id nullable integer",
        candidate_def["properties"]["comment_id"]["type"],
        ["integer", "null"],
    )
    check_true(
        "latest_candidate allows candidate or null",
        isinstance(conc_schema["properties"]["latest_candidate"].get("anyOf"), list),
    )
    pr_item_schema = evidence_schema["properties"]["pr_family"]["items"]
    check_true(
        "evidence pr_family keeps diff_files optional for 1.0 compat",
        "diff_files" in pr_item_schema["properties"]
        and "diff_files" not in pr_item_schema["required"],
        str(pr_item_schema["required"]),
    )
    check(
        "evidence pr_family changed_files remains integer",
        pr_item_schema["properties"]["changed_files"]["type"],
        "integer",
    )
    check(
        "evidence pr_family diff_files is non-empty string array",
        (
            pr_item_schema["properties"]["diff_files"]["type"],
            pr_item_schema["properties"]["diff_files"]["items"]["type"],
            pr_item_schema["properties"]["diff_files"]["items"].get("minLength"),
        ),
        ("array", "string", 1),
    )
    legacy_ev = bcr.collect(
        bcr.parse_target("https://gitcode.com/Cangjie/cangjie_compiler/pull/2673"),
        runner=FakeRunner(_responses_for_pr_family()),
    )
    for pr_item in legacy_ev["pr_family"]:
        pr_item.pop("diff_files", None)
    check(
        "legacy 1.0 evidence without diff_files passes schema",
        bcr.schema_errors(legacy_ev, evidence_schema),
        [],
    )
    bad_ev = copy.deepcopy(legacy_ev)
    bad_ev["pr_family"][0]["diff_files"] = [""]
    check_true(
        "evidence diff_files rejects empty string item",
        any("diff_files[1]" in e for e in bcr.schema_errors(bad_ev, evidence_schema)),
        str(bcr.schema_errors(bad_ev, evidence_schema)),
    )
    guide_props = props["adaptation_guide"]["properties"]
    check_true(
        "examples supports optional source",
        "source" in guide_props["examples"]["items"]["properties"]
        and "source" not in guide_props["examples"]["items"]["required"],
        str(guide_props["examples"]["items"]),
    )
    check_true(
        "behavior_changes supports optional context",
        "context" in guide_props["behavior_changes"]["items"]["properties"]
        and "context" not in guide_props["behavior_changes"]["items"]["required"],
        str(guide_props["behavior_changes"]["items"]),
    )


def test_schema_errors_generic():
    section("schema_errors generic subset")
    check("valid string", bcr.schema_errors("abc", {"type": "string", "minLength": 1}), [])
    check(
        "raw length not stripped",
        bcr.schema_errors("   ab   ", {"type": "string", "minLength": 5}),
        [],
    )
    check_true(
        "minLength raw rejects short",
        bool(bcr.schema_errors(" ab ", {"type": "string", "minLength": 5})),
    )
    check_true("bool is not integer", bool(bcr.schema_errors(True, {"type": "integer"})))
    check("int passes integer", bcr.schema_errors(3, {"type": "integer"}), [])
    check("null union passes", bcr.schema_errors(None, {"type": ["integer", "null"]}), [])
    check_true(
        "union type rejects",
        bool(bcr.schema_errors("x", {"type": ["integer", "null"]})),
    )
    check_true("const rejects", bool(bcr.schema_errors("1.1", {"const": "1.0"})))
    check_true("enum rejects", bool(bcr.schema_errors("x", {"enum": ["a", "b", None]})))
    pattern_schema = {"type": "string", "pattern": r"^[0-9]+\.[0-9]+\.[0-9]+$"}
    check_true(
        "pattern rejects trailing newline",
        bool(bcr.schema_errors("1.3.0\n", pattern_schema)),
    )
    check("pattern accepts exact", bcr.schema_errors("1.3.0", pattern_schema), [])
    check_true("minimum rejects", bool(bcr.schema_errors(0, {"type": "integer", "minimum": 1})))

    nested_schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["a"],
        "properties": {
            "a": {
                "type": "array",
                "minItems": 1,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["b"],
                    "properties": {"b": {"type": "string", "maxLength": 3}},
                },
            }
        },
    }
    errs = bcr.schema_errors({"a": [{"b": "toolong", "extra": 1}]}, nested_schema)
    check_true("nested path in error", any("a[1].b" in e for e in errs), str(errs))
    check_true("nested extra field error", any("a[1].extra" in e for e in errs), str(errs))
    check_true("nested minItems error", bool(bcr.schema_errors({"a": []}, nested_schema)))
    req_errs = bcr.schema_errors({"a": [{}]}, nested_schema)
    check_true(
        "required error has item path",
        any("a[1]" in e and "b" in e for e in req_errs),
        str(req_errs),
    )

    conditional = {
        "type": "object",
        "properties": {"flag": {"type": "boolean"}, "mode": {"type": "string"}},
        "allOf": [
            {
                "if": {"properties": {"flag": {"const": True}}, "required": ["flag"]},
                "then": {"properties": {"mode": {"const": "on"}}},
                "else": {"properties": {"mode": {"const": "off"}}},
            }
        ],
    }
    check("conditional then passes", bcr.schema_errors({"flag": True, "mode": "on"}, conditional), [])
    check_true(
        "conditional then rejects",
        any("mode" in e for e in bcr.schema_errors({"flag": True, "mode": "off"}, conditional)),
    )
    check_true(
        "conditional else rejects",
        any("mode" in e for e in bcr.schema_errors({"flag": False, "mode": "on"}, conditional)),
    )

    any_schema = {"anyOf": [{"type": "string", "minLength": 2}, {"type": "null"}]}
    check("anyOf string passes", bcr.schema_errors("ab", any_schema), [])
    check("anyOf null passes", bcr.schema_errors(None, any_schema), [])
    check_true("anyOf non-matching rejected", bool(bcr.schema_errors(1, any_schema)))
    check_true("anyOf short string rejected", bool(bcr.schema_errors("a", any_schema)))
    one_schema = {"oneOf": [{"type": "string"}, {"type": "null"}]}
    check("oneOf string passes", bcr.schema_errors("x", one_schema), [])
    check("oneOf null passes", bcr.schema_errors(None, one_schema), [])
    check_true("oneOf non-matching rejected", bool(bcr.schema_errors(1, one_schema)))
    check_true("oneOf zero match rejected", bool(bcr.schema_errors(1, one_schema)))
    overlapping_one_of = {
        "oneOf": [
            {"type": "string", "minLength": 1},
            {"type": "string", "maxLength": 3},
        ]
    }
    check_true(
        "oneOf two branches matching rejected",
        bool(bcr.schema_errors("ab", overlapping_one_of)),
    )
    check(
        "oneOf exactly one branch passes",
        bcr.schema_errors("abcd", overlapping_one_of),
        [],
    )
    check_true(
        "anyOf empty list rejected",
        bool(bcr.schema_errors("x", {"anyOf": []})),
    )

    evidence_schema = json.loads(bcr.EVIDENCE_SCHEMA.read_text(encoding="utf-8"))
    ref_schema = {
        "$defs": evidence_schema["$defs"],
        "type": "object",
        "properties": {
            "comments": {"type": "array", "items": {"$ref": "#/$defs/comment"}}
        },
    }
    ref_errors = bcr.schema_errors(
        {
            "comments": [
                {"id": "bad", "author": "a", "created_at": "", "body": "", "comment_type": ""}
            ]
        },
        ref_schema,
    )
    check_true("$ref resolves nested def", any("comments[1].id" in e for e in ref_errors), str(ref_errors))


def test_validate_schema_nested_violations():
    section("validate enforces nested schema constraints")
    schema = bcr.load_schema()
    base = _load_example()

    cases = []

    bad_pr_roles = copy.deepcopy(base)
    bad_pr_roles["analysis"]["pr_roles"] = [{"foo": 1}]
    cases.append(("pr_roles item extra/missing fields", bad_pr_roles, "analysis.pr_roles[1]"))

    bad_extra = copy.deepcopy(base)
    bad_extra["incompatibility_response"]["extra"] = "x"
    cases.append(
        ("incompatibility_response extra field", bad_extra, "incompatibility_response.extra")
    )

    bad_roles_type = copy.deepcopy(base)
    bad_roles_type["analysis"]["pr_roles"] = "not-a-list"
    cases.append(("pr_roles wrong type", bad_roles_type, "analysis.pr_roles"))

    bad_source = copy.deepcopy(base)
    bad_source["source"] = "garbage"
    cases.append(("source wrong type", bad_source, "source"))

    missing_benefit = copy.deepcopy(base)
    del missing_benefit["incompatibility_response"]["points"][0]["response"]["developer_benefit"]
    cases.append(("point missing developer_benefit", missing_benefit, "developer_benefit"))

    bad_enum = copy.deepcopy(base)
    bad_enum["change_type"] = "不存在的类型"
    cases.append(("chinese enum invalid", bad_enum, "change_type"))

    bad_mode = copy.deepcopy(base)
    bad_mode["is_compatible"] = "兼容变更"
    cases.append(("mode mismatch", bad_mode, "mode"))

    bad_version = copy.deepcopy(base)
    bad_version["domain_version"] = "1.3.0\n"
    cases.append(("domain_version trailing newline", bad_version, "domain_version"))

    empty_question = copy.deepcopy(base)
    empty_question["analysis"]["open_questions"] = [""]
    cases.append(
        ("open_questions empty string rejected", empty_question, "analysis.open_questions[1]")
    )

    blank_question = copy.deepcopy(base)
    blank_question["analysis"]["open_questions"] = ["   "]
    cases.append(
        ("open_questions whitespace rejected", blank_question, "analysis.open_questions[1]")
    )

    for name, app, needle in cases:
        errors, _ = bcr.validate_application(app, schema=schema)
        check_true(f"{name} rejected", bool(errors), "errors=[]")
        check_true(
            f"{name} error mentions {needle}",
            any(needle in e for e in errors),
            str(errors),
        )

    missing_compatible = copy.deepcopy(base)
    del missing_compatible["is_compatible"]
    errors, _ = bcr.validate_application(missing_compatible, schema=schema)
    check_true(
        "missing is_compatible rejected",
        any("is_compatible" in e for e in errors),
        str(errors),
    )
    check_true(
        "missing is_compatible does not cascade mode/clarification",
        not any("mode" in e or "clarification" in e for e in errors),
        str(errors),
    )

    wrong_compatible_type = copy.deepcopy(base)
    wrong_compatible_type["is_compatible"] = "yes"
    errors, _ = bcr.validate_application(wrong_compatible_type, schema=schema)
    check_true(
        "wrong-type is_compatible rejected",
        any("is_compatible" in e for e in errors),
        str(errors),
    )
    check_true(
        "wrong-type is_compatible does not cascade mode/clarification",
        not any("mode" in e or "clarification" in e for e in errors),
        str(errors),
    )


def _write_json_file(directory, name, value):
    path = Path(directory) / name
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(path)


def test_evidence_guardrails():
    section("evidence guardrails: mechanical candidate/quote checks and CLI exit 3")
    schema = bcr.load_schema()
    evidence_schema = json.loads(bcr.EVIDENCE_SCHEMA.read_text(encoding="utf-8"))
    app = _load_example()
    base_evidence = _example_evidence()
    check(
        "example evidence matches evidence schema",
        bcr.schema_errors(base_evidence, evidence_schema),
        [],
    )

    errors, warnings = bcr.validate_application(app, evidence=base_evidence, schema=schema)
    check("example app + matching evidence errors", errors, [])
    check_true(
        "matching latest candidate has no latest warning",
        not any("latest_candidate" in w for w in warnings),
        str(warnings),
    )

    not_found = copy.deepcopy(base_evidence)
    not_found["compatibility_conclusion"]["found"] = False
    not_found["compatibility_conclusion"]["candidates"] = []
    not_found["compatibility_conclusion"]["latest_candidate"] = None
    errors, _ = bcr.validate_application(app, evidence=not_found, schema=schema)
    check_true("found=false produces error", bool(errors), "errors=[]")
    check_true(
        "found=false message mentions no conclusion and found/candidates",
        any(
            "没有兼容性结论" in e and "found" in e and "candidates" in e
            for e in errors
        ),
        str(errors),
    )

    missing_found = {"compatibility_conclusion": {}, "issue": base_evidence["issue"]}
    errors, _ = bcr.validate_application(app, evidence=missing_found, schema=schema)
    check_true(
        "missing found/candidates produces error",
        any("没有兼容性结论" in e for e in errors),
        str(errors),
    )

    empty_candidates = copy.deepcopy(base_evidence)
    empty_candidates["compatibility_conclusion"]["candidates"] = []
    empty_candidates["compatibility_conclusion"]["latest_candidate"] = None
    errors, _ = bcr.validate_application(app, evidence=empty_candidates, schema=schema)
    check_true(
        "empty candidates produces error",
        any(
            "没有兼容性结论" in e and "candidates" in e and "为空数组" in e
            for e in errors
        ),
        str(errors),
    )

    bad_conclusion = copy.deepcopy(base_evidence)
    bad_conclusion["compatibility_conclusion"] = "oops"
    errors, _ = bcr.validate_application(app, evidence=bad_conclusion, schema=schema)
    check_true(
        "non-object compatibility_conclusion produces error",
        any("compatibility_conclusion" in e for e in errors),
        str(errors),
    )

    for bad_ev in ([], None, "x"):
        errors, _ = bcr.validate_application(app, evidence=bad_ev, schema=schema)
        check_true(
            f"non-object evidence {bad_ev!r} rejected",
            any("evidence" in e and "JSON 对象" in e for e in errors),
            str(errors),
        )

    broken_response = copy.deepcopy(app)
    broken_response["incompatibility_response"] = "not-an-object"
    errors, _ = bcr.validate_application(broken_response, evidence=not_found, schema=schema)
    check_true(
        "evidence guard independent of response shape",
        any("没有兼容性结论" in e for e in errors),
        str(errors),
    )

    missing_source = copy.deepcopy(app)
    del missing_source["source"]
    errors, _ = bcr.validate_application(missing_source, evidence=base_evidence, schema=schema)
    check_true(
        "missing source rejected with evidence",
        any("application.source.compatibility_conclusion 必填" in e for e in errors),
        str(errors),
    )
    missing_source_cc = copy.deepcopy(app)
    del missing_source_cc["source"]["compatibility_conclusion"]
    errors, _ = bcr.validate_application(missing_source_cc, evidence=base_evidence, schema=schema)
    check_true(
        "missing source.compatibility_conclusion rejected with evidence",
        any("application.source.compatibility_conclusion 必填" in e for e in errors),
        str(errors),
    )
    non_dict_source = copy.deepcopy(app)
    non_dict_source["source"] = "garbage"
    errors, _ = bcr.validate_application(non_dict_source, evidence=base_evidence, schema=schema)
    check_true(
        "non-object source rejected with evidence",
        any("application.source.compatibility_conclusion 必填" in e for e in errors),
        str(errors),
    )

    wrong_cid = copy.deepcopy(app)
    wrong_cid["source"]["compatibility_conclusion"]["comment_id"] = 999
    errors, _ = bcr.validate_application(wrong_cid, evidence=base_evidence, schema=schema)
    check_true(
        "comment_id mismatch rejected",
        any("未匹配 evidence 候选结论评论" in e for e in errors),
        str(errors),
    )
    wrong_pr = copy.deepcopy(app)
    wrong_pr["source"]["compatibility_conclusion"]["pr_url"] = (
        "https://gitcode.com/Cangjie/cangjie_test/merge_requests/9999"
    )
    errors, _ = bcr.validate_application(wrong_pr, evidence=base_evidence, schema=schema)
    check_true(
        "pr_url mismatch rejected",
        any("未匹配 evidence 候选结论评论" in e for e in errors),
        str(errors),
    )

    null_identity = copy.deepcopy(app)
    null_identity["source"]["compatibility_conclusion"]["comment_id"] = None
    null_identity["source"]["compatibility_conclusion"]["pr_url"] = None
    errors, _ = bcr.validate_application(null_identity, evidence=base_evidence, schema=schema)
    check("null identity only mismatch error", len(errors), 1)
    check_true(
        "null identity does not match candidate",
        any("未匹配 evidence 候选结论评论" in e for e in errors),
        str(errors),
    )

    older = copy.deepcopy(base_evidence)
    newer_candidate = {
        "comment_id": 214517401,
        "pr_url": "https://gitcode.com/Cangjie/cangjie_test/merge_requests/3048",
        "author": "phyloong",
        "created_at": "2026-12-29T15:11:08+08:00",
        "body": "【兼容性检查】兼容（通过）\n",
        "shared_across_family": True,
    }
    older["compatibility_conclusion"]["candidates"] = [
        older["compatibility_conclusion"]["candidates"][0],
        newer_candidate,
    ]
    older["compatibility_conclusion"]["latest_candidate"] = dict(newer_candidate)
    errors, warnings = bcr.validate_application(app, evidence=older, schema=schema)
    check("older candidate warning keeps errors empty", errors, [])
    check_true(
        "older candidate warning mentions latest_candidate",
        any(
            "所选结论评论不是最新候选 latest_candidate，请核对冲突并以 open_questions 说明"
            == w
            for w in warnings
        ),
        str(warnings),
    )

    wrong_verdict = copy.deepcopy(app)
    wrong_verdict["source"]["compatibility_conclusion"]["verdict"] = "compatible"
    errors, _ = bcr.validate_application(wrong_verdict, evidence=base_evidence, schema=schema)
    check_true(
        "compatible verdict requires compatible enum",
        any("is_compatible 必须为「兼容变更」" in e for e in errors),
        str(errors),
    )
    compatible = copy.deepcopy(app)
    compatible["is_compatible"] = "兼容变更"
    compatible["incompatibility_response"]["mode"] = "compatible_clarification"
    for point in compatible["incompatibility_response"]["points"]:
        point["response"] = {
            "clarification": "该点属于误报：仅内部 ABI 细节，不涉及公开接口语义。"
        }
    errors, _ = bcr.validate_application(compatible, evidence=base_evidence, schema=schema)
    check_true(
        "incompatible verdict requires incompatible enum",
        any("is_compatible 必须为「不兼容变更」" in e for e in errors),
        str(errors),
    )

    bad_verdict = copy.deepcopy(app)
    bad_verdict["source"]["compatibility_conclusion"]["verdict"] = "unknown"
    errors, _ = bcr.validate_application(bad_verdict, evidence=base_evidence, schema=schema)
    check("unknown verdict only schema error", len(errors), 1)
    check_true(
        "unknown verdict is schema enum error",
        len(errors) == 1
        and "source.compatibility_conclusion.verdict" in errors[0]
        and "不在可选值中" in errors[0],
        str(errors),
    )

    missing_verdict = copy.deepcopy(app)
    del missing_verdict["source"]["compatibility_conclusion"]["verdict"]
    errors, _ = bcr.validate_application(
        missing_verdict, evidence=base_evidence, schema=schema
    )
    check("missing verdict only schema error", len(errors), 1)
    check_true(
        "missing verdict is schema required error",
        len(errors) == 1
        and "缺少必填字段: verdict" in errors[0],
        str(errors),
    )

    missing_comment_id = copy.deepcopy(app)
    del missing_comment_id["source"]["compatibility_conclusion"]["comment_id"]
    errors, _ = bcr.validate_application(
        missing_comment_id, evidence=base_evidence, schema=schema
    )
    check("missing comment_id only schema error", len(errors), 1)
    check_true(
        "missing comment_id is schema required error",
        len(errors) == 1
        and "source.compatibility_conclusion" in errors[0]
        and "缺少必填字段: comment_id" in errors[0],
        str(errors),
    )

    one_quote = copy.deepcopy(app)
    one_quote["analysis"]["evidence_quotes"] = ["【兼容性检查】不兼容（未通过）"]
    errors, _ = bcr.validate_application(one_quote, evidence=base_evidence, schema=schema)
    check_true(
        "too few quotes rejected",
        any("逐字摘录不足" in e and "当前匹配 1 条" in e for e in errors),
        str(errors),
    )

    duplicate_quote = copy.deepcopy(app)
    duplicate_quote["analysis"]["evidence_quotes"] = [
        "【兼容性检查】不兼容（未通过）",
        "【兼容性检查】不兼容（未通过）",
        "含非零长度浮点数组的 `@C struct` 可改用浮点寄存器按值传递和返回",
    ]
    errors, _ = bcr.validate_application(
        duplicate_quote, evidence=base_evidence, schema=schema
    )
    check_true(
        "duplicate quotes only count once",
        any("逐字摘录不足" in e and "当前匹配 2 条" in e for e in errors),
        str(errors),
    )

    whitespace_quotes = copy.deepcopy(app)
    whitespace_quotes["analysis"]["evidence_quotes"] = [
        "【兼容性检查】\n不兼容（未通过）",
        "含非零长度浮点数组的  `@C struct`\n可改用浮点寄存器按值传递和返回",
        "零长度数组可让既有 HFA   退回通用寄存器",
        "issue #1483 的不相关摘录会被忽略",
    ]
    errors, warnings = bcr.validate_application(
        whitespace_quotes, evidence=base_evidence, schema=schema
    )
    check("whitespace-normalized quotes match", errors, [])

    non_list_quotes = copy.deepcopy(app)
    non_list_quotes["analysis"]["evidence_quotes"] = "x"
    errors, _ = bcr.validate_application(
        non_list_quotes, evidence=base_evidence, schema=schema
    )
    check("non-list evidence_quotes only schema error", len(errors), 1)
    check_true(
        "non-list evidence_quotes schema type error",
        len(errors) == 1
        and "analysis.evidence_quotes" in errors[0]
        and "必须是" in errors[0],
        str(errors),
    )
    empty_quote = copy.deepcopy(app)
    empty_quote["analysis"]["evidence_quotes"] = [""]
    errors, _ = bcr.validate_application(
        empty_quote, evidence=base_evidence, schema=schema
    )
    check("empty evidence_quotes item only schema error", len(errors), 1)
    check_true(
        "empty evidence_quotes item schema error",
        len(errors) == 1 and "analysis.evidence_quotes[1]" in errors[0],
        str(errors),
    )
    non_string_quote = copy.deepcopy(app)
    non_string_quote["analysis"]["evidence_quotes"] = [
        "【兼容性检查】不兼容（未通过）",
        123,
    ]
    errors, _ = bcr.validate_application(
        non_string_quote, evidence=base_evidence, schema=schema
    )
    check("non-string evidence_quotes item only schema error", len(errors), 1)
    check_true(
        "non-string evidence_quotes item schema error",
        len(errors) == 1 and "analysis.evidence_quotes[2]" in errors[0],
        str(errors),
    )

    single_char_quotes = copy.deepcopy(app)
    single_char_quotes["analysis"]["evidence_quotes"] = ["不", "同", "1"]
    errors, _ = bcr.validate_application(
        single_char_quotes, evidence=base_evidence, schema=schema
    )
    check("single-char normalized quotes count", errors, [])

    for bad_candidates in ("abc", 123):
        bad_candidates_ev = copy.deepcopy(base_evidence)
        bad_candidates_ev["compatibility_conclusion"]["candidates"] = bad_candidates
        errors, _ = bcr.validate_application(
            app, evidence=bad_candidates_ev, schema=schema
        )
        check(
            f"candidates {bad_candidates!r} only non-array error",
            len(errors),
            1,
        )
        check_true(
            f"candidates {bad_candidates!r} reports non-array",
            len(errors) == 1
            and "candidates" in errors[0]
            and "不是数组" in errors[0]
            and "空数组" not in errors[0],
            str(errors),
        )

    issue_mismatch = copy.deepcopy(base_evidence)
    issue_mismatch["issue"]["url"] = (
        "https://gitcode.com/Cangjie/cangjie_compiler/issues/9999"
    )
    errors, warnings = bcr.validate_application(app, evidence=issue_mismatch, schema=schema)
    check("issue url mismatch still errors empty", errors, [])
    check_true(
        "issue url mismatch warning",
        any("issue_url" in w for w in warnings),
        str(warnings),
    )

    with tempfile.TemporaryDirectory() as tmp:
        app_path = _write_json_file(tmp, "application.json", app)
        ev_path = _write_json_file(tmp, "evidence.json", not_found)
        out_path = str(Path(tmp) / "out.md")

        out, errout = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(errout):
            rc = bcr.main(["validate", app_path, "--evidence", ev_path])
        check("validate found=false exit 3", rc, 3)
        check_true(
            "validate reports no conclusion",
            "没有兼容性结论" in out.getvalue() + errout.getvalue(),
            out.getvalue() + errout.getvalue(),
        )

        out, errout = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(errout):
            rc = bcr.main(["render", app_path, "--evidence", ev_path, "--out", out_path])
        check("render found=false exit 3", rc, 3)
        check_true("render did not create output", not Path(out_path).exists())

        invalid_verdict_app = copy.deepcopy(app)
        invalid_verdict_app["source"]["compatibility_conclusion"]["verdict"] = "unknown"
        invalid_verdict_path = _write_json_file(
            tmp, "application_bad_verdict.json", invalid_verdict_app
        )
        ok_ev_path = _write_json_file(tmp, "evidence_ok.json", base_evidence)
        out, errout = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(errout):
            rc = bcr.main(
                [
                    "render",
                    invalid_verdict_path,
                    "--evidence",
                    ok_ev_path,
                    "--out",
                    out_path,
                ]
            )
        check("render invalid verdict exit 3", rc, 3)
        check_true(
            "render invalid verdict did not create output",
            not Path(out_path).exists(),
        )

        for name, value in (
            ("evidence_list.json", []),
            ("evidence_null.json", None),
            ("evidence_str.json", "x"),
        ):
            bad_ev_path = _write_json_file(tmp, name, value)
            out, errout = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(errout):
                rc = bcr.main(["validate", app_path, "--evidence", bad_ev_path])
            check(f"validate non-object {name} exit 3", rc, 3)
            check_true(
                f"validate non-object {name} reports JSON 对象",
                "JSON 对象" in out.getvalue() + errout.getvalue(),
                out.getvalue() + errout.getvalue(),
            )
            if Path(out_path).exists():
                Path(out_path).unlink()
            out, errout = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(errout):
                rc = bcr.main(
                    ["render", app_path, "--evidence", bad_ev_path, "--out", out_path]
                )
            check(f"render non-object {name} exit 3", rc, 3)
            check_true(
                f"render non-object {name} did not create output",
                not Path(out_path).exists(),
            )


def test_required_fields_and_strict_cli():
    section("required source/evidence_quotes and --strict exit semantics")
    schema = bcr.load_schema()
    app = _load_example()
    base_evidence = _example_evidence()

    missing_quotes = copy.deepcopy(app)
    del missing_quotes["analysis"]["evidence_quotes"]
    errors, _ = bcr.validate_application(missing_quotes, schema=schema)
    check_true(
        "missing evidence_quotes rejected without evidence",
        any(
            "analysis" in e and "evidence_quotes" in e and "缺少必填字段" in e
            for e in errors
        ),
        str(errors),
    )
    errors, _ = bcr.validate_application(
        missing_quotes, evidence=base_evidence, schema=schema
    )
    check_true(
        "missing evidence_quotes rejected with evidence",
        any(
            "analysis" in e and "evidence_quotes" in e and "缺少必填字段" in e
            for e in errors
        ),
        str(errors),
    )

    empty_quotes = copy.deepcopy(app)
    empty_quotes["analysis"]["evidence_quotes"] = []
    errors, _ = bcr.validate_application(empty_quotes, schema=schema)
    check_true(
        "empty evidence_quotes rejected without evidence",
        any(
            "analysis.evidence_quotes" in e and "至少需要 1 个元素" in e
            for e in errors
        ),
        str(errors),
    )
    errors, _ = bcr.validate_application(
        empty_quotes, evidence=base_evidence, schema=schema
    )
    check_true(
        "empty evidence_quotes rejected with evidence",
        any(
            "analysis.evidence_quotes" in e and "至少需要 1 个元素" in e
            for e in errors
        )
        and any("逐字摘录不足" in e for e in errors),
        str(errors),
    )

    one_quote = copy.deepcopy(app)
    one_quote["analysis"]["evidence_quotes"] = ["【兼容性检查】不兼容（未通过）"]
    errors, _ = bcr.validate_application(
        one_quote, evidence=base_evidence, schema=schema
    )
    check_true(
        "valid but insufficient quotes still verbatim error",
        any("逐字摘录不足" in e for e in errors),
        str(errors),
    )

    missing_source = copy.deepcopy(app)
    del missing_source["source"]
    errors, _ = bcr.validate_application(missing_source, schema=schema)
    check_true(
        "missing source rejected without evidence",
        any("缺少必填字段: source" in e for e in errors),
        str(errors),
    )
    missing_source_cc = copy.deepcopy(app)
    del missing_source_cc["source"]["compatibility_conclusion"]
    errors, _ = bcr.validate_application(missing_source_cc, schema=schema)
    check_true(
        "missing source.compatibility_conclusion rejected without evidence",
        any(
            "source" in e
            and "缺少必填字段: compatibility_conclusion" in e
            for e in errors
        ),
        str(errors),
    )

    with tempfile.TemporaryDirectory() as tmp:
        bad_app_path = _write_json_file(tmp, "application.json", missing_quotes)
        ev_path = _write_json_file(tmp, "evidence.json", base_evidence)
        out, errout = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(errout):
            rc = bcr.main(
                ["validate", bad_app_path, "--evidence", ev_path, "--json"]
            )
        check("validate missing quotes json exit 3", rc, 3)
        payload = json.loads(out.getvalue())
        check("validate missing quotes json ok false", payload["ok"], False)
        check_true(
            "validate missing quotes json errors non-empty",
            bool(payload["errors"])
            and any("evidence_quotes" in e for e in payload["errors"]),
            str(payload["errors"]),
        )

        missing_source_path = _write_json_file(
            tmp, "missing_source.json", missing_source
        )
        out, errout = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(errout):
            rc = bcr.main(["validate", missing_source_path, "--json"])
        check("validate missing source exit 3", rc, 3)
        payload = json.loads(out.getvalue())
        check("validate missing source ok false", payload["ok"], False)

    out, errout = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(errout):
        rc = bcr.main(["validate", str(EXAMPLE_APP), "--json"])
    payload = json.loads(out.getvalue())
    check("example non-strict json exit 0", rc, 0)
    check("example non-strict json ok true", payload["ok"], True)
    check_true("example has warnings", bool(payload["warnings"]), str(payload))

    out, errout = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(errout):
        rc = bcr.main(["validate", str(EXAMPLE_APP), "--strict", "--json"])
    payload = json.loads(out.getvalue())
    check("example strict json exit 3", rc, 3)
    check("example strict json ok false", payload["ok"], False)
    check_true(
        "example strict json still reports warnings",
        bool(payload["warnings"]),
        str(payload),
    )

    out, errout = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(errout):
        rc = bcr.main(["validate", str(EXAMPLE_APP), "--strict"])
    text = out.getvalue()
    check("example strict text exit 3", rc, 3)
    check_true(
        "example strict text reports strict failure without pass",
        "校验失败（--strict）" in text and "校验通过" not in text,
        text,
    )


def test_collect_cli_exit4_writes_out():
    section("collect CLI exit 4 still writes evidence --out")
    issue_url = "https://gitcode.com/o/r/issues/2"
    no_pr_responses = {
        "issue view 2 -R o/r --comments --json": _json(
            _issue_json(2, "o/r", "issue without PR", "body")
        ),
        "issue prs 2 -R o/r --json": _json([]),
    }
    with tempfile.TemporaryDirectory() as tmp:
        out_path = Path(tmp) / "evidence_no_pr.json"
        original = bcr.default_runner
        bcr.default_runner = FakeRunner(no_pr_responses)
        try:
            out, errout = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(errout):
                rc = bcr.main(
                    ["collect", "--url", issue_url, "--out", str(out_path)]
                )
        finally:
            bcr.default_runner = original
        check("collect no-pr exit 4", rc, 4)
        check_true("collect no-pr writes evidence file", out_path.exists())
        evidence = json.loads(out_path.read_text(encoding="utf-8"))
        check("collect no-pr family empty", evidence["pr_family"], [])
        check(
            "collect no-pr conclusion found false",
            evidence["compatibility_conclusion"]["found"],
            False,
        )
        err_text = errout.getvalue()
        check_true(
            "collect no-pr stderr mentions incomplete and candidate comment",
            "证据不完整" in err_text
            and "缺少关联 PR 或带标记的候选结论评论" in err_text,
            err_text,
        )

        responses = _responses_for_pr_family()
        responses["pr view 3048 -R Cangjie/cangjie_test --comments --json"] = _json(
            _pr_json(3048, "Cangjie/cangjie_test", "test", "配套修复", [])
        )
        out_path2 = Path(tmp) / "evidence_no_marker.json"
        original = bcr.default_runner
        bcr.default_runner = FakeRunner(responses)
        try:
            out, errout = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(errout):
                rc = bcr.main(
                    [
                        "collect",
                        "--url",
                        "https://gitcode.com/Cangjie/cangjie_compiler/issues/1483",
                        "--out",
                        str(out_path2),
                    ]
                )
        finally:
            bcr.default_runner = original
        check("collect no-marker exit 4", rc, 4)
        check_true("collect no-marker writes evidence file", out_path2.exists())
        evidence = json.loads(out_path2.read_text(encoding="utf-8"))
        conclusion = evidence["compatibility_conclusion"]
        check("collect no-marker family non-empty", len(evidence["pr_family"]), 2)
        check("collect no-marker found false", conclusion["found"], False)
        check("collect no-marker latest null", conclusion["latest_candidate"], None)
        err_text = errout.getvalue()
        check_true(
            "collect no-marker stderr mentions missing marker and incomplete",
            "未找到" in err_text
            and "证据不完整" in err_text
            and "缺少关联 PR 或带标记的候选结论评论" in err_text,
            err_text,
        )


def test_unlinked_issue_returns_4():
    section("collect PR without linked issue exits 4")
    responses = {
        "pr view 1 -R o/r --comments --json": _json(_pr_json(1, "o/r", "fix", "", [])),
        "api repos/o/r/pulls/1/issues": _json([]),
    }
    runner = FakeRunner(responses)
    warnings = []
    try:
        bcr.resolve_linked_issues("o/r", 1, "", runner, warnings)
    except bcr.IncompleteEvidenceError:
        print("  ok   resolve_linked_issues raises IncompleteEvidenceError")
    except bcr.BcrError as exc:
        check_true(
            "resolve_linked_issues raises IncompleteEvidenceError",
            False,
            type(exc).__name__,
        )
    else:
        check_true("resolve_linked_issues raises IncompleteEvidenceError", False, "no exception")

    original = bcr.default_runner
    bcr.default_runner = runner
    try:
        out, errout = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(errout):
            rc = bcr.main(["collect", "--url", "https://gitcode.com/o/r/pull/1"])
    finally:
        bcr.default_runner = original
    check("main collect unlinked issue exit 4", rc, 4)
    check_true("main collect prints error", "未关联 issue" in errout.getvalue(), errout.getvalue())


def test_resolve_linked_issues_auth_error():
    section("resolve_linked_issues auth failure raises")
    body = "修复 https://gitcode.com/o/a/issues/1"
    for label, response in [
        (
            "partial json",
            (
                4,
                json.dumps(
                    [{"html_url": "https://gitcode.com/o/a/issues/1"}],
                    ensure_ascii=False,
                ),
                "auth required",
            ),
        ),
        ("no json", (4, "", "auth required")),
    ]:
        runner = FakeRunner({"api repos/o/r/pulls/5/issues": response})
        warnings = []
        try:
            bcr.resolve_linked_issues("o/r", 5, body, runner, warnings)
        except bcr.GitcodeAuthError as exc:
            check_true(f"{label} raises GitcodeAuthError", True)
            check_true(
                f"{label} no fallback warning",
                warnings == [],
                str(warnings),
            )
        except bcr.BcrError as exc:
            check_true(
                f"{label} raises GitcodeAuthError", False, type(exc).__name__
            )
        else:
            check_true(f"{label} raises GitcodeAuthError", False, "no exception")

    runner = FakeRunner({"api repos/o/r/pulls/5/issues": (1, "", "server error")})
    warnings = []
    issues = bcr.resolve_linked_issues("o/r", 5, body, runner, warnings)
    check(
        "ordinary GitcodeError still falls back to PR body",
        [(item["repo"], item["number"]) for item in issues],
        [("o/a", 1)],
    )
    check_true(
        "ordinary GitcodeError adds fallback warning",
        any("回退解析 PR 描述" in warning for warning in warnings),
        str(warnings),
    )


def test_resolve_linked_issues_fallback_formats():
    section("resolve_linked_issues fallback formats")
    responses = {"api repos/o/r/pulls/5/issues": _json([])}
    runner = FakeRunner(responses)
    warnings = []
    body = (
        "修复 https://gitcode.com/o/a/issues/1\n"
        "关联 Cangjie/cangjie_compiler#1483，另见 #7 与 ＃8；\n"
        "排除 a#9 与 foo#10，重复 https://gitcode.com/o/a/issues/1 "
        "与 Cangjie/cangjie_compiler#1483"
    )
    issues = bcr.resolve_linked_issues("o/r", 5, body, runner, warnings)
    check(
        "fallback formats order",
        [(item["repo"], item["number"]) for item in issues],
        [
            ("o/a", 1),
            ("Cangjie/cangjie_compiler", 1483),
            ("o/r", 7),
            ("o/r", 8),
        ],
    )
    check(
        "fallback formats urls",
        [item["url"] for item in issues],
        [
            "https://gitcode.com/o/a/issues/1",
            "https://gitcode.com/Cangjie/cangjie_compiler/issues/1483",
            "https://gitcode.com/o/r/issues/7",
            "https://gitcode.com/o/r/issues/8",
        ],
    )
    check_true(
        "fallback formats warning",
        any("回退解析" in w for w in warnings),
        str(warnings),
    )


def test_collect_multiple_linked_issues_merges_families():
    section("collect merges PR families of all linked issues")
    compat = _compat_comment(214517399, "2026-12-28T15:11:08+08:00")
    responses = {
        "pr view 100 -R o/main --comments --json": _json(
            _pr_json(100, "o/main", "fix", "linked issues", [compat])
        ),
        "api repos/o/main/pulls/100/issues": _json(
            [
                {"html_url": "https://gitcode.com/o/main/issues/1"},
                {"html_url": "https://gitcode.com/o/main/issues/2"},
            ]
        ),
        "issue view 1 -R o/main --comments --json": _json(
            _issue_json(1, "o/main", "main issue", "body")
        ),
        "issue prs 1 -R o/main --json": _json(
            [
                {"html_url": "https://gitcode.com/o/main/merge_requests/100"},
                {"html_url": "https://gitcode.com/o/test/merge_requests/101"},
            ]
        ),
        "issue prs 2 -R o/main --json": _json(
            [
                {"html_url": "https://gitcode.com/o/other/merge_requests/102"},
                {"html_url": "https://gitcode.com/o/main/merge_requests/100"},
                {"html_url": "https://gitcode.com/o/test/merge_requests/101"},
            ]
        ),
        "pr view 101 -R o/test --comments --json": _json(
            _pr_json(101, "o/test", "test", "test", [])
        ),
        "pr view 102 -R o/other --comments --json": _json(
            _pr_json(102, "o/other", "other", "other", [])
        ),
        "pr diff 100 -R o/main": (0, "diff 100", ""),
        "pr diff 101 -R o/test": (0, "diff 101", ""),
        "pr diff 102 -R o/other": (0, "diff 102", ""),
    }
    runner = FakeRunner(responses)
    target = bcr.parse_target("https://gitcode.com/o/main/pull/100")
    evidence = bcr.collect(target, runner=runner)
    check("multi issue primary issue", evidence["issue"]["number"], 1)
    check("multi issue linked count", len(evidence["linked_issues"]), 2)
    check(
        "multi issue family order",
        [(p["repo"], p["number"]) for p in evidence["pr_family"]],
        [("o/main", 100), ("o/test", 101), ("o/other", 102)],
    )
    check_true(
        "multi issue merge warning",
        any("已合并全部 issue 的 PR 族" in w for w in evidence["warnings"]),
        str(evidence["warnings"]),
    )
    evidence_schema = json.loads(bcr.EVIDENCE_SCHEMA.read_text(encoding="utf-8"))
    check(
        "multi issue evidence matches schema",
        bcr.schema_errors(evidence, evidence_schema),
        [],
    )

    fail_secondary = dict(responses)
    fail_secondary["issue prs 2 -R o/main --json"] = (1, "", "secondary failed")
    evidence = bcr.collect(
        bcr.parse_target("https://gitcode.com/o/main/pull/100"),
        runner=FakeRunner(fail_secondary),
    )
    check(
        "secondary issue failure keeps primary family",
        [(p["repo"], p["number"]) for p in evidence["pr_family"]],
        [("o/main", 100), ("o/test", 101)],
    )
    check_true(
        "secondary issue failure warning",
        any("issue 2" in w or "o/main#2" in w for w in evidence["warnings"]),
        str(evidence["warnings"]),
    )

    fail_primary = dict(responses)
    fail_primary["issue prs 1 -R o/main --json"] = (1, "", "primary failed")
    try:
        bcr.collect(
            bcr.parse_target("https://gitcode.com/o/main/pull/100"),
            runner=FakeRunner(fail_primary),
        )
    except bcr.GitcodeError:
        print("  ok   primary issue failure raises GitcodeError")
    else:
        check_true("primary issue failure raises GitcodeError", False, "no exception")


def test_partial_auth_failure_raises():
    section("allow_partial exit 4 is auth failure")
    issue_url = "https://gitcode.com/Cangjie/cangjie_compiler/issues/1483"
    responses = _responses_for_pr_family()
    responses["issue view 1483 -R Cangjie/cangjie_compiler --comments --json"] = (
        4,
        json.dumps(
            _issue_json(1483, "Cangjie/cangjie_compiler", "[Bug]: aarch64 HFA", "issue body"),
            ensure_ascii=False,
        ),
        "auth required",
    )
    runner = FakeRunner(responses)
    try:
        bcr.collect(bcr.parse_target(issue_url), runner=runner)
    except bcr.GitcodeError as exc:
        check_true("issue view rc4 raises GitcodeError", True)
        check_true(
            "issue view rc4 message mentions auth/exit4",
            "鉴权失败" in str(exc) and "exit 4" in str(exc),
            str(exc),
        )
    else:
        check_true("issue view rc4 raises GitcodeError", False, "no exception")

    original = bcr.default_runner
    bcr.default_runner = runner
    try:
        out, errout = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(errout):
            rc = bcr.main(["collect", "--url", issue_url])
    finally:
        bcr.default_runner = original
    check("issue view rc4 main exit 1", rc, 1)

    responses_pr = _responses_for_pr_family()
    responses_pr["pr view 2673 -R Cangjie/cangjie_compiler --comments --json"] = (
        4,
        json.dumps(
            _pr_json(2673, "Cangjie/cangjie_compiler", "fix", "", []),
            ensure_ascii=False,
        ),
        "auth required",
    )
    try:
        bcr.collect(
            bcr.parse_target("https://gitcode.com/Cangjie/cangjie_compiler/pull/2673"),
            runner=FakeRunner(responses_pr),
        )
    except bcr.GitcodeError as exc:
        check_true("input PR view rc4 raises GitcodeError", True)
        check_true("input PR view rc4 message", "鉴权失败" in str(exc), str(exc))
    else:
        check_true("input PR view rc4 raises GitcodeError", False, "no exception")

    responses_family = _responses_for_pr_family()
    responses_family["pr view 3048 -R Cangjie/cangjie_test --comments --json"] = (
        4,
        json.dumps(
            _pr_json(3048, "Cangjie/cangjie_test", "test", "", []),
            ensure_ascii=False,
        ),
        "auth required",
    )
    try:
        bcr.collect(bcr.parse_target(issue_url), runner=FakeRunner(responses_family))
    except bcr.GitcodeError as exc:
        check_true("family PR view rc4 raises GitcodeError", True)
        check_true("family PR view rc4 message", "鉴权失败" in str(exc), str(exc))
    else:
        check_true("family PR view rc4 raises GitcodeError", False, "no exception")

    responses_warn = _responses_for_pr_family()
    responses_warn["issue view 1483 -R Cangjie/cangjie_compiler --comments --json"] = (
        1,
        json.dumps(
            _issue_json(1483, "Cangjie/cangjie_compiler", "[Bug]: aarch64 HFA", "issue body"),
            ensure_ascii=False,
        ),
        "transient warning",
    )
    evidence = bcr.collect(
        bcr.parse_target(issue_url), runner=FakeRunner(responses_warn)
    )
    check_true(
        "non-auth partial failure warns",
        any("issue 评论部分获取失败" in w for w in evidence["warnings"]),
        str(evidence["warnings"]),
    )


def test_render_code_fence_hardening():
    section("render adapts code fence length")
    schema = bcr.load_schema()
    app = _load_example()
    example = app["adaptation_guide"]["examples"][0]
    example["language"] = "markdown"

    code3 = "示例：\n```cangjie\nlet x = 1\n```\n结束"
    example["code"] = code3
    rendered = bcr.render_application(app, schema)
    block3 = f"#### {example['title']}\n\n````markdown\n{code3}\n````"
    check_true("code with 3 backticks uses 4-fence", block3 in rendered, rendered)

    code4 = "嵌套 ```` 终点"
    example["code"] = code4
    rendered = bcr.render_application(app, schema)
    block4 = f"#### {example['title']}\n\n`````markdown\n{code4}\n`````"
    check_true("code with 4 backticks uses 5-fence", block4 in rendered, rendered)


def test_workspace_output_dir():
    section("workdir resolves dot-dir and <issueN|prN> path")
    issue_url = "https://gitcode.com/Cangjie/cangjie_compiler/issues/1483"
    pr_url = "https://gitcode.com/Cangjie/cangjie_compiler/merge_requests/2673"

    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp)
        out = bcr.resolve_workspace_output_dir(bcr.parse_target(issue_url), ws)
        check("creates .local when no dot-dir", out, ws.resolve() / ".local" / "cangjie-bcr" / "issue1483")
        check_true("creates output dir", out.is_dir())

        ws2 = Path(tmp) / "w2"
        ws2.mkdir()
        (ws2 / ".agents").mkdir()
        (ws2 / ".agent").mkdir()
        out = bcr.resolve_workspace_output_dir(bcr.parse_target(pr_url), ws2)
        check("prefers .agents over .agent", out, ws2.resolve() / ".agents" / "cangjie-bcr" / "pr2673")
        check_true("does not create .local when dot-dir exists", not (ws2 / ".local").exists())

        ws3 = Path(tmp) / "w3"
        ws3.mkdir()
        (ws3 / ".agent").mkdir()
        out = bcr.resolve_workspace_output_dir(bcr.parse_target(issue_url), ws3)
        check("falls back to .agent", out, ws3.resolve() / ".agent" / "cangjie-bcr" / "issue1483")

        ws4 = Path(tmp) / "w4"
        ws4.mkdir()
        (ws4 / ".local").mkdir()
        (ws4 / ".agents").mkdir()
        out = bcr.resolve_workspace_output_dir(bcr.parse_target(pr_url), ws4)
        check("prefers .local", out, ws4.resolve() / ".local" / "cangjie-bcr" / "pr2673")

        ws5 = Path(tmp) / "w5"
        ws5.mkdir()
        (ws5 / ".local").write_text("not a dir", encoding="utf-8")
        (ws5 / ".agents").mkdir()
        out = bcr.resolve_workspace_output_dir(bcr.parse_target(issue_url), ws5)
        check(
            "skips non-directory .local and uses .agents",
            out,
            ws5.resolve() / ".agents" / "cangjie-bcr" / "issue1483",
        )
        check_true(".local file untouched", (ws5 / ".local").is_file())

        ws6 = Path(tmp) / "w6"
        ws6.mkdir()
        (ws6 / ".local").write_text("not a dir", encoding="utf-8")
        out_buf6, err_buf6 = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out_buf6), contextlib.redirect_stderr(err_buf6):
            rc6 = bcr.main(["workdir", "--url", issue_url, "--workspace", str(ws6)])
        check("non-directory .local only fails with exit 2", rc6, 2)
        check_true(
            "non-directory .local error explains conflict",
            "已存在但不是目录" in err_buf6.getvalue(),
            err_buf6.getvalue(),
        )

        batch = Path(tmp) / "batch"
        batch.mkdir()
        out_buf, err_buf = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
            rc = bcr.main(
                ["workdir", "--url", pr_url, "--workspace", str(batch)]
            )
        check("workdir CLI exit 0", rc, 0)
        reported = Path(out_buf.getvalue().strip())
        check(
            "workdir CLI prints created path",
            reported.resolve(),
            batch.resolve() / ".local" / "cangjie-bcr" / "pr2673",
        )
        check_true("workdir CLI creates path", reported.is_dir())


def test_adaptation_trace_fields_and_ir_pkg_warnings():
    section("adaptation optional source/context and record.<pkg> warnings")
    schema = bcr.load_schema()
    base = _load_example()

    with_trace = copy.deepcopy(base)
    with_trace["adaptation_guide"]["examples"][0]["source"] = "PR #3048 trace-source-marker.cj"
    with_trace["adaptation_guide"]["behavior_changes"][0]["context"] = "trace-context-marker --target aarch64-linux-gnu"
    errors, warnings = bcr.validate_application(with_trace, schema=schema)
    check("optional source/context validate", errors, [])
    check_true(
        "optional source/context emit no extra package warning",
        not any("包前缀" in w for w in warnings),
        str(warnings),
    )
    rendered = bcr.render_application(with_trace, schema)
    check_true("source not rendered", "trace-source-marker.cj" not in rendered)
    check_true("context not rendered", "trace-context-marker --target aarch64-linux-gnu" not in rendered)

    blank_source = copy.deepcopy(base)
    blank_source["adaptation_guide"]["examples"][0]["source"] = "   "
    errors, _ = bcr.validate_application(blank_source, schema=schema)
    check_true(
        "blank examples.source rejected",
        any("examples[1].source" in e and "空白" in e for e in errors),
        str(errors),
    )

    blank_context = copy.deepcopy(base)
    blank_context["adaptation_guide"]["behavior_changes"][0]["context"] = "   "
    errors, _ = bcr.validate_application(blank_context, schema=schema)
    check_true(
        "blank behavior_changes.context rejected",
        any("behavior_changes[1].context" in e and "空白" in e for e in errors),
        str(errors),
    )

    for bad_label, mutator, expected_key in (
        ("empty source", lambda a: a["adaptation_guide"]["examples"][0].update({"source": ""}), "examples[1].source"),
        ("non-string source", lambda a: a["adaptation_guide"]["examples"][0].update({"source": 123}), "examples[1].source"),
        ("extra example prop", lambda a: a["adaptation_guide"]["examples"][0].update({"extra": "x"}), "examples[1].extra"),
        ("empty context", lambda a: a["adaptation_guide"]["behavior_changes"][0].update({"context": ""}), "behavior_changes[1].context"),
        ("non-string context", lambda a: a["adaptation_guide"]["behavior_changes"][0].update({"context": 123}), "behavior_changes[1].context"),
        ("extra change prop", lambda a: a["adaptation_guide"]["behavior_changes"][0].update({"extra": "x"}), "behavior_changes[1].extra"),
    ):
        bad = copy.deepcopy(base)
        mutator(bad)
        bad_errors, _ = bcr.validate_application(bad, schema=schema)
        check_true(
            f"{bad_label} rejected",
            any(expected_key in e for e in bad_errors),
            str(bad_errors),
        )

    non_ir = copy.deepcopy(base)
    non_ir["adaptation_guide"]["examples"] = [
        {"title": "demo", "language": "cangjie", "code": "struct Record { var field: Int64 = 0 }"}
    ]
    non_ir["adaptation_guide"]["behavior_changes"] = [
        {
            "scenario": "field",
            "phase": "编译",
            "before": "访问 record.field: 编译通过",
            "after": "访问 record.name: 编译报错",
        }
    ]
    errors, warnings = bcr.validate_application(non_ir, schema=schema)
    check("non-IR record.field text passes", errors, [])
    check_true(
        "non-IR record.field emits no pkg warning",
        not any("包前缀" in w for w in warnings),
        str(warnings),
    )

    stdlib_ir = copy.deepcopy(non_ir)
    stdlib_ir["adaptation_guide"]["behavior_changes"] = [
        {
            "scenario": "stdlib",
            "phase": "编译",
            "before": 'call void @f(%"record.std.core:String"* ...)',
            "after": 'call void @f(%"record.stdx.encoding:Json"* ...)',
        }
    ]
    errors, warnings = bcr.validate_application(stdlib_ir, schema=schema)
    check("stdlib/stdx IR passes", errors, [])
    check_true(
        "stdlib/stdx IR emits no pkg warning",
        not any("包前缀" in w for w in warnings),
        str(warnings),
    )

    import_ir = copy.deepcopy(non_ir)
    import_ir["adaptation_guide"]["examples"] = [
        {"title": "imp", "language": "cj", "code": "import mylib.sub.*\n\nmain() {}"}
    ]
    import_ir["adaptation_guide"]["behavior_changes"] = [
        {
            "scenario": "imp",
            "phase": "编译",
            "before": 'call void @f(%"record.mylib.sub:Foo"* ...)',
            "after": 'call void @f(%"record.mylib.sub:Foo"* ...)',
        }
    ]
    errors, warnings = bcr.validate_application(import_ir, schema=schema)
    check("imported package IR passes", errors, [])
    check_true(
        "imported package emits no pkg warning",
        not any("包前缀" in w for w in warnings),
        str(warnings),
    )

    macro_pkg = copy.deepcopy(non_ir)
    macro_pkg["adaptation_guide"]["examples"] = [
        {"title": "macro", "language": "Cangjie", "code": "macro package my_macro\n\npublic macro M(x: Int64) { x }"}
    ]
    macro_pkg["adaptation_guide"]["behavior_changes"] = [
        {
            "scenario": "macro",
            "phase": "编译",
            "before": '%"record.my_macro:Foo"*',
            "after": '%"record.my_macro:Foo"*',
        }
    ]
    errors, warnings = bcr.validate_application(macro_pkg, schema=schema)
    check("macro package matches record.my_macro", errors, [])
    check_true(
        "macro package emits no pkg warning",
        not any("包前缀" in w for w in warnings),
        str(warnings),
    )

    pub_macro_pkg = copy.deepcopy(macro_pkg)
    pub_macro_pkg["adaptation_guide"]["examples"][0]["code"] = (
        "public macro package a.b\n\npublic macro M(x: Int64) { x }"
    )
    pub_macro_pkg["adaptation_guide"]["behavior_changes"][0]["before"] = '%"record.a.b:Foo"*'
    pub_macro_pkg["adaptation_guide"]["behavior_changes"][0]["after"] = '%"record.a.b:Foo"*'
    errors, warnings = bcr.validate_application(pub_macro_pkg, schema=schema)
    check("public macro package a.b matches", errors, [])
    check_true(
        "public macro package a.b emits no pkg warning",
        not any("包前缀" in w for w in warnings),
        str(warnings),
    )

    commented_pkg = copy.deepcopy(non_ir)
    commented_pkg["adaptation_guide"]["examples"] = [
        {
            "title": "comments",
            "language": "cangjie",
            "code": (
                "// package fake1\n"
                "/* outer /* nested */\npackage fake2\n*/\n"
                'let s = """\npackage fake3\n"""\n'
                'let r1 = #"\nsay "hi\npackage fake4\n"#\n'
                "let r2 = '''\npackage fake5\n'''\n"
                'let ch = r\'"\'\n'
                "@C\nstruct Foo { var x: Int64 = 0 }"
            ),
        }
    ]
    commented_pkg["adaptation_guide"]["behavior_changes"] = [
        {
            "scenario": "default",
            "phase": "编译",
            "before": '%"record.default:Foo"*',
            "after": '%"record.default:Foo"*',
        }
    ]
    errors, warnings = bcr.validate_application(commented_pkg, schema=schema)
    check("commented/string package lines ignored", errors, [])
    check_true(
        "commented/string package emits no pkg warning",
        not any("包前缀" in w for w in warnings),
        str(warnings),
    )

    check(
        "raw string/rune/group import/private import extraction",
        bcr._extract_cj_example_packages(
            'let s = #"\nsay "hi\npackage fake\n"#\n'
            "let c = r'\"'\n"
            "package `real_pkg`\n"
            "private import foo.bar.*\n"
            "import {a.b.C, d.e.*}\n"
        ),
        {"real_pkg", "foo", "foo.bar", "a", "a.b", "a.b.C", "d", "d.e"},
    )
    check(
        "one-sided backtick package not matched",
        bcr._extract_cj_example_packages("package `foo.bar\n"),
        {"default"},
    )

    before_only_ir = copy.deepcopy(non_ir)
    before_only_ir["adaptation_guide"]["examples"] = [
        {"title": "demo", "language": "cangjie", "code": "@C\nstruct Foo { var x: Int64 = 0 }"}
    ]
    before_only_ir["adaptation_guide"]["behavior_changes"] = [
        {
            "scenario": "Foo",
            "phase": "编译",
            "before": '%"record.default:Foo"*',
            "after": "[3 x double]",
        }
    ]
    errors, warnings = bcr.validate_application(before_only_ir, schema=schema)
    check("before-only record IR passes", errors, [])
    check_true(
        "before-only record IR emits no pkg warning",
        not any("包前缀" in w for w in warnings),
        str(warnings),
    )

    diff_pkg = copy.deepcopy(base)
    diff_pkg["adaptation_guide"]["behavior_changes"][0]["before"] = '%"record.default:Foo"*'
    diff_pkg["adaptation_guide"]["behavior_changes"][0]["after"] = '%"record.test:Foo"*'
    errors, warnings = bcr.validate_application(diff_pkg, schema=schema)
    check("different before/after pkg passes without errors", errors, [])
    check_true(
        "different before/after pkg warns",
        any("before 与 after 使用了不同的包前缀" in w for w in warnings),
        str(warnings),
    )

    implicit_default_mismatch = copy.deepcopy(base)
    implicit_default_mismatch["adaptation_guide"]["examples"] = [
        {"title": "demo", "language": "cangjie", "code": "@C\nstruct Foo { var x: Int64 = 0 }"}
    ]
    implicit_default_mismatch["adaptation_guide"]["behavior_changes"] = [
        {
            "scenario": "Foo",
            "phase": "编译",
            "before": 'call void @f(%"record.test:Foo"* ...)',
            "after": 'call void @f(%"record.test:Foo"* ...)',
        }
    ]
    errors, warnings = bcr.validate_application(implicit_default_mismatch, schema=schema)
    check("implicit default vs test pkg passes without errors", errors, [])
    check_true(
        "implicit default vs test pkg warns",
        any("行为对比表 IR 中的包前缀" in w and "test" in w for w in warnings),
        str(warnings),
    )

    explicit_test_match = copy.deepcopy(implicit_default_mismatch)
    explicit_test_match["adaptation_guide"]["examples"][0]["code"] = (
        "package test\n\n@C\nstruct Foo { var x: Int64 = 0 }"
    )
    errors, warnings = bcr.validate_application(explicit_test_match, schema=schema)
    check("explicit package test matches record.test", errors, [])
    check_true(
        "explicit package test emits no pkg warning",
        not any("包前缀" in w for w in warnings),
        str(warnings),
    )

    default_match = copy.deepcopy(implicit_default_mismatch)
    default_match["adaptation_guide"]["behavior_changes"][0]["before"] = 'call void @f(%"record.default:Foo"* ...)'
    default_match["adaptation_guide"]["behavior_changes"][0]["after"] = 'call void @f(%"record.default:Foo"* ...)'
    errors, warnings = bcr.validate_application(default_match, schema=schema)
    check("implicit default matches record.default", errors, [])
    check_true(
        "implicit default emits no pkg warning",
        not any("包前缀" in w for w in warnings),
        str(warnings),
    )


def test_parse_diff_files_and_collect():
    section("parse_diff_files and pr_family[].diff_files")
    git_diff = "\n".join(
        [
            "diff --git a/src/a.cpp b/src/a.cpp",
            "--- a/src/a.cpp",
            "+++ b/src/a.cpp",
            "diff --git a/old/name.cj b/new/name.cj",
            "similarity index 90%",
            "rename from old/name.cj",
            "rename to new/name.cj",
            "diff --git a/dir with space/f.txt b/dir with space/f.txt",
            "new file mode 100644",
            "--- /dev/null",
            "+++ b/dir with space/f.txt",
            "diff --git a/old name.cj b/new name.cj",
            "similarity index 88%",
            "rename from old name.cj",
            "rename to new name.cj",
            'diff --git "a/\\344\\270\\255\\346\\226\\207.cj" "b/\\344\\270\\255\\346\\226\\207.cj"',
            'diff --git "a/a\\"b.cj" "b/a\\"b.cj"',
            "diff --git a/img/logo.png b/img/logo.png",
            "Binary files /dev/null and b/img/logo.png differ",
            "diff --git a/src/a.cpp b/src/a.cpp",
            "diff --git a/deleted file.txt b/deleted file.txt",
            "deleted file mode 100644",
            "--- a/deleted file.txt",
            "+++ /dev/null",
        ]
    )
    check(
        "parse_diff_files git headers dedup ordered",
        bcr.parse_diff_files(git_diff),
        [
            "src/a.cpp",
            "new/name.cj",
            "dir with space/f.txt",
            "new name.cj",
            "中文.cj",
            'a"b.cj',
            "img/logo.png",
            "deleted file.txt",
        ],
    )
    check(
        "parse_diff_files handles CRLF and header-only space path",
        bcr.parse_diff_files(
            "diff --git a/my dir/only mode.cj b/my dir/only mode.cj\r\nold mode 100644\r\nnew mode 100755\r\n"
        ),
        ["my dir/only mode.cj"],
    )

    plus_only = "\n".join(
        [
            "--- a/foo.cj\t2026-12-28 10:00:00 +0800",
            "+++ b/foo.cj\t2026-12-28 10:00:00 +0800",
            "@@ -1,5 +1,5 @@",
            "--- a/fake.cj",
            "+++ b/fake.cj",
            "--- a/fake_del.cj",
            "+++ /dev/null",
            "--- /dev/null",
            "+++ b/fake_add.cj",
            " ctx",
            " ctx2",
            "--- /dev/null",
            "+++ b/bar.cj",
            "--- a/gone.cj",
            "+++ /dev/null",
            "--- /dev/null",
            '+++ "b/with space/baz.cj"',
        ]
    )
    check(
        "parse_diff_files fallback paired headers ignores hunk pairs",
        bcr.parse_diff_files(plus_only),
        ["foo.cj", "bar.cj", "gone.cj", "with space/baz.cj"],
    )
    check(
        "parse_diff_files invalid octal escape does not crash",
        bcr.parse_diff_files(
            'diff --git "a/\\400.cj" "b/\\400.cj"\nold mode 100644\nnew mode 100755\n'
        ),
        ["\\400.cj"],
    )
    check("parse_diff_files no headers", bcr.parse_diff_files("plain text diff"), [])
    check("parse_diff_files empty and None", (bcr.parse_diff_files(""), bcr.parse_diff_files(None)), ([], []))

    responses = _responses_for_pr_family()
    responses["pr diff 2673 -R Cangjie/cangjie_compiler"] = (
        0,
        "diff --git a/src/CodeGen/CJNative/CJNativeCGCFFI.cpp b/src/CodeGen/CJNative/CJNativeCGCFFI.cpp\n+ IsHomogeneousAggregate",
        "",
    )
    responses["pr diff 3048 -R Cangjie/cangjie_test"] = (
        0,
        "diff --git a/testsuites/LLT/foreign011.cj b/testsuites/LLT/foreign011.cj\n+ foreign011.cj",
        "",
    )
    evidence = bcr.collect(
        bcr.parse_target("https://gitcode.com/Cangjie/cangjie_compiler/pull/2673"),
        runner=FakeRunner(responses),
    )
    check(
        "collect extracts diff_files for compiler PR",
        evidence["pr_family"][0]["diff_files"],
        ["src/CodeGen/CJNative/CJNativeCGCFFI.cpp"],
    )
    check(
        "collect extracts diff_files for test PR",
        evidence["pr_family"][1]["diff_files"],
        ["testsuites/LLT/foreign011.cj"],
    )
    check_true(
        "collect preserves changed_files as integer",
        type(evidence["pr_family"][0]["changed_files"]) is int,
    )
    evidence_schema = json.loads(bcr.EVIDENCE_SCHEMA.read_text(encoding="utf-8"))
    check("collect with diff_files matches schema", bcr.schema_errors(evidence, evidence_schema), [])


def main() -> int:
    test_parse_target()
    test_conclusion_candidates()
    test_collect_pr_input()
    test_collect_issue_input()
    test_collect_fallback_body()
    test_collect_missing_conclusion()
    test_required_fields_and_strict_cli()
    test_collect_cli_exit4_writes_out()
    test_unlinked_issue_returns_4()
    test_resolve_linked_issues_auth_error()
    test_resolve_linked_issues_fallback_formats()
    test_collect_multiple_linked_issues_merges_families()
    test_partial_auth_failure_raises()
    test_render_code_fence_hardening()
    test_workspace_output_dir()
    test_validate_and_render_example()
    test_change_type_consistency_warnings()
    test_validate_rejects_bad_input()
    test_related_prs_field()
    test_validate_schema_nested_violations()
    test_evidence_guardrails()
    test_reason_necessity_contract()
    test_adaptation_trace_fields_and_ir_pkg_warnings()
    test_parse_diff_files_and_collect()
    test_change_type_detail_rules()
    test_schema_contract()
    test_schema_errors_generic()
    print()
    if FAILED:
        print(f"FAILED: {len(FAILED)} check(s)")
        for item in FAILED:
            print(f"  - {item}")
        return 1
    print("ALL PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
