#!/usr/bin/env python3
"""离线自测 pr-comment.py 的解析 / 格式化契约，外加 get_pr_info.py 的字段归一。

不联网、不需要 GitCode Token、不需要安装 requests：
pr-comment.py 在函数内延迟导入 requests，get_pr_info.py 是顶层导入，本文件在 [10] 段临时 stub 掉它。
改动任一脚本之后跑一遍，能立刻发现"文档写的格式"和"脚本认识的格式"是否又漂移。

用法:
    python3 scripts/test_parse.py
"""

import importlib.util
import sys
from pathlib import Path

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
check("问题 1 文件路径", issues[0]["file_path"] == "src/a.c", repr(issues[0]["file_path"]))
check("问题 1 行号", issues[0]["line_number"] == 5, repr(issues[0]["line_number"]))
check("范围行号取首行 + 记录末行",
      issues[1]["line_number"] == 10 and issues[1].get("line_range_end") == 14,
      repr((issues[1]["line_number"], issues[1].get("line_range_end"))))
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
check("全角冒号仍能取到路径", i3[0]["file_path"] == "src/a.c", repr(i3[0]["file_path"]))
check("全角冒号仍能取到行号", i3[0]["line_number"] == 5, repr(i3[0]["line_number"]))
r = REPORT.replace("```c:src/a.c#L5", "```c: src/a.c#L5")
i4, _ = pc.parse_review_report(r)
check("冒号后空格已 strip", i4[0]["file_path"] == "src/a.c", repr(i4[0]["file_path"]))

print(NL + "[4] 风险等级缺失")
i5, _ = pc.parse_review_report(REPORT.replace("**风险等级**: 高", ""))
check("仍识别出 2 个问题块", len(i5) == 2, "got " + str(len(i5)))
check("risk_level 为空串而不是报错", i5[0]["risk_level"] == "", repr(i5[0]["risk_level"]))

print(NL + "[5] 一个章节都没有（标题写错）")
i6, o6 = pc.parse_review_report("## 随便写点什么" + NL + NL + "没有章节标题")
check("解析结果为空（交由调用方告警）", i6 == [] and o6 == "")

print(NL + "[6] 行级评论体格式")
body = pc.format_issue_comment(issues[0])
check("标题提权为 ## ⚠️", body.startswith("## ⚠️ 空指针未检查"), body[:40])
check("风险等级全角冒号 + 颜色", "**风险等级**：🔴 高" in body)
check("代码块原样保留", "```c:src/a.c#L5" in body)
check("不出现重复分隔线", "---" + NL + "---" not in body)
check("默认不带尾部标识", "自动化代码审查工具" not in body)
check("默认不以分隔线结尾", not body.rstrip().endswith("---"))
signed = pc.format_issue_comment(issues[0], sign=True)
check("--sign 时才追加标识", signed.rstrip().endswith("*此评论由自动化代码审查工具生成*"))

print(NL + "[7] --dry-run 不发请求")
pc.DRY_RUN = True
ok = pc.post_comment_to_gitcode("o", "r", "1", "body", "tok", path="src/a.c", position=5)
check("单条 dry-run 返回成功", ok is True)
s, f = pc.publish_review_comments("o", "r", "1", "tok", REPORT)
check("2 行级 + 1 整体 = 3 条", (s, f) == (3, 0), str(s) + "/" + str(f))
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

sys.modules.setdefault("requests", _types.ModuleType("requests"))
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

print()
if FAILED:
    print("FAILED " + str(len(FAILED)) + " case(s):")
    for name in FAILED:
        print("  - " + name)
    sys.exit(1)
print("ALL PASS")
