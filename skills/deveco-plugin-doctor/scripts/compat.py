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

# Statuses that the installer is allowed to act on.
ACTIONABLE = frozenset({"upgrade", "outdated", "reinstall"})

STATUS_LABEL = {
    "upgrade": "需升级",
    "outdated": "可升级",
    "reinstall": "需重装",
    "ok": "正常",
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


# ---------------------------------------------------------------- verdict

def decide_status(local_compatible, local_version, target):
    """Map (local verdict, local version, marketplace target) to (status, action).

    `local_compatible is None` means the descriptor could not be read.

    The subtle case: the local copy declares itself incompatible while the
    marketplace's best compatible artifact carries the *same* version string.
    That means the installed copy differs from the published one (hand-patched,
    truncated, or repacked), so the correct action is a reinstall — not "ok".
    Losing that distinction silently drops a broken plugin from the install
    queue and reports it as healthy.
    """
    if local_compatible is None:
        return "unknown", "读不到插件描述文件，跳过（可能是手工解压或非标准插件）"
    if target is None:
        return "no-compatible", "市场上没有适配当前 build 的版本，需等上游更新或改用替代插件"
    same = target.get("version") == local_version
    if local_compatible:
        if same:
            return "ok", "已是最新兼容版本"
        return "outdated", "本地可用但落后，建议升级"
    if same:
        return "reinstall", "本地副本声明不兼容，但市场同版本声明兼容，建议重装该版本"
    return "upgrade", "本地版本不兼容，升级后可用"
