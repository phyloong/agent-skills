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
    "requires plugin",
    "depends on",
)

# Severity is the first thing the report says. Deprecation notices used to be
# lumped in with load failures; three of them then read as three reasons to
# roll back an install that was fine.
SEVERITY_LABEL = {
    "load-failure": "加载失败",
    "missing-dependency": "依赖缺失",
    "deprecation": "弃用告警",
}
SEVERITY_ORDER = ("load-failure", "missing-dependency", "deprecation")
BLOCKING_SEVERITIES = frozenset(("load-failure", "missing-dependency"))

MIGRATE_RE = re.compile(r"Migrate\b.*\bto ProjectActivity", re.I)
DEPRECATED_RE = re.compile(r"deprecat", re.I)
DEPRECATION_RE = re.compile(r"Migrate\b.*\bto ProjectActivity|deprecat", re.I)
DEPENDENCY_RE = re.compile(r"requires plugin|depends on|Plugin is missing required", re.I)
LOAD_FAILURE_RE = re.compile(
    r"Failed to load plugin|Cannot load plugin|NoClassDefFoundError|"
    r"UnsupportedClassVersionError|cannot be loaded", re.I)

# JetBrains logs the session banner on every start; everything before the last
# one is history, and reporting it after a fresh install is a false positive.
SESSION_MARKERS = ("IDE: DevEco Studio (build", "AppStarter - IDE:")

# Many `PluginException` lines are deprecation notices from platform/bundled
# plugins (`Migrate X to ProjectActivity [Plugin: com.intellij]`). They fire on
# every start regardless of what the user installed, so they must not be
# presented as install regressions.
PLUGIN_TAG = re.compile(r"\[Plugin:\s*([\w.\-]+)\]")

# `Loaded custom plugins: Name (1.0), Other (2.0)` and the bundled counterpart.
LOADED_CUSTOM_RE = re.compile(r"Loaded custom plugins:\s*(.*)", re.I)
LOADED_BUNDLED_RE = re.compile(r"Loaded bundled plugins:\s*(.*)", re.I)
LOADED_ENTRY_RE = re.compile(r"([^,]+?)\s*\(([^)]*)\)")


def classify(text):
    """Map one log line to a severity bucket.

    An explicit load failure wins over a generic "deprecated" or "Migrate"
    mention in the same line (`Failed to load plugin X: deprecated API`), or a
    real failure would be demoted to a harmless warning. The `Migrate ...
    ProjectActivity` notice is only a deprecation when no explicit load-failure
    phrase is present; a bare `PluginException: Migrate ...` is the common case
    and stays a deprecation.
    """
    if LOAD_FAILURE_RE.search(text):
        return "load-failure"
    if MIGRATE_RE.search(text):
        return "deprecation"
    if DEPENDENCY_RE.search(text):
        return "missing-dependency"
    if DEPRECATED_RE.search(text):
        return "deprecation"
    return "load-failure"


def is_candidate(line):
    """Would this line be interesting at all?

    Broad patterns catch load failures; a bare "deprecated" line is only kept
    when it carries a `[Plugin: ...]` tag, otherwise the IDE's own deprecated-API
    chatter would bury the real hits.
    """
    if any(p in line for p in FAIL_PATTERNS):
        return True
    return bool(PLUGIN_TAG.search(line) and DEPRECATION_RE.search(line))


def window_starts(lines):
    """Index of every session banner, oldest first."""
    return [i for i, line in enumerate(lines) if any(m in line for m in SESSION_MARKERS)]


def window_start(lines):
    """Index of the last session banner, or 0 when the log has none."""
    starts = window_starts(lines)
    return starts[-1] if starts else 0


_LOG_PREFIX = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}[,.]\d+\s*")
_THREAD = re.compile(r"\[\s*\d+\s*\]")
_HEX = re.compile(r"0x[0-9a-f]+", re.I)
_NUMBER = re.compile(r"\b\d+\b")


def _normalise(text):
    s = _LOG_PREFIX.sub("", text)
    s = _THREAD.sub("", s)
    s = _HEX.sub("0x", s)
    s = _NUMBER.sub("#", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def signature(text):
    """Stable identity of a log hit, for comparing against the last session.

    Deprecation notices collapse to "this plugin migrated something to
    ProjectActivity": the class names differ between versions but the warning
    does not, and treating each class name as a new regression is the exact
    false positive this function exists to prevent.
    """
    severity = classify(text)
    if severity == "deprecation":
        marker = "migrate-to-projectactivity" if MIGRATE_RE.search(text) else "deprecated"
    elif severity == "missing-dependency":
        marker = "missing-dependency"
    else:
        marker = _normalise(text)
    m = PLUGIN_TAG.search(text)
    return (severity, m.group(1) if m else None, marker)


def summarise(hits):
    """Counts per severity, split into new vs pre-existing."""
    out = {}
    for sev in SEVERITY_ORDER:
        subset = [h for h in hits if h.get("severity") == sev]
        out[sev] = {
            "total": len(subset),
            "new": sum(1 for h in subset if h.get("baseline") == "new"),
            "existing": sum(1 for h in subset if h.get("baseline") == "existing"),
        }
    return out


def needs_rollback(hits):
    """Only a load/dependency failure can justify a rollback.

    Untagged hits stay in (they cannot be attributed, and hiding them would be
    worse than a false alarm); a hit already present in the previous session
    does not, because it cannot have been introduced by this install.
    """
    return any(h.get("severity") in BLOCKING_SEVERITIES
               and h.get("user_plugin") is not False
               and h.get("baseline") != "existing"
               for h in hits)


def _iter_hits(lines, start, end, user_ids, limit=None):
    """Collect matching lines in [start, end)."""
    out = []
    for i in range(start, end):
        line = lines[i]
        if not is_candidate(line):
            continue
        text = line.strip()[:400]
        m = PLUGIN_TAG.search(text)
        pid = m.group(1) if m else None
        # Three-way on purpose: an untagged failure cannot be attributed, and
        # `Failed to load plugin X` often carries no tag. Hiding it would be
        # worse than a false alarm, so only a tag matching a *bundled* plugin
        # counts as background noise.
        if pid is None or user_ids is None:
            attribution = None
        else:
            attribution = pid in user_ids
        out.append({
            "log": None,
            "line": i + 1,
            "text": text,
            "plugin": pid,
            "user_plugin": attribution,
            "severity": classify(text),
        })
        if limit is not None and len(out) >= limit:
            break
    return out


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


def _parse_loaded(body):
    """Names out of `Name (1.0), Other (2.0)`; falls back to comma splitting."""
    names = [m.group(1).strip() for m in LOADED_ENTRY_RE.finditer(body)]
    if not names:
        names = [x.strip() for x in body.split(",") if x.strip()]
    return [n for n in names if n and n.lower() not in ("none", "no plugins")]


def loaded_lists(ide_info, config_dir, all_logs=False):
    """What the IDE says it actually loaded in its most recent start.

    This is the runtime truth that `plugins/` alone cannot provide: a residue
    may sit in the user dir and never be loaded, or the bundled copy of the same
    id may be the one that wins. Returns None when the log carries no such
    lines, never an empty answer pretending to be authoritative.
    """
    for log in log_files(ide_info, config_dir, all_logs=all_logs):
        try:
            lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        custom = bundled = None
        for line in lines[window_start(lines):]:
            m = LOADED_CUSTOM_RE.search(line)
            if m:
                custom = _parse_loaded(m.group(1))
            m = LOADED_BUNDLED_RE.search(line)
            if m:
                bundled = _parse_loaded(m.group(1))
        if custom is not None or bundled is not None:
            return {"custom": custom or [], "bundled": bundled or [], "from": str(log)}
    return None


def post_check(ide_info, config_dir, all_logs=False, user_ids=None, max_hits=40):
    """Grep the current and previous session's logs for plugin load failures.

    `user_ids` (the xml ids of user-installed plugins) splits the hits into
    regressions worth acting on and background noise from bundled plugins.
    Pass None to skip the split and treat every hit as relevant.

    Each hit is classified by severity, and — when the log still contains the
    previous session — marked `new` or `existing`. A deprecation warning that
    was already there before the install must not be sold as a regression.
    """
    logs = log_files(ide_info, config_dir, all_logs=all_logs)
    hits = []
    windows = {}
    for log in logs:
        try:
            lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        starts = window_starts(lines)
        start = starts[-1] if starts else 0
        windows[str(log)] = start + 1
        prev = (starts[-2], starts[-1]) if len(starts) >= 2 else None
        baseline_sigs = set()
        if prev:
            for h in _iter_hits(lines, prev[0], prev[1], user_ids):
                baseline_sigs.add(signature(h["text"]))
        for h in _iter_hits(lines, start, len(lines), user_ids, limit=max_hits - len(hits)):
            h["log"] = str(log)
            if prev:
                h["baseline"] = "existing" if signature(h["text"]) in baseline_sigs else "new"
            else:
                h["baseline"] = None
            hits.append(h)
        if len(hits) >= max_hits:
            break
    return {
        "checked": [str(x) for x in logs],
        "window_from": windows,
        # Only claim a baseline when a hit actually has one; an empty log with
        # no hits should not make the summary say "no baseline" either way.
        "baseline_available": any(h.get("baseline") is not None for h in hits),
        "hits": hits[:max_hits],
    }


LOADED_LABEL = {
    "custom": "用户插件",
    "bundled": "IDE 自带",
    "none": "未加载",
}


def _near_miss_hints(rows, scan):
    """Warn when a disabled id merely *looks* like a plugin id.

    `disabled_plugins.txt` is a different namespace from `plugins/`: listing
    `com.huawei.intelligent-coding-assistant` does not disable CodeGenie
    (`com.huawei.deveco.intelligent-assistant`). Reporting one as the other is a
    confident error, so near misses get an explicit correction.
    """
    plugin_ids = [r["xml_id"] for r in rows if r.get("xml_id")]
    hints = []
    for dis in scan.get("disabled") or []:
        if dis in plugin_ids:
            continue
        best = max(plugin_ids, key=lambda pid: compat.id_similarity(dis, pid), default=None)
        if best is None:
            continue
        score = compat.id_similarity(dis, best)
        if score < 0.5:
            continue
        name = next((r.get("name") for r in rows if r.get("xml_id") == best), best)
        hints.append("注意：`%s` 与 `%s`（%s）id 相近，但**不是同一个插件**，"
                     "该禁用项不作用于后者。" % (dis, best, name))
    return hints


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
    scan = data.get("scan") or {}
    stale = [r for r in rows if r.get("status") == "stale-copy"]
    incompatible = [r for r in rows
                    if r.get("compatible") is False and r.get("status") != "stale-copy"]
    outdated = [r for r in rows if r.get("status") == "outdated"]
    effective = scan.get("effective", len(rows))
    headline = "共 %d 个插件目录，%d 个生效；**%d 个待处理的不兼容插件**" % (
        len(rows), effective, len(incompatible))
    if stale:
        headline += "，%d 个为自带同 id 残留副本" % len(stale)
    if outdated:
        headline += "，%d 个可自愿升级" % len(outdated)
    headline += "。"
    out.append(headline)
    if scan.get("loaded_known"):
        out.append("")
        out.append("生效数按最近一次启动的日志确认；「运行层」列出该目录的实际加载方。")
    out.append("")

    show_loaded = bool(scan.get("loaded_known"))
    header = "| 插件 | 本地版本 | 声明区间 | 已禁用 |"
    sep = "|---|---|---|---|"
    if show_loaded:
        header += " 运行层 |"
        sep += "---|"
    header += " 状态 | 市场最优 | 动作 |"
    sep += "---|---|---|"
    out.append(header)
    out.append(sep)
    for r in rows:
        interval = "%s ~ %s" % (r.get("since") or "—", r.get("until") or "无上限")
        target = (r.get("target") or {}).get("version") or "—"
        state = compat.STATUS_LABEL.get(r.get("status"), r.get("status") or "?")
        if r.get("compatible") is False and r.get("status") != "stale-copy":
            state += " ⚠"
        name = r.get("name") or r.get("xml_id") or r["dir_name"]
        cells = [name, r.get("version") or "—", interval,
                 "是" if r.get("enabled") is False else "—"]
        if show_loaded:
            cells.append(LOADED_LABEL.get(r.get("loaded"), "—"))
        cells += [state, target, r.get("action") or ""]
        out.append("| " + " | ".join(cells) + " |")

    hints = _near_miss_hints(rows, scan)
    if hints:
        out.append("")
        for hint in hints:
            out.append("> " + hint)

    # Any truncated history leaves the "newest compatible" claim uncertain, not
    # just a negative verdict. Saying so for every affected row is the honest
    # trade: a silent older target is worse than one extra warning.
    truncated = [r for r in rows if r.get("history_truncated")]
    if truncated:
        out.append("")
        out.append("**注意**：以下插件的更新历史未取完（已达翻页上限），"
                   "所选目标可能不是最新兼容版，「无兼容版」的结论也可能不完整：%s"
                   % ", ".join(r.get("name") or r["xml_id"] for r in truncated))
    if data.get("errors"):
        out.append("")
        out.append("**查询错误**")
        for e in data["errors"]:
            out.append("- %s" % e)
    return "\n".join(out)
