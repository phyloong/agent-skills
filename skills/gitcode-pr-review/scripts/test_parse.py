#!/usr/bin/env python3
"""离线自测 pr-comment.py 的解析 / 格式化契约，外加 get_pr_info.py 的字段归一。

不联网、不需要 GitCode Token、不需要安装 requests：
pr-comment.py 在函数内延迟导入 requests，get_pr_info.py 是顶层导入，本文件在 [10] 段临时 stub 掉它。
改动任一脚本之后跑一遍，能立刻发现"文档写的格式"和"脚本认识的格式"是否又漂移。

用法:
    python3 scripts/test_parse.py
"""

import contextlib
import importlib.util
import io
import os
import re
import subprocess
import sys
from pathlib import Path

# 脚本同目录的共享模块（gitcode_common）需要能被子进程/importlib 加载
sys.path.insert(0, str(Path(__file__).parent))
import gitcode_common  # noqa: E402

# pr-comment.py 走延迟导入，这里不需要 stub；get_pr_info.py 的 stub 放在 [10] 段内，作用域最小

NL = chr(10)
FAILED = []


def load_pc():
    target = Path(__file__).with_name("pr-comment.py")
    spec = importlib.util.spec_from_file_location("pr_comment", target)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pc = load_pc()


def check(label, ok, detail=""):
    if ok:
        print("  PASS  " + label)
    else:
        print("  FAIL  " + label + ("  -> " + detail if detail else ""))
        FAILED.append(label)


REPORT = """## PR #1 代码审查报告

### [!] PR 描述分析

**声称的修改点**:
1. 加空指针检查 - [OK] 已实现

---

### [-] 潜在问题

#### 1. 空指针未检查

```c:src/a.c#L5
if (p == nullptr) return -1;
```

**风险等级**: 高

**问题描述**:
仅记录日志就返回。

**建议**:
改为 abort()。

---

#### 2. 初始化竞态

```c:src/b.c#L10-L14
initialized = true;
```

**风险等级**: 中

**问题描述**:
非原子写入。

**建议**:
改用原子变量。

---

### [*] 改进建议

1. 补充文档

---

### [!] 总体评价

| 维度 | 评分 |
|------|------|
| 安全性 | 3/5 |
"""


print("[1] report-template.md 原样报告（含 [!] 总体评价）")
issues, overall = pc.parse_review_report(REPORT)
check("解析出 2 个问题", len(issues) == 2, "got " + str(len(issues)))
check("问题 1 文件路径", issues[0]["code"].path == "src/a.c", repr(issues[0]["code"].path))
check("问题 1 行号", issues[0]["code"].start == 5, repr(issues[0]["code"].start))
check("范围行号取首行 + 记录末行",
      issues[1]["code"].start == 10 and issues[1]["code"].end == 14,
      repr((issues[1]["code"].start, issues[1]["code"].end)))
check("location 拼出路径 + 区间", issues[1]["code"].location == "src/b.c#L10-L14",
      repr(issues[1]["code"].location))
check("范围锚点算挂上了（GitCode 取首行即可）", issues[1]["code"].anchored)
check("风险等级解析", issues[0]["risk_level"] == "高", repr(issues[0]["risk_level"]))
check("整体评论含 💡 改进建议", "### 💡 改进建议" in overall)
check("整体评论含 📊 总体评价（[!] 回归用例）", "### 📊 总体评价" in overall, overall[:60])
suggest_part = overall.split("### 📊")[0]
check("总体评价未被并入改进建议", "总体评价" not in suggest_part)
check("残留的 [!] 标记已被改写掉", "[!]" not in overall)
check("章节之间没有多余分隔线", "---" + NL + NL + "### 📊" not in overall)
stray_rules = [ln for ln in overall.splitlines() if ln.strip() == "---"]
check("报告自带的分隔线已被剥离", stray_rules == [], str(stray_rules))

print(NL + "[2] 章节标题的三种等价写法")
for label, sug, ev in [
    ("emoji 前缀", "### 💡 改进建议", "### ✅ 总体评价"),
    ("无前缀", "### 改进建议", "### 总体评价"),
    ("[✓] 前缀", "### [*] 改进建议", "### [✓] 总体评价"),
]:
    r = REPORT.replace("### [*] 改进建议", sug).replace("### [!] 总体评价", ev)
    i2, o2 = pc.parse_review_report(r)
    check(label + " 仍解析出 2 个问题", len(i2) == 2, "got " + str(len(i2)))
    check(label + " 两个章节都被识别",
          "### 💡 改进建议" in o2 and "### 📊 总体评价" in o2, o2[:60])

print(NL + "[3] 代码块 header 的写法容错")
r = REPORT.replace("```c:src/a.c#L5", "```c：src/a.c#L5")
i3, _ = pc.parse_review_report(r)
check("全角冒号仍能取到路径", i3[0]["code"].path == "src/a.c", repr(i3[0]["code"].path))
check("全角冒号仍能取到行号", i3[0]["code"].start == 5, repr(i3[0]["code"].start))
r = REPORT.replace("```c:src/a.c#L5", "```c: src/a.c#L5")
i4, _ = pc.parse_review_report(r)
check("冒号后空格已 strip", i4[0]["code"].path == "src/a.c", repr(i4[0]["code"].path))

print(NL + "[4] 风险等级缺失")
i5, _ = pc.parse_review_report(REPORT.replace("**风险等级**: 高", ""))
check("仍识别出 2 个问题块", len(i5) == 2, "got " + str(len(i5)))
check("risk_level 为空串而不是报错", i5[0]["risk_level"] == "", repr(i5[0]["risk_level"]))

print(NL + "[5] 一个章节都没有（标题写错）")
i6, o6 = pc.parse_review_report("## 随便写点什么" + NL + NL + "没有章节标题")
check("解析结果为空（交由调用方告警）", i6 == [] and o6 == "")

print(NL + "[6] 锚定到行的评论体（常态）")
body = pc.format_issue_comment(issues[0])
check("首行是整行加粗的「等级圆点 · 标题」",
      body.startswith("**🔴 · 空指针未检查**"), body[:40])
check("首行不再是标题层级", not body.startswith("#"), body[:20])
check("等级只出现一次，不再单列一行", "风险等级" not in body, body)
check("锚定后不复述代码（评论上方就是 diff）", "```" not in body, body)
check("层级顺序：标题 -> 问题描述 -> 建议",
      body.index("空指针未检查") < body.index("**问题描述**") < body.index("**建议**"), body)
check("不出现重复分隔线", "---" + NL + "---" not in body)
check("默认不带尾部标识", "自动化代码审查工具" not in body)
check("默认不以分隔线结尾", not body.rstrip().endswith("---"))
signed = pc.format_issue_comment(issues[0], sign=True)
check("--sign 时才追加标识", signed.rstrip().endswith("*此评论由自动化代码审查工具生成*"))

print(NL + "[6b] 挂不到行时（整体评论）才补相关代码")
check("范围锚点也不补相关代码（R5 的评论体级断言）",
      "```" not in pc.format_issue_comment(issues[1]), pc.format_issue_comment(issues[1]))
free = dict(issues[0], code=issues[0]["code"]._replace(start=None, end=None))
free_body = pc.format_issue_comment(free)
check("无行号 -> 保留相关代码", "```c" + NL in free_body, free_body)
check("fence 已去掉 path#L 元数据", "```c:src/a.c" not in free_body, free_body)
check("位置以文字标签保留", "**相关代码**（src/a.c）：" in free_body, free_body)
plain = dict(issues[0], code=pc.CodeRef(None, None, None, "x", "cpp", "```cpp" + NL + "x" + NL + "```"))
check("连路径都没有时标签不带括号", "**相关代码**：" in pc.format_issue_comment(plain), pc.format_issue_comment(plain))
check("标签里的路径不带行号（挂不上行就没有行号）", "#L" not in free_body, free_body)
odd = dict(issues[0], code=pc.CodeRef(None, None, None, "```" + NL + "no close", None, "```" + NL + "no close"))
check("解析不出结构的 fence 原样贴回", "```" + NL + "no close" in pc.format_issue_comment(odd))

print(NL + "[6c] 标题自带 markdown 不破坏外层加粗")
for label, title, expect in [
    ("成对强调被降级", "**init** 竞态", "**🔴 · init 竞态**"),
    ("孤立星号被转义", "char* 溢出", r"**🔴 · char\* 溢出**"),
    ("下划线成对强调被降级", "__hidden__ 字段", "**🔴 · hidden 字段**"),
]:
    hb = pc.format_issue_comment(dict(issues[0], title=title))
    check(label, hb.splitlines()[0] == expect, hb.splitlines()[0])
check("缺风险等级时退化成 ⚪",
      pc.format_issue_comment(dict(issues[0], risk_level="")).startswith("**⚪ · 空指针未检查**"),
      pc.format_issue_comment(dict(issues[0], risk_level=""))[:30])
check("等级配色：高红 / 中黄 / 低蓝",
      pc.RISK_EMOJI == {"高": "🔴", "中": "🟡", "低": "🔵"}, str(pc.RISK_EMOJI))

print(NL + "[6d] 「建议」里的 fence 不算问题代码块")
SUGGEST_ONLY = """### [-] 潜在问题

#### 1. 缺少兜底
**风险等级**: 低
**问题描述**:
没有兜底分支。
**建议**:
加一段：
```c
abort();
```
"""
si, _ = pc.parse_review_report(SUGGEST_ONLY)
check("建议之前的 fence 才算问题代码", len(si) == 1 and not si[0]["code"].raw,
      repr(si[0]["code"]) if si else "no issue")
sb = pc.format_issue_comment(si[0])
check("评论体里的 fence 只出现一次（来自建议）", sb.count("```") == 2, sb)

print(NL + "[6e] c++ / c# 这类语言名不再解析失败")
for lang, path in [("c++", "src/a.cpp"), ("c#", "src/A.cs")]:
    rep = SUGGEST_ONLY.replace("#### 1. 缺少兜底",
        "#### 1. x" + NL + NL + "```" + lang + ":" + path + "#L7" + NL + "code" + NL + "```")
    ei, _ = pc.parse_review_report(rep)
    check(lang + " 能取到路径", ei and ei[0]["code"].path == path, repr(ei[0]["code"]) if ei else "none")
    check(lang + " 能取到行号（可锚定）", ei and ei[0]["code"].start == 7, repr(ei[0]["code"].start) if ei else "none")
    free_e = dict(ei[0], code=ei[0]["code"]._replace(start=None, end=None))
    check(lang + " 重建的 fence 是纯语言名", "```" + lang + NL in pc.format_issue_comment(free_e),
          pc.format_issue_comment(free_e))

print(NL + "[6f] 配色全链路：报告文字 -> 评论体圆点，且与文档一致")
for level, dot in [("高", "🔴"), ("中", "🟡"), ("低", "🔵")]:
    lv_report = SUGGEST_ONLY.replace("**风险等级**: 低", "**风险等级**: " + level)
    li, _ = pc.parse_review_report(lv_report)
    head_line = pc.format_issue_comment(li[0]).splitlines()[0]
    check("报告「" + level + "」-> 评论首行 " + dot, head_line == "**" + dot + " · 缺少兜底**", head_line)

doc_text = (Path(__file__).parent.parent / "references" / "comment-format.md").read_text(encoding="utf-8")
legend = next((ln for ln in doc_text.splitlines() if "圆点即等级" in ln), "")
doc_palette = {level: dot for dot, level in re.findall(r"([🔴🟡🟢🔵⚪]) (高|中|低)", legend)}
check("文档图例与代码配色一致", doc_palette == pc.RISK_EMOJI, str(doc_palette) + " vs " + str(pc.RISK_EMOJI))

print(NL + "[7] --dry-run 不发请求")
pc.DRY_RUN = True
ok = pc.post_comment_to_gitcode("o", "r", "1", "body", "tok", path="src/a.c", position=5)
check("单条 dry-run 返回成功", ok is True)
log_buf = io.StringIO()
with contextlib.redirect_stdout(log_buf):
    s, f = pc.publish_review_comments("o", "r", "1", "tok", REPORT)
log = log_buf.getvalue()
check("2 行级 + 1 整体 = 3 条", (s, f) == (3, 0), str(s) + "/" + str(f))
check("日志写出完整区间并注明首行",
      "src/b.c#L10-L14（自动取首行 L10）" in log, log[-160:])
check("单行锚点的日志不追加区间后缀", "src/a.c#L5（" not in log, log[-160:])
s2, f2 = pc.publish_review_comments("o", "r", "1", "tok", "没有章节")
check("无章节时计入失败，不静默成功", (s2, f2) == (0, 1), str(s2) + "/" + str(f2))
pc.DRY_RUN = False

print(NL + "[8] 问题块序号用中文分隔符")
r = REPORT.replace("#### 1. 空指针未检查", "#### 1。空指针未检查")
r = r.replace("#### 2. 初始化竞态", "#### 2、初始化竞态")
i8, _ = pc.parse_review_report(r)
check("全角句号/顿号编号仍切出 2 个块", len(i8) == 2, "got " + str(len(i8)))
check("标题提取正确", i8[0]["title"] == "空指针未检查", repr(i8[0]["title"]))

print(NL + "[9] 整体评论是可选章节")
EVAL_TABLE = "| 维度 | 评分 |" + NL + "|------|------|" + NL + "| 安全性 | 3/5 |"
placeholder = REPORT.replace("1. 补充文档", "无").replace(EVAL_TABLE, "无")
i9, o9 = pc.parse_review_report(placeholder)
check("两章都是占位 → 不生成整体评论", o9 == "", o9[:60])
check("行级问题不受影响", len(i9) == 2, "got " + str(len(i9)))
only_eval = REPORT.replace("1. 补充文档", "无")
_, o10 = pc.parse_review_report(only_eval)
check("只有总体评价有内容时只保留 📊", "### 💡" not in o10 and "### 📊 总体评价" in o10, o10[:60])
head_only = REPORT.split("### [*] 改进建议")[0]
i11, o11 = pc.parse_review_report(head_only)
check("整节省略 → 没有整体评论", o11 == "", o11[:60])
check("省略后行级问题仍在", len(i11) == 2, "got " + str(len(i11)))
pc.DRY_RUN = True
s3, f3 = pc.publish_review_comments("o", "r", "1", "tok", placeholder)
check("整体评论被跳过时只发行级 2 条", (s3, f3) == (2, 0), str(s3) + "/" + str(f3))
pc.DRY_RUN = False

print(NL + "[10] get_pr_info：真实接口字段归一化")
import types as _types

if "requests" not in sys.modules:
    _stub = _types.ModuleType("requests")

    class _StubHTTPError(Exception):
        def __init__(self, message, response=None):
            super().__init__(message)
            self.response = response

    _stub.exceptions = _types.SimpleNamespace(HTTPError=_StubHTTPError,
                                              RequestException=_StubHTTPError)
    sys.modules["requests"] = _stub
_spec_gi = importlib.util.spec_from_file_location("get_pr_info", Path(__file__).with_name("get_pr_info.py"))
gi = importlib.util.module_from_spec(_spec_gi)
_spec_gi.loader.exec_module(gi)

RAW = {
    "sha": "491b498",
    "filename": "src/CodeGen/EmitGlobalVariableIR.cpp",
    "additions": 35,
    "deletions": 0,
    "patch": {"diff": "@@ -39,10 +39,32 @@", "new_file": False, "renamed_file": False,
              "deleted_file": False, "too_large": False},
}
nf = gi._normalize_file(RAW)
check("dict 形态的 patch 归一成 diff 字符串", isinstance(nf.patch, str) and nf.patch.startswith("@@"), repr(type(nf.patch)))
check("缺 status 字段时判为 modified", nf.status == "modified", repr(nf.status))
check("new_file=True 判为 added",
      gi._normalize_file(dict(RAW, patch=dict(RAW["patch"], new_file=True))).status == "added")
check("deleted_file=True 判为 removed",
      gi._normalize_file(dict(RAW, patch={"deleted_file": True})).status == "removed")
check("patch 为 None 不炸", gi._normalize_file({"filename": "a", "patch": None}).patch is None)

BODY = """### 需求/问题
- 零尺寸全局在 .bss 末尾导致调试器读取失败
-apc=N 会改变分区数量
### 修改类型
* [ ] 新增需求
* [X] 问题修复
* [ ] 文档更新

*请勿修改或删除以下选项内容，请在保存后点击复选框。*
"""
pts = gi.extract_modification_points(BODY)
check("复选框不再被当成修改点", not any("新增需求" in p or "问题修复" in p for p in pts), str(pts))
check("`-apc=N` 不再被当成列表项", not any(p.startswith("apc") for p in pts), str(pts))
check("模板提示语被过滤", not any("请勿修改" in p for p in pts), str(pts))
check("保留真实列表项", any("零尺寸全局" in p for p in pts), str(pts))

print(NL + "[11] 模板里的标题能被解析且不把说明文字带进正文")
tpl = (Path(__file__).parent.parent / "references" / "report-template.md").read_text(encoding="utf-8")
heads = [ln.strip() for ln in tpl.splitlines() if ln.startswith("### ")]
bad = [h for h in heads if "（" in h]
check("模板章节标题不带括号说明", not bad, str(bad))


def _head(name):
    return next(h for h in heads if name in h)


synth = _head("潜在问题") + """

#### 1. t

```c:src/a.c#L5
code
```

**风险等级**: 高

""" + _head("改进建议") + """

- x

""" + _head("总体评价") + """

| 维度 | 评分 |
"""
si, so = pc.parse_review_report(synth)
check("模板标题切出 1 个问题块", len(si) == 1, "got " + str(len(si)))
check("模板标题两章都被识别", "### 💡 改进建议" in so and "### 📊 总体评价" in so, so[:60])
check("模板标题未把括号说明带进正文", "（" not in so, so[:80])

print(NL + "[12] PR 链接拆解：merge_requests / pulls / .git / 查询串")
for url, want in [
    ("https://gitcode.com/Cangjie/cangjie_runtime/merge_requests/1028", ("Cangjie", "cangjie_runtime", 1028)),
    ("https://gitcode.com/Cangjie/cangjie_runtime/pulls/1028", ("Cangjie", "cangjie_runtime", 1028)),
    ("https://gitcode.com/o/r.git/merge_requests/7?tab=files#note_1", ("o", "r", 7)),
    ("gitcode.com/o/r/merge_requests/7/", ("o", "r", 7)),
]:
    check("能拆开 " + url, gi.parse_pr_url(url) == want, repr(gi.parse_pr_url(url)))
try:
    gi.parse_pr_url("https://gitcode.com/o/r/issues/1")
    check("非 PR 链接报错", False)
except ValueError:
    check("非 PR 链接报错", True)

print(NL + "[13] too_large：diff 缺失时显式标记")
tl = gi._normalize_file({"filename": "a.c", "additions": 900, "deletions": 3,
                         "patch": {"diff": None, "too_large": True}})
check("too_large 传进 PRFile", tl.too_large is True, repr(tl.too_large))
check("too_large 时 patch 为空但不炸", tl.patch is None, repr(tl.patch))
check("普通文件 too_large 为 False",
      gi._normalize_file({"filename": "b.c", "patch": {"diff": "x"}}).too_large is False)

print(NL + "[14] token 来源：变量名显式指定 > 默认名单探测")
_keep = {k: os.environ.get(k) for k in gitcode_common.TOKEN_ENV_VARS}
for k in gitcode_common.TOKEN_ENV_VARS:
    os.environ.pop(k, None)
check("全都没有时返回 None", pc.resolve_token() is None)
os.environ["GC_TOKEN"] = "gc"
check("GC_TOKEN 兜底", pc.resolve_token() == "gc")
os.environ["GITCODE_TOKEN"] = "main"
check("GITCODE_TOKEN 优先于 GC_TOKEN", pc.resolve_token() == "main")
check("指定变量名时只认它（不换成 GITCODE_TOKEN）",
      pc.resolve_token("GC_TOKEN") == "gc", repr(pc.resolve_token("GC_TOKEN")))
os.environ["MY_GC_TOKEN"] = "custom"
check("任意自定义变量名可用", pc.resolve_token("MY_GC_TOKEN") == "custom")
check("指定了不存在的变量名返回 None", pc.resolve_token("NO_SUCH_VAR") is None)
check("两个脚本共用同一份 resolve_token（不再各抄一份）",
      gi.resolve_token is pc.resolve_token)
check("两个脚本都支持按变量名解析",
      gi.resolve_token("MY_GC_TOKEN") == "custom" and pc.resolve_token("MY_GC_TOKEN") == "custom")
check("pr-comment 也能拆 PR 链接（--url 用）",
      pc.parse_pr_url("https://gitcode.com/o/r/merge_requests/9") == ("o", "r", 9))
os.environ.pop("MY_GC_TOKEN", None)
for k in gitcode_common.TOKEN_ENV_VARS:
    if _keep.get(k) is None:
        os.environ.pop(k, None)
    else:
        os.environ[k] = _keep[k]

print(NL + "[15] cli 传输：argv 构造与缺 CLI 的失败路径")
argv_inline = pc._cli_comment_argv("o", "r", "7", path="src/a.c", position=5)
check("行级评论带 --path/--position",
      argv_inline[:4] == ["gitcode", "pr", "comment", "7"]
      and argv_inline[-4:] == ["--path", "src/a.c", "--position", "5"], str(argv_inline))
argv_top = pc._cli_comment_argv("o", "r", "7")
check("整体评论不带定位参数", "--path" not in argv_top and "-R" not in argv_top, str(argv_top))
check("正文从 stdin 传入", argv_top[-2:] == ["--body-file", "-"], str(argv_top))

import shutil as _shutil
_which = _shutil.which
_shutil.which = lambda *a, **k: None
pc.TRANSPORT = "cli"
_ok = pc.post_comment_to_gitcode("o", "r", "1", "body", None, path="src/a.c", position=5)
check("未安装 gitcode CLI 时返回失败而不是静默成功", _ok is False)
_shutil.which = _which
pc.TRANSPORT = "api"


class _OkResponse:
    status_code = 200


_orig_api_request = pc.api_request
pc.api_request = lambda *a, **k: _OkResponse()
_ok_rest = pc.post_comment_to_gitcode("o", "r", "1", "body", "tok", path="src/a.c", position=5)
check("REST 分支可调用（无未定义名/未使用变量）", _ok_rest is True)
pc.api_request = _orig_api_request

print(NL + "[16] probe_token.py：只收变量名，未设置时退出码 2，且不回显值")
_probe = Path(__file__).with_name("probe_token.py")
_env = {k: v for k, v in os.environ.items() if k != "NO_SUCH_VAR_XYZ"}
_r = subprocess.run([sys.executable, str(_probe), "NO_SUCH_VAR_XYZ"],
                    capture_output=True, text=True, encoding="utf-8", env=_env, timeout=30)
check("未设置的变量返回 2", _r.returncode == 2, str(_r.returncode) + " " + _r.stdout + _r.stderr)
check("输出说明未设置", "未设置" in _r.stdout, _r.stdout)
_env_empty = dict(_env, EMPTY_TOKEN_XYZ="")
_r3 = subprocess.run([sys.executable, str(_probe), "EMPTY_TOKEN_XYZ"],
                     capture_output=True, text=True, encoding="utf-8", env=_env_empty, timeout=30)
check("变量为空串时同样按未设置处理（返回 2）", _r3.returncode == 2,
      str(_r3.returncode) + " " + _r3.stdout + _r3.stderr)
check("空串也报未设置、不回显值", "未设置" in _r3.stdout and "EMPTY_TOKEN_XYZ=" not in _r3.stdout, _r3.stdout)
_r2 = subprocess.run([sys.executable, str(_probe)],
                     capture_output=True, text=True, encoding="utf-8", env=_env, timeout=30)
check("不带参数返回 2 并给用法", _r2.returncode == 2 and "用法" in _r2.stdout, _r2.stdout)

print(NL + "[17] 鉴权升级与探测分级：头 401 → query 重试；5xx 不判令牌无效")
import types as _types

_calls = []


class _Resp:
    def __init__(self, code):
        self.status_code = code

    def json(self):
        return {"login": "u"}


def _fake_request(method, url, headers=None, timeout=None, params=None, **kw):
    _calls.append(params)
    return _Resp(401) if len(_calls) == 1 else _Resp(200)


class _ReqErr(Exception):
    pass


_fake_requests = _types.ModuleType("requests")
_fake_requests.request = _fake_request
_fake_requests.exceptions = _types.SimpleNamespace(RequestException=_ReqErr)
_prev_requests = sys.modules.get("requests")
sys.modules["requests"] = _fake_requests

_r1 = gitcode_common.api_request("GET", "https://example/x", "tok")
check("401 后带 access_token query 重试", _r1.status_code == 200 and _calls[1] == {"access_token": "tok"}, str(_calls))
check("首次请求不带 query（令牌不进 URL）", _calls[0] is None, str(_calls))

_spec_probe = importlib.util.spec_from_file_location("probe_token", Path(__file__).with_name("probe_token.py"))
prb = importlib.util.module_from_spec(_spec_probe)
_spec_probe.loader.exec_module(prb)

os.environ["PROBE_TEST_TOKEN"] = "tok"
_fake_requests.request = lambda *a, **k: _Resp(200)
check("200 判为可用（0）", prb.probe("PROBE_TEST_TOKEN") == 0)
_fake_requests.request = lambda *a, **k: _Resp(401)
check("401 判为不可用（1）", prb.probe("PROBE_TEST_TOKEN") == 1)
_fake_requests.request = lambda *a, **k: _Resp(503)
check("5xx 判为无法判定（3），不误判令牌失效", prb.probe("PROBE_TEST_TOKEN") == 3)
os.environ.pop("PROBE_TEST_TOKEN", None)

_fake_requests.request = lambda *a, **k: _Resp(401)
try:
    gi._get_json("https://example/x")
    _err = ""
except Exception as e:
    _err = str(e)
check("HTTP 错误信息只留状态码，不含 URL/令牌", _err.strip() == "HTTP 401", _err)


def _boom(*a, **k):
    raise _ReqErr("https://example/x?access_token=tok")


_fake_requests.request = _boom
try:
    gitcode_common.api_request("GET", "https://example/x", "tok")
    _net = ""
except _ReqErr as e:
    _net = str(e)
check("网络错误信息也不带 URL/令牌", "access_token" not in _net and "example" not in _net, _net)


class _Timeout(_ReqErr):
    pass


def _boom_timeout(*a, **k):
    raise _Timeout("https://example/x?access_token=tok")


_fake_requests.request = _boom_timeout
try:
    gitcode_common.api_request("GET", "https://example/x", "tok")
    _typed = False
except _Timeout as e:
    _typed = "access_token" not in str(e)
check("清洗消息但保留异常类型（Timeout 仍可捕获）", _typed)

_calls.clear()
_fake_requests.request = _fake_request
gitcode_common.api_request("GET", "https://example/x", "tok", params={"path": "a"})
check("首次请求保留调用方 params", _calls[0] == {"path": "a"}, str(_calls))
check("回退请求在原有 params 上追加 access_token",
      _calls[1] == {"path": "a", "access_token": "tok"}, str(_calls))

if _prev_requests is None:
    sys.modules.pop("requests", None)
else:
    sys.modules["requests"] = _prev_requests

print(NL + "[18] 报告里没有可发布章节时，不再先要令牌")
_env2 = {k: v for k, v in os.environ.items()
         if k not in ("GITCODE_TOKEN", "GC_TOKEN", "GITCODE_ACCESS_TOKEN")}
_r18 = subprocess.run(
    [sys.executable, str(Path(__file__).with_name("pr-comment.py")),
     "-c", "没有章节", "--parse-report", "--transport", "api",
     "--url", "https://gitcode.com/o/r/merge_requests/1"],
    capture_output=True, text=True, encoding="utf-8", env=_env2, timeout=30)
check("先报无章节，而不是要令牌",
      "未从报告中解析到任何可发布章节" in _r18.stdout and "需要令牌" not in _r18.stdout,
      (_r18.stdout + _r18.stderr)[-300:])

_r18b = subprocess.run(
    [sys.executable, str(Path(__file__).with_name("pr-comment.py")),
     "-c", "### 潜在问题" + NL + NL + "#### 1. x" + NL,
     "--parse-report", "--transport", "api",
     "--url", "https://gitcode.com/o/r/merge_requests/1"],
    capture_output=True, text=True, encoding="utf-8", env=_env2, timeout=30)
check("有章节但没令牌时才提示要令牌",
      "需要令牌" in _r18b.stdout, (_r18b.stdout + _r18b.stderr)[-300:])

print()
if FAILED:
    print("FAILED " + str(len(FAILED)) + " case(s):")
    for name in FAILED:
        print("  - " + name)
    sys.exit(1)
print("ALL PASS")
