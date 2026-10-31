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
    scan_result = ide.scan(ide_info, config_dir, only=only)
    build = compat.parse_ver(ide_info["build_num"])
    actions = []
    errors = []

    for row in scan_result["plugins"]:
        target = None
        if not row.get("xml_id"):
            status, action = compat.decide_status(None, row.get("version"), None)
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
            row.update(status="not-on-market", market_id=None, target=None,
                       action="市场上找不到该插件（自编译/企业内部分发），无法自动升级")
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
    data = ide.scan(ide_info, config_dir, only=_parse_only(args.only))
    if args.json:
        payload = {"ide": ide_info, "config": str(config_dir),
                   "host": {"os": compat.host_os(), "arch": compat.host_arch()}, "scan": data}
        _emit(json.dumps(payload, ensure_ascii=False, indent=2), args.out)
        return 0
    lines = ["DevEco Studio %s  build=%s  (%s/%s)" % (
        ide_info.get("version") or "?", data["build_short"], compat.host_os(), compat.host_arch()),
        "插件目录: %s" % data["plugins_dir"], ""]
    lines.append("共 %d 个用户插件，%d 个不兼容：" % (data["total"], len(data["incompatible"])))
    for r in data["incompatible"]:
        lines.append("  ⚠ %-32s %s  (%s ~ %s)  %s" % (
            r["name"], r.get("version") or "?", r.get("since") or "—",
            r.get("until") or "无上限", r["reason"]))
    if data["unknown"]:
        lines.append("")
        lines.append("无法识别 %d 个：%s" % (len(data["unknown"]), ", ".join(r["dir_name"] for r in data["unknown"])))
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

    actionable = [h for h in res["hits"] if h["user_plugin"] is not False]
    noise = [h for h in res["hits"] if h["user_plugin"] is False]
    if actionable:
        print("发现 %d 条可疑的插件加载异常：" % len(actionable))
        for h in actionable:
            print("  %s:%s  %s" % (Path(h["log"]).name, h["line"], h["text"]))
        print("")
        print("如确认由本次安装导致，可运行: doctor.py rollback --yes")
    elif not res["hits"]:
        print("未发现插件加载异常。")

    if noise:
        ids = sorted({h["plugin"] for h in noise if h["plugin"]})
        print("另有 %d 条来自内置/平台插件，与用户插件安装无关（%s）。"
              % (len(noise), ", ".join(ids) if ids else "无插件标记"))
        if args.all_hits:
            for h in noise:
                print("  %s:%s  %s" % (Path(h["log"]).name, h["line"], h["text"]))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="DevEco Studio 插件兼容性检查与升级")
    ap.add_argument("command", choices=["scan", "plan", "install", "rollback", "post-check"])
    ap.add_argument("--ide", help="DevEco Studio 安装路径")
    ap.add_argument("--config", help="配置目录（含 plugins/）")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--out", help="把报告写到文件")
    ap.add_argument("--only", help="只处理指定插件（逗号分隔 xmlId 或目录名）")
    ap.add_argument("--yes", action="store_true", help="确认执行 install / rollback")
    ap.add_argument("--dry-run", action="store_true", help="只打印计划，不动文件")
    ap.add_argument("--include-disabled", action="store_true", help="连已禁用的插件一起升级")
    ap.add_argument("--backup", help="rollback 时指定备份目录（默认取最新）")
    ap.add_argument("--all-logs", action="store_true", help="post-check 时连同其他版本的日志一起查")
    ap.add_argument("--all-hits", action="store_true", help="post-check 时连内置插件的告警也逐条列出")
    ap.add_argument("--timeout", type=int, default=25)
    args = ap.parse_args(argv)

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
