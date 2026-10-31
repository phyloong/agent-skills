"""Pure decision logic for the plugin doctor.

Everything here is side-effect free and importable without network or filesystem
access, which is what makes the offline contract test possible.
"""

import io
import os
import platform
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from typing import NamedTuple, Optional

# Statuses that the installer is allowed to act on.
ACTIONABLE = frozenset({"upgrade", "outdated", "reinstall"})

STATUS_LABEL = {
    "upgrade": "需升级",
    "outdated": "可升级",
    "reinstall": "需重装",
    "ok": "正常",
    "stale-copy": "自带同 id（残留副本）",
    "no-compatible": "无兼容版",
    "not-on-market": "非市场插件",
    "lookup-failed": "查询失败",
    "unknown": "无法识别",
}

ARCH_ALIASES = {"arm64": {"arm64", "aarch64"}, "x64": {"x64", "x86_64", "amd64"}}
VARIANT_RE = re.compile(r"-(macos|linux|windows)-(arm64|aarch64|x64|x86_64|amd64)$", re.I)


# ---------------------------------------------------------------- version algebra

def parse_ver(value):
    """'261.23567.138.36' -> (261, 23567, 138, 36). Non-numeric segments -> 0."""
    if not value:
        return ()
    out = []
    for seg in str(value).strip().split("."):
        m = re.match(r"^(\d+)", seg)
        out.append(int(m.group(1)) if m else 0)
    return tuple(out)


def cmp_ver(a, b):
    n = max(len(a), len(b))
    a = tuple(a) + (0,) * (n - len(a))
    b = tuple(b) + (0,) * (n - len(b))
    return (a > b) - (a < b)


def build_ok(build, since, until):
    """Is `build` inside [since, until]? Returns (ok, human readable reason).

    JetBrains semantics: since-build <= build <= until-build, an empty until
    meaning "no upper bound", and a trailing '.*' meaning "any build on that
    branch".
    """
    if since:
        if cmp_ver(build, parse_ver(since)) < 0:
            return False, "低于 since-build %s" % since
    if until:
        u = str(until).strip()
        if u.endswith(".*") or u.endswith("*"):
            prefix = parse_ver(u.rstrip("*").rstrip("."))
            if prefix:
                head = tuple(build[: len(prefix)])
                head = head + (0,) * (len(prefix) - len(head))
                if cmp_ver(head, prefix) > 0:
                    return False, "超出 until-build %s" % until
        elif cmp_ver(build, parse_ver(u)) > 0:
            return False, "超出 until-build %s" % until
    return True, ""


def strip_product_code(build_full):
    """'DS-261.23567.138.36.2600851' -> '261.23567.138.36.2600851'."""
    if not build_full:
        return ""
    b = build_full.strip()
    if "-" in b:
        head, tail = b.split("-", 1)
        if re.match(r"^[A-Z]+$", head) and tail and tail[0].isdigit():
            return tail
    return b


def short_build(build):
    parts = str(build).split(".")
    return ".".join(parts[:2]) if len(parts) >= 2 else str(build)


# ---------------------------------------------------------------- platform variants

def host_os():
    return {"darwin": "macos", "win32": "windows"}.get(sys.platform, "linux")


def host_arch():
    m = platform.machine().lower()
    if m in ("arm64", "aarch64"):
        return "arm64"
    if m in ("x86_64", "amd64", "x64"):
        return "x64"
    return m


def variant_of(name):
    if not name:
        return None
    m = VARIANT_RE.search(str(name).strip())
    return (m.group(1).lower(), m.group(2).lower()) if m else None


def select_variant(items, os_name=None, arch=None):
    """Drop platform-specific builds that cannot run on this host.

    Some plugins (GitHub Copilot, native toolchains) ship one artifact per
    OS/arch and encode it in the version string. Picking the newest entry
    blindly hands you a linux-arm64 download on a macOS laptop.
    """
    os_name = os_name or host_os()
    arch = arch or host_arch()
    wanted_arch = ARCH_ALIASES.get(arch, {arch})
    tagged = [(variant_of(i.get("version")) or variant_of(i.get("file")), i) for i in items]
    if not any(t for t, _ in tagged):
        return list(items)
    return [i for t, i in tagged if t and t[0] == os_name and t[1] in wanted_arch]


# ---------------------------------------------------------------- plugin descriptor

def parse_plugin_xml(data):
    root = ET.fromstring(data)
    if root.tag != "idea-plugin":
        return {}

    def text(tag):
        el = root.find(tag)
        return el.text.strip() if el is not None and el.text and el.text.strip() else None

    iv = root.find("idea-version")
    return {
        "xml_id": text("id"),
        "name": text("name"),
        "version": text("version"),
        "since": iv.get("since-build") if iv is not None else None,
        "until": iv.get("until-build") if iv is not None else None,
    }


def rank_jar(name, hint=None):
    """Sort key for descriptor hunting: the plugin's own jar first, annotations last."""
    hint = (hint or "").lower()
    base = os.path.basename(str(name)).lower()
    stem = base[:-4] if base.endswith(".jar") else base
    if hint and stem == hint:
        return (0, len(base))
    if hint and stem.startswith(hint):
        return (1, len(base))
    if base.startswith("annotations"):
        return (3, len(base))
    return (2, len(base))


def descriptor_in_jar_bytes(data):
    """Parsed descriptor from one jar's bytes, or None. Never raises."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if "META-INF/plugin.xml" not in z.namelist():
                return None
            meta = parse_plugin_xml(z.read("META-INF/plugin.xml"))
    except (zipfile.BadZipFile, ET.ParseError, OSError):
        return None
    return meta if meta.get("xml_id") else None


def find_descriptor_meta(jar_blobs, hint=None):
    """Find the descriptor among eager blobs: [(member_path, bytes)].

    Shared by the installed plugin dir and the downloaded artifact, which face
    the same problem: the descriptor is not always in the jar you would guess.
    """
    for path, data in sorted(jar_blobs, key=lambda kv: rank_jar(kv[0], hint)):
        meta = descriptor_in_jar_bytes(data)
        if meta:
            return meta
    return None


def descriptor_from_artifact(zf):
    """Descriptor from a downloaded plugin zip: loose at any depth, else nested."""
    names = zf.namelist()
    loose = sorted((n for n in names if n.endswith("META-INF/plugin.xml")), key=len)
    for name in loose:
        try:
            meta = parse_plugin_xml(zf.read(name))
        except ET.ParseError:
            continue
        if meta.get("xml_id"):
            return meta
    blobs = [(n, zf.read(n)) for n in names if n.lower().endswith(".jar")]
    return find_descriptor_meta(blobs)


# ---------------------------------------------------------------- id similarity

_ID_SPLIT = re.compile(r"[.\-_]+")


def id_similarity(a, b):
    """0..1 score for "these two plugin ids look alike".

    Used only to warn about a near-miss, never to decide identity: a disabled id
    such as `com.huawei.intelligent-coding-assistant` is not CodeGenie
    (`com.huawei.deveco.intelligent-assistant`), but reporting the latter as
    disabled because of it would be a confident, harmful error.
    """
    a = (a or "").strip().lower()
    b = (b or "").strip().lower()
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if a in b or b in a:
        return 0.9
    ta = {t for t in _ID_SPLIT.split(a) if t}
    tb = {t for t in _ID_SPLIT.split(b) if t}
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / float(len(ta | tb))


# ---------------------------------------------------------------- verdict

class BundledCopy(NamedTuple):
    """What the IDE install says about an id that also ships bundled.

    `compatible` is None when the bundled descriptor could not be read; that is
    different from "not bundled", which is represented by `bundled=None` at the
    `decide_status` boundary.
    """
    compatible: Optional[bool] = None
    version: Optional[str] = None
    since: Optional[str] = None
    until: Optional[str] = None
    xml_id: Optional[str] = None
    dir: Optional[str] = None
    name: Optional[str] = None


def _bundled_info(bundled):
    """Normalise the `bundled` argument of `decide_status` to BundledCopy|None.

    None/False = not bundled; True = bundled but version unknown; a dict (the
    shape `ide.bundled_meta` returns) or a BundledCopy carries the verdict.
    """
    if not bundled:
        return None
    if bundled is True:
        return BundledCopy()
    if isinstance(bundled, BundledCopy):
        return bundled
    known = {k: v for k, v in dict(bundled).items() if k in BundledCopy._fields}
    return BundledCopy(**known)


_VERSION_SAFE = re.compile(r"^[0-9][0-9A-Za-z.+\-_]*$")


def _version_family(value):
    m = re.match(r"^(\d+)", str(value or "").strip())
    return m.group(1) if m else None


def versions_comparable(a, b):
    """Can these two version strings be ordered by their numeric segments?

    The marketplace mixes schemes (`2025.3.9` year-like, `261.22158.185`
    build-like, `600.3.6+261`). Year-like and build-like first segments are not
    comparable; two year-like or two build-like strings are. This blocks the
    specific wrong case (keep `2025.3.9` because "2025 > 261") without
    forbidding ordinary major-version bumps (`2.0.0` vs `1.0.0`).
    """
    if not a or not b:
        return False
    sa, sb = str(a).strip(), str(b).strip()
    if not _VERSION_SAFE.match(sa) or not _VERSION_SAFE.match(sb):
        return False
    fa, fb = _version_family(sa), _version_family(sb)
    if fa is None or fb is None:
        return False
    return (int(fa) >= 1000) == (int(fb) >= 1000)


def decide_status(local_compatible, local_version, target,
                  bundled=None, on_market=True, loaded=None):
    """Map (local verdict, local version, marketplace target) to (status, action).

    `local_compatible is None` means the descriptor could not be read. That
    check intentionally comes first: an unreadable descriptor is "unknown" even
    when the marketplace (or its absence) could produce a more specific answer,
    because the local truth is what the report is about.

    `bundled` marks an xmlId that also ships inside the IDE install (see
    `ide.bundled_ids`). A user-directory copy of a bundled plugin is a residue,
    not a plugin to upgrade: the IDE normally loads the bundled copy, so the
    residue's declared range is irrelevant. `stale-copy` says exactly that and
    deliberately does not queue any install.

    `on_market=False` is the only way to reach `not-on-market`; `target is None`
    with `on_market=True` means the marketplace knows the plugin but has no
    compatible version, which is a different answer.

    `loaded` is the runtime scope from the last IDE start (`custom` / `bundled`
    / `none` / None). It only refines the stale-copy action: if the user copy is
    the one actually loading, the residue is still worth moving aside, but the
    reason is "let the bundled copy take over", not "the bundled copy already
    provides it".

    The subtle case: the local copy declares itself incompatible while the
    marketplace's best compatible artifact carries the *same* version string.
    That means the installed copy differs from the published one (hand-patched,
    truncated, or repacked), so the correct action is a reinstall — not "ok".
    Losing that distinction silently drops a broken plugin from the install
    queue and reports it as healthy.
    """
    if local_compatible is None:
        return "unknown", "读不到插件描述文件，跳过（可能是手工解压或非标准插件）"

    info = _bundled_info(bundled)
    if info is not None:
        # Bundled ids are never installed from the marketplace: doing so would
        # shadow the copy the IDE already ships and is the exact mistake this
        # branch exists to prevent.
        if local_compatible:
            return "ok", "与 IDE 自带插件同 id；通常由自带版本提供，无需处理"
        verdict = info.compatible
        if verdict is True:
            if loaded == "custom":
                return ("stale-copy",
                        "用户目录副本当前在加载，但同 id 的自带版本兼容；"
                        "建议移到备份，由自带版本接管（不自动删除）")
            return ("stale-copy",
                    "用户目录残留副本，实际由自带版本提供；建议移到备份（不自动删除）")
        if verdict is False:
            return ("no-compatible",
                    "自带版本也不兼容当前 build，需等 IDE 升级")
        return ("stale-copy",
                "用户目录残留副本，实际应由自带版本提供（自带版本信息读取失败）；"
                "建议移到备份（不自动删除）")

    if not on_market:
        return ("not-on-market",
                "JetBrains 市场无此 xmlId（可能是 IDE 自带、厂商私有渠道或自编译），"
                "无法自动升级")
    if target is None:
        return "no-compatible", "市场上没有适配当前 build 的版本，需等上游更新或改用替代插件"
    same = target.get("version") == local_version
    if local_compatible:
        if same:
            return "ok", "已是最新兼容版本"
        # The marketplace target is the newest *compatible* update, but the
        # local build can still be newer (side-loaded, vendor fork, or a branch
        # the marketplace does not carry). "outdated" would then mean
        # "downgrade", which is worse than leaving a working plugin alone.
        if (local_version and target.get("version")
                and versions_comparable(local_version, target.get("version"))
                and cmp_ver(parse_ver(local_version), parse_ver(target.get("version"))) > 0):
            return "ok", "本地版本高于市场最新兼容版，保留本地"
        return "outdated", "本地可用但落后，建议升级"
    if same:
        return "reinstall", "本地副本声明不兼容，但市场同版本声明兼容，建议重装该版本"
    return "upgrade", "本地版本不兼容，升级后可用"
