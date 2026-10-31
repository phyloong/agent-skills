#!/usr/bin/env python3
"""DevEco Studio plugin compatibility doctor — CLI entry point.

Scans user-installed plugins, judges each against the installed IDE build,
resolves the newest marketplace version that fits both that build and this
host's OS/arch, and can install it.

Subcommands:
    scan         local-only: what is installed and is it compatible
    plan         scan + marketplace lookup, produce an action plan
    install      apply a plan (downloads, verifies, backs up, replaces)
    rollback     restore plugin dirs from a backup taken by install
    post-check   grep the current session's IDE log for plugin load failures
    self-test    run the offline contract test (no IDE, no network)

Design: this module only orchestrates. Pure decisions live in compat.py,
machine paths in ide.py, HTTP in market.py, filesystem mutation in installer.py,
presentation in report.py. See references/ for the verified API contract.
"""

import argparse
import json
import sys
from pathlib import Path

import compat
import ide
import installer
import market
import report


def _force_utf8_streams():
    """Keep redirected output encodable on Windows.

    A real Windows console is already UTF-8 (PEP 528), but redirected output
    uses the locale codepage, where '⚠' and '—' raise UnicodeEncodeError mid
    report. Only non-tty streams are reconfigured, so console output is left to
    the interpreter.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            if not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


_force_utf8_streams()


def build_plan(ide_info, config_dir, only=None, timeout=25):
    """Scan locally, resolve each plugin on the marketplace, decide the action."""
    loaded = report.loaded_lists(ide_info, config_dir)
    scan_result = ide.scan(ide_info, config_dir, only=only, loaded=loaded)
    build = compat.parse_ver(ide_info["build_num"])
    bundled_ids = set(scan_result.get("bundled_ids") or [])
    bundled_cache = {}
    actions = []
    errors = []

    for row in scan_result["plugins"]:
        target = None
        if not row.get("xml_id"):
            status, action = compat.decide_status(None, row.get("version"), None)
            row.update(status=status, action=action, target=None, market_id=None)
            actions.append(row)
            continue

        # Cross-check the install dir before the marketplace. A user-directory
        # copy of a bundled plugin is a residue, and asking the marketplace
        # about it produces a confidently wrong "self-compiled plugin" verdict.
        bundled = None
        if row["xml_id"] in bundled_ids:
            if row["xml_id"] not in bundled_cache:
                bundled_cache[row["xml_id"]] = ide.bundled_meta(
                    ide_info, row["xml_id"], assume_present=True)
            bundled = bundled_cache[row["xml_id"]]
            row["bundled_meta"] = bundled
            status, action = compat.decide_status(
                row.get("compatible"), row.get("version"), None,
                bundled=bundled, loaded=row.get("loaded"))
            row.update(status=status, action=action, target=None, market_id=None)
            actions.append(row)
            continue

        try:
            info = market.lookup(row["xml_id"], timeout=timeout)
        except Exception as e:
            errors.append("%s: 市场查询失败 (%s)" % (row["xml_id"], e))
            row.update(status="lookup-failed", market_id=None, target=None,
                       action="市场查询失败，保留现状")
            actions.append(row)
            continue

        if not info or not info.get("id"):
            status, action = compat.decide_status(
                row.get("compatible"), row.get("version"), None, on_market=False)
            row.update(status=status, market_id=None, target=None, action=action)
            actions.append(row)
            continue

        row["market_id"] = info["id"]
        row["market_name"] = info.get("name")
        try:
            found, meta = market.find_best(info["id"], build, timeout=timeout)
        except Exception as e:
            errors.append("%s: 版本列表查询失败 (%s)" % (row["xml_id"], e))
            row.update(status="lookup-failed", target=None, action="市场版本列表查询失败，保留现状")
            actions.append(row)
            continue

        row["history_truncated"] = not meta.get("exhausted", True)
        if found:
            target = {
                "update_id": found["id"],
                "version": found.get("version"),
                "since": found.get("since"),
                "until": found.get("until"),
                "file": found.get("file"),
                "url": market.download_url(found),
            }
        row["target"] = target
        status, action = compat.decide_status(row.get("compatible"), row.get("version"), target)
        row.update(status=status, action=action)
        actions.append(row)

    return {
        "ide": ide_info,
        "config": str(config_dir),
        "build": scan_result["build"],
        "build_short": scan_result["build_short"],
        "host": {"os": compat.host_os(), "arch": compat.host_arch()},
        "actions": actions,
        "errors": errors,
        "scan": scan_result,
    }


def _emit(text, out):
    if out:
        Path(out).expanduser().write_text(text + "\n", encoding="utf-8")
        print("已写入 %s" % out)
    else:
        print(text)


def _parse_only(value):
    if not value:
        return None
    return {x.strip() for x in value.split(",") if x.strip()}


def cmd_scan(args, ide_info, config_dir):
    loaded = report.loaded_lists(ide_info, config_dir)
    data = ide.scan(ide_info, config_dir, only=_parse_only(args.only), loaded=loaded)
    if args.json:
        payload = {"ide": ide_info, "config": str(config_dir),
                   "host": {"os": compat.host_os(), "arch": compat.host_arch()}, "scan": data}
        _emit(json.dumps(payload, ensure_ascii=False, indent=2), args.out)
        return 0
    lines = ["DevEco Studio %s  build=%s  (%s/%s)" % (
        ide_info.get("version") or "?", data["build_short"], compat.host_os(), compat.host_arch()),
        "插件目录: %s" % data["plugins_dir"], ""]
    suffix = "，日志确认" if data["loaded_known"] else "（未读到最近一次启动的加载列表）"
    lines.append("共 %d 个插件目录，%d 个生效%s。" % (data["total"], data["effective"], suffix))
    if data["incompatible"]:
        lines.append("")
        lines.append("声明区间不兼容 %d 个（含自带同 id 的残留副本）："
                     % len(data["incompatible"]))
        for r in data["incompatible"]:
            tags = []
            if r.get("bundled"):
                tags.append("与 IDE 自带插件同 id")
            if r.get("enabled") is False:
                tags.append("已禁用")
            lines.append("  ⚠ %-32s %s  (%s ~ %s)  %s%s" % (
                r["name"], r.get("version") or "?", r.get("since") or "—",
                r.get("until") or "无上限", r["reason"],
                "  [%s]" % "，".join(tags) if tags else ""))
    if data["unknown"]:
        lines.append("")
        lines.append("无法识别 %d 个：%s" % (len(data["unknown"]), ", ".join(r["dir_name"] for r in data["unknown"])))
    disabled = [r for r in data["plugins"] if r.get("enabled") is False]
    if disabled:
        lines.append("")
        lines.append("已禁用 %d 个：%s" % (
            len(disabled), "，".join("%s（%s）" % (r["name"], r.get("xml_id") or r["dir_name"])
                                    for r in disabled)))
    if args.loaded and data["loaded_known"]:
        lines.append("")
        lines.append("运行层（最近一次启动，来自 %s）：" % Path(data["loaded_source"]).name)
        for r in data["plugins"]:
            off = "（已禁用）" if r.get("enabled") is False else ""
            lines.append("  [%-8s] %s%s %s" % (
                report.LOADED_LABEL.get(r.get("loaded"), "—"), r["name"], off,
                r.get("version") or ""))
    elif not data["loaded_known"]:
        lines.append("")
        lines.append("提示：日志里没有 Loaded custom/bundled plugins 列表，"
                     "生效数只能按去重计算。")
    _emit("\n".join(lines), args.out)
    return 0


def cmd_plan(args, ide_info, config_dir):
    data = build_plan(ide_info, config_dir, only=_parse_only(args.only), timeout=args.timeout)
    text = json.dumps(data, ensure_ascii=False, indent=2) if args.json else report.render_markdown(data)
    _emit(text, args.out)
    return 0


def cmd_install(args, ide_info, config_dir):
    data = build_plan(ide_info, config_dir, only=_parse_only(args.only), timeout=args.timeout)
    todo = [a for a in data["actions"] if a.get("status") in compat.ACTIONABLE]
    if not args.dry_run and not args.yes:
        print(report.render_markdown(data))
        print("")
        print("即将安装 %d 个插件。确认请重跑并加 --yes，或先用 --dry-run 预览。" % len(todo))
        return 1
    installer.install(data, compat.parse_ver(ide_info["build_num"]),
                      dry=args.dry_run, include_disabled=args.include_disabled)
    return 0


def cmd_rollback(args, ide_info, config_dir):
    cache = ide.cache_root()
    if args.backup:
        backup = Path(args.backup).expanduser()
    else:
        available = installer.list_backups(cache)
        if not available:
            raise SystemExit("没有可用备份：%s" % (cache / "backup"))
        backup = available[0]
    plugins_dir = Path(config_dir) / "plugins"
    names = sorted(p.name for p in backup.iterdir() if p.is_dir())
    print("备份: %s" % backup)
    print("将还原 %d 个插件目录到 %s：%s" % (len(names), plugins_dir, ", ".join(names)))
    if not args.dry_run and not args.yes:
        print("")
        print("确认请重跑并加 --yes，或先用 --dry-run 预览。")
        return 1
    installer.rollback(plugins_dir, backup, cache_root=cache, dry=args.dry_run)
    return 0


def _hit_tag(hit):
    tags = []
    if hit.get("baseline") == "new":
        tags.append("新增")
    elif hit.get("baseline") == "existing":
        tags.append("既存")
    tags.append(report.SEVERITY_LABEL.get(hit["severity"], hit["severity"]))
    return "[%s]" % "/".join(tags)


def cmd_post_check(args, ide_info, config_dir):
    rows = ide.scan(ide_info, config_dir)["plugins"]
    user_ids = {r["xml_id"] for r in rows if r.get("xml_id")}
    res = report.post_check(ide_info, config_dir, all_logs=args.all_logs, user_ids=user_ids)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    print("检查日志文件：")
    for f in res["checked"]:
        start = res["window_from"].get(f)
        print("  - %s%s" % (f, "（从第 %s 行起）" % start if start else ""))
    print("")

    hits = res["hits"]
    if not hits:
        print("未发现插件加载异常。")
        return 0

    counts = report.summarise(hits)
    print("按级别统计（共 %d 条%s）：" % (
        len(hits), "" if res["baseline_available"] else "，日志里没有上一会话基线"))
    for sev in report.SEVERITY_ORDER:
        c = counts[sev]
        split = ""
        if res["baseline_available"]:
            split = "（新增 %d / 既存 %d）" % (c["new"], c["existing"])
        print("  %s %d 条%s" % (report.SEVERITY_LABEL[sev], c["total"], split))

    # Only load/dependency failures can justify a rollback. Deprecation
    # warnings are counted, then left alone unless --all-hits is requested.
    blocking = [h for h in hits
                if h["severity"] in report.BLOCKING_SEVERITIES
                and h["user_plugin"] is not False]
    if blocking:
        print("")
        print("需关注的加载异常 %d 条：" % len(blocking))
        for h in blocking:
            print("  %s:%s  %s  %s" % (
                Path(h["log"]).name, h["line"], _hit_tag(h), h["text"]))

    noise = [h for h in hits if h["user_plugin"] is False]
    if noise:
        ids = sorted({h["plugin"] for h in noise if h["plugin"]})
        print("")
        print("另有 %d 条来自内置/平台插件，与用户插件安装无关（%s）。"
              % (len(noise), ", ".join(ids) if ids else "无插件标记"))

    if args.all_hits:
        print("")
        print("全部命中：")
        for h in hits:
            print("  %s:%s  %s  %s" % (
                Path(h["log"]).name, h["line"], _hit_tag(h), h["text"]))

    print("")
    if report.needs_rollback(hits):
        print("如确认由本次安装导致，可运行: doctor.py rollback --yes")
    elif blocking:
        print("以上加载异常在本次安装前已存在（既存），暂不建议回滚。")
    else:
        print("没有会阻止插件加载的命中；弃用告警不会改变运行行为。")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="DevEco Studio 插件兼容性检查与升级")
    ap.add_argument("command",
                    choices=["scan", "plan", "install", "rollback", "post-check", "self-test"])
    ap.add_argument("--ide", help="DevEco Studio 安装路径")
    ap.add_argument("--config", help="配置目录（含 plugins/）")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--out", help="把报告写到文件")
    ap.add_argument("--only", help="只处理指定插件（逗号分隔 xmlId 或目录名）")
    ap.add_argument("--yes", action="store_true", help="确认执行 install / rollback")
    ap.add_argument("--dry-run", action="store_true", help="只打印计划，不动文件")
    ap.add_argument("--include-disabled", action="store_true", help="连已禁用的插件一起升级")
    ap.add_argument("--backup", help="rollback 时指定备份目录（默认取最新）")
    ap.add_argument("--loaded", action="store_true",
                    help="scan 时逐行列出最近一次启动的实际加载方（用户插件/IDE 自带/未加载）")
    ap.add_argument("--all-logs", action="store_true", help="post-check 时连同其他版本的日志一起查")
    ap.add_argument("--all-hits", action="store_true", help="post-check 时逐条展开所有级别（含弃用告警与内置插件）")
    ap.add_argument("--timeout", type=int, default=25)
    args = ap.parse_args(argv)

    # Deliberately before IDE discovery: the self-test must work on a machine
    # with neither an installed IDE nor a usable system Python alias.
    if args.command == "self-test":
        import test_compat
        return test_compat.main()

    ide_info = ide.find_ide(args.ide)
    config_dir = ide.find_config(ide_info, args.config)
    if config_dir is None:
        raise SystemExit("未找到 DevEco Studio 配置目录（可用 --config 指定）")

    handlers = {
        "scan": cmd_scan,
        "plan": cmd_plan,
        "install": cmd_install,
        "rollback": cmd_rollback,
        "post-check": cmd_post_check,
    }
    return handlers[args.command](args, ide_info, config_dir)


if __name__ == "__main__":
    sys.exit(main())
