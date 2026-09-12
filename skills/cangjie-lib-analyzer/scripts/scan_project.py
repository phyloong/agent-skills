#!/usr/bin/env python3
"""仓颉项目初扫：产出 meta.json 草稿。只读。

用法：python scan_project.py <PROJECT_PATH> [-o OUTPUT.json]
产物：JSON 写入 OUTPUT（默认 stdout）。这是草稿——AI 拿到后须按
references/discovery.md 做语义补充，并复核 scan_warnings 中列出的截断/异常。
"""
import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

EXCLUDE = {".git", "target", "build", "node_modules", "oh_modules", ".hvigor"}

# [dependencies] 内的已知"值键"，多行 inline table 时不应当作依赖名
DEP_VALUE_KEYS = {"version", "path", "git", "branch", "commit-id", "commitid",
                  "module-path", "organization", "output-type"}


def run(cmd, cwd):
    try:
        return subprocess.check_output(
            cmd, cwd=cwd, stderr=subprocess.DEVNULL, text=True
        ).strip()
    except Exception:
        return ""


def find_roots(path):
    """返回所有含 cjpm.toml 的目录（含工作区根与成员模块）。"""
    roots = []
    for dirpath, dirnames, filenames in os.walk(path):
        dirnames[:] = [d for d in dirnames if d not in EXCLUDE]
        if "cjpm.toml" in filenames:
            roots.append(dirpath)
    return roots


def package_section(text):
    """切出 [package] 表的行区间，避免跨表误抓同名字段。"""
    lines = text.splitlines()
    start, end = None, len(lines)
    for i, line in enumerate(lines):
        if start is None and re.match(r"^\s*\[package\]\s*$", line):
            start = i + 1
        elif start is not None and re.match(r"^\s*\[", line):
            end = i
            break
    return lines[start:end] if start is not None else []


def parse_cjpm(p, warnings):
    text = Path(p).read_text(encoding="utf-8", errors="ignore")
    section = package_section(text)

    def grab(key):
        for line in section:
            m = re.match(rf"^\s*{re.escape(key)}\s*=\s*\"([^\"]*)\"", line)
            if m:
                return m.group(1)
        return ""

    # schema 键名与 cjpm.toml 字段名的映射（name→lib_name，cjc-version→cangjie_version）
    meta = {
        "lib_name": grab("name"),
        "cangjie_version": grab("cjc-version"),
        "version": grab("version"),
        "description": grab("description"),
        "output_type": grab("output-type"),
        "src_dir": grab("src-dir"),
    }

    deps = []
    in_deps = False
    depth = 0  # 多行 inline table 内的行不算新依赖
    for line in text.splitlines():
        if depth > 0:
            depth += line.count("{") - line.count("}")
            continue
        if re.match(r"^\s*\[dependencies\]", line):
            in_deps = True
            continue
        if in_deps and line.strip().startswith("["):
            in_deps = False
        if not in_deps:
            continue
        m = re.match(r"^\s*([\w-]+)\s*=", line)
        if m:
            if m.group(1).lower() in DEP_VALUE_KEYS:
                continue  # 上一个依赖的 inline table 续行
            deps.append(m.group(1))
            depth = line.count("{") - line.count("}")
    meta["deps"] = deps

    if not meta.get("name"):
        warnings.append(f"{p}: [package].name 未解析到（可能为 [workspace] 根）")
    return meta


def collect(root, predicate, limit, warnings, label):
    """按谓词收集文件；目录命中（examples/ 等）整目录计入。"""
    out, truncated = [], False
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in EXCLUDE]
        rel_dir = Path(dirpath).relative_to(root).as_posix()
        dir_hit = predicate(rel_dir + "/")
        for f in filenames:
            if dir_hit or predicate(f):
                out.append(str(Path(dirpath) / f))
                if len(out) >= limit:
                    truncated = True
                    break
        if truncated:
            break
    if truncated:
        warnings.append(f"{label} 截断于 {limit} 项，结果不完整，须按 discovery.md 补扫")
    return out


def main():
    parser = argparse.ArgumentParser(description="仓颉项目初扫（只读，产出 meta.json 草稿）")
    parser.add_argument("project", help="项目路径")
    parser.add_argument("-o", "--output", help="输出 JSON 文件路径（默认 stdout）")
    args = parser.parse_args()

    if sys.stdout.encoding and sys.stdout.encoding.lower() not in ("utf-8", "utf8"):
        sys.stdout.reconfigure(encoding="utf-8")

    project = Path(args.project).resolve()
    if not project.exists():
        print(json.dumps({"error": f"path not found: {project}"}))
        sys.exit(1)

    warnings = []
    roots = find_roots(project)
    if not roots:
        roots = [str(project)]

    # 多 cjpm.toml：优先最深的作为主根（工作区根是 [workspace] 表），全量保留
    roots.sort(key=lambda p: p.count(os.sep), reverse=True)
    root = Path(roots[0])
    if len(roots) > 1:
        warnings.append(f"发现 {len(roots)} 个 cjpm.toml，主根取 {root}，全部根：{roots}")

    cjpm = root / "cjpm.toml"
    meta = {
        "lib_name": "",
        "version": "",
        "commit": run(["git", "rev-parse", "HEAD"], root),
        "tag": run(["git", "describe", "--tags", "--always"], root),
        "cangjie_version": "",
        "repo_url": run(["git", "config", "--get", "remote.origin.url"], root),
        "license": "",
        "project_root": str(root),
        "project_form": "standalone",
        "cjpm_roots": roots,
        "source_roots": [],
        "source_files": [],
        "doc_paths": [],
        "test_paths": [],
        "example_paths": [],
        "deps": [],
        "build_system": "cjpm" if cjpm.exists() else "unknown",
        "output_type": "",
        "src_dir": "",
        "public_entry": "",
        "version_conflicts": [],
        "candidate_web_sources": [],
        "scan_warnings": warnings,
        "scanned_at": datetime.now(timezone.utc).isoformat(),
    }

    if cjpm.exists():
        meta.update(parse_cjpm(cjpm, warnings))

    # license：cjpm.toml 无此字段，从 LICENSE 文件探测
    for name in ("LICENSE", "LICENSE.txt", "LICENSE.md", "COPYING"):
        if (root / name).exists():
            meta["license"] = name
            break

    # 源码根：由 src-dir 推导（混编模块通常 src/main/cangjie）
    src_dir = meta.get("src_dir") or "src"
    src_root = root / src_dir
    if src_root.is_dir():
        meta["source_roots"] = sorted({str(f.parent) for f in src_root.rglob("*.cj")})

    meta["source_files"] = collect(root, lambda n: n.endswith(".cj"), 500, warnings, "source_files")
    meta["doc_paths"] = collect(root, lambda n: bool(re.search(r"(readme|changelog|release)|\.md$", n, re.I)),
                                100, warnings, "doc_paths")
    meta["test_paths"] = collect(root, lambda n: n.endswith("_test.cj") or bool(re.search(r"(^|/)tests?/", n)),
                                 200, warnings, "test_paths")
    meta["example_paths"] = collect(root, lambda n: bool(re.search(r"example|sample|demo", n, re.I)),
                                    100, warnings, "example_paths")

    # 混编形态识别
    if list(root.glob("**/build-profile.json5")) and (root / "src/main/cangjie").is_dir():
        meta["project_form"] = "harmonyos-mixed"

    payload = json.dumps(meta, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(payload + "\n", encoding="utf-8")
        print(f"written: {args.output}", file=sys.stderr)
    else:
        print(payload)


if __name__ == "__main__":
    main()
