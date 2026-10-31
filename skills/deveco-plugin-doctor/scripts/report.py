"""Markdown report rendering and post-install log inspection."""

import re

import compat
import ide

# A plugin that failed to load leaves one of these in idea.log.
FAIL_PATTERNS = (
    "PluginException",
    "Failed to load plugin",
    "Cannot load plugin",
    "NoClassDefFoundError",
    "UnsupportedClassVersionError",
    "Plugin is missing required",
)

# JetBrains logs the session banner on every start; everything before the last
# one is history, and reporting it after a fresh install is a false positive.
SESSION_MARKERS = ("IDE: DevEco Studio (build", "AppStarter - IDE:")

# Many `PluginException` lines are deprecation notices from platform/bundled
# plugins (`Migrate X to ProjectActivity [Plugin: com.intellij]`). They fire on
# every start regardless of what the user installed, so they must not be
# presented as install regressions.
PLUGIN_TAG = re.compile(r"\[Plugin:\s*([\w.\-]+)\]")


def window_start(lines):
    """Index of the last session banner, or 0 when the log has none."""
    for i in range(len(lines) - 1, -1, -1):
        if any(m in lines[i] for m in SESSION_MARKERS):
            return i
    return 0


def log_files(ide_info, config_dir, all_logs=False):
    """Logs to inspect, deduplicated, current version first.

    Path layout is platform-dependent (see `ide.log_file`), so it is resolved
    there rather than assembled here.
    """
    data_dir = config_dir.name if config_dir else ide_info.get("data_dir")
    files = []
    primary = ide.log_file(data_dir)
    if primary and primary.is_file():
        files.append(primary)
    if all_logs:
        root = ide.log_root()
        if root.is_dir():
            others = sorted((p for p in root.glob(ide.log_glob()) if p.is_file()),
                            key=lambda p: p.stat().st_mtime, reverse=True)
            files += [p for p in others if p not in files]
    return files


def post_check(ide_info, config_dir, all_logs=False, user_ids=None, max_hits=40):
    """Grep the current session's log for plugin load failures.

    `user_ids` (the xml ids of user-installed plugins) splits the hits into
    regressions worth acting on and background noise from bundled plugins.
    Pass None to skip the split and treat every hit as relevant.
    """
    logs = log_files(ide_info, config_dir, all_logs=all_logs)
    hits = []
    windows = {}
    for log in logs:
        try:
            lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        start = window_start(lines)
        windows[str(log)] = start + 1
        for i in range(start, len(lines)):
            if not any(p in lines[i] for p in FAIL_PATTERNS):
                continue
            text = lines[i].strip()[:400]
            m = PLUGIN_TAG.search(text)
            pid = m.group(1) if m else None
            # Three-way on purpose: an untagged failure cannot be attributed, and
            # `Failed to load plugin X` often carries no tag. Hiding it would be
            # worse than a false alarm, so only a tag matching a *bundled*
            # plugin counts as background noise.
            if pid is None or user_ids is None:
                attribution = None
            else:
                attribution = pid in user_ids
            hits.append({
                "log": str(log),
                "line": i + 1,
                "text": text,
                "plugin": pid,
                "user_plugin": attribution,
            })
            if len(hits) >= max_hits:
                return {"checked": [str(x) for x in logs], "window_from": windows, "hits": hits}
    return {"checked": [str(x) for x in logs], "window_from": windows, "hits": hits}


def render_markdown(data):
    """Human-readable plan. Counts come from the compatibility verdict itself,
    not from status buckets, so the headline can never contradict the rows."""
    out = []
    ide_info = data["ide"]
    out.append("## DevEco Studio 插件兼容性报告")
    out.append("")
    out.append("| 项 | 值 |")
    out.append("|---|---|")
    out.append("| IDE 版本 | %s |" % (ide_info.get("version") or "?"))
    out.append("| Build | `%s`（比较用 `%s`） |" % (ide_info["build_full"], data["build_short"]))
    out.append("| 宿主平台 | %s / %s |" % (data["host"]["os"], data["host"]["arch"]))
    out.append("| 插件目录 | `%s` |" % data["scan"]["plugins_dir"])
    out.append("")

    rows = data["actions"]
    incompatible = [r for r in rows if r.get("compatible") is False]
    outdated = [r for r in rows if r.get("status") == "outdated"]
    out.append("共 %d 个用户插件，**%d 个不兼容**，%d 个可升级。"
               % (len(rows), len(incompatible), len(outdated)))
    out.append("")
    out.append("| 插件 | 本地版本 | 声明区间 | 状态 | 市场最优 | 动作 |")
    out.append("|---|---|---|---|---|---|")
    for r in rows:
        interval = "%s ~ %s" % (r.get("since") or "—", r.get("until") or "无上限")
        target = (r.get("target") or {}).get("version") or "—"
        state = compat.STATUS_LABEL.get(r.get("status"), r.get("status") or "?")
        if r.get("compatible") is False:
            state += " ⚠"
        name = r.get("name") or r.get("xml_id") or r["dir_name"]
        if r.get("enabled") is False:
            name += "（已禁用）"
        out.append("| %s | %s | %s | %s | %s | %s |"
                   % (name, r.get("version") or "—", interval, state, target, r.get("action") or ""))

    truncated = [r for r in rows if r.get("history_truncated")]
    if truncated:
        out.append("")
        out.append("**注意**：以下插件的历史版本列表未取完（已达翻页上限），"
                   "「无兼容版」的结论可能不完整：%s"
                   % ", ".join(r.get("name") or r["xml_id"] for r in truncated))
    if data.get("errors"):
        out.append("")
        out.append("**查询错误**")
        for e in data["errors"]:
            out.append("- %s" % e)
    return "\n".join(out)
