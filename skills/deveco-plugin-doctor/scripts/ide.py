"""Locating the installed IDE / config dir and reading what is installed."""

import json
import os
import sys
from pathlib import Path

import compat


def _resource_root(ide):
    for rel in (Path("Contents") / "Resources", Path("Resources"), Path(".")):
        cand = ide / rel
        if (cand / "build.txt").is_file() or (cand / "product-info.json").is_file():
            return cand
    return None


def _ide_candidates(explicit, system=None, env=None, home=None):
    """Every plausible install location, most likely first."""
    if explicit:
        return [Path(explicit).expanduser()]
    system = system or sys.platform
    env = os.environ if env is None else env
    home = Path(home) if home else Path.home()
    if system == "darwin":
        found = [Path("/Applications/DevEco-Studio.app"), home / "Applications" / "DevEco-Studio.app"]
        return found + sorted(Path("/Applications").glob("DevEco-Studio*.app"))
    if system == "win32":
        found = []
        # Machine-wide installs, then per-user installs (%LOCALAPPDATA%\Programs).
        for base in (env.get("ProgramW6432"), env.get("ProgramFiles"), env.get("ProgramFiles(x86)")):
            if base:
                found += sorted((Path(base) / "Huawei").glob("DevEco Studio*"))
        local = env.get("LOCALAPPDATA")
        if local:
            found += sorted((Path(local) / "Programs" / "Huawei").glob("DevEco Studio*"))
            found += sorted((Path(local) / "Huawei").glob("DevEco Studio*"))
        return found
    return [Path("/opt/deveco-studio"), home / "deveco-studio"]


def find_ide(explicit=None):
    """Locate a DevEco Studio installation and read its build identity."""
    candidates = _ide_candidates(explicit)
    for ide in candidates:
        if not ide.exists():
            continue
        res = _resource_root(ide)
        if res is None:
            continue
        build_full = ""
        bf = res / "build.txt"
        if bf.is_file():
            build_full = bf.read_text(encoding="utf-8", errors="replace").strip()
        info = {}
        pi = res / "product-info.json"
        if pi.is_file():
            try:
                info = json.loads(pi.read_text(encoding="utf-8"))
            except ValueError:
                info = {}
        build_full = build_full or info.get("buildNumber", "")
        if not build_full:
            continue
        return {
            "install": str(ide),
            "resource_root": str(res),
            "build_full": build_full,
            "build_num": compat.strip_product_code(build_full),
            "version": info.get("version", ""),
            "data_dir": info.get("dataDirectoryName", ""),
            "product_code": info.get("productCode", ""),
        }
    raise SystemExit(
        "未找到 DevEco Studio 安装（可用 --ide 指定路径）。已尝试：%s" % ", ".join(str(c) for c in candidates)
    )


def config_roots(system=None, env=None, home=None):
    """Config roots to search, in order. Windows has two plausible ones."""
    system = system or sys.platform
    env = os.environ if env is None else env
    home = Path(home) if home else Path.home()
    if system == "darwin":
        return [home / "Library" / "Application Support" / "Huawei"]
    if system == "win32":
        roots = []
        roaming = env.get("APPDATA") or str(home / "AppData" / "Roaming")
        roots.append(Path(roaming) / "Huawei")
        local = env.get("LOCALAPPDATA")
        if local:
            roots.append(Path(local) / "Huawei")
        return roots
    return [home / ".config" / "Huawei"]


def config_root(system=None, env=None, home=None):
    return config_roots(system=system, env=env, home=home)[0]


def log_root(system=None, env=None, home=None):
    """Root holding one `<data_dir>` folder per IDE version."""
    system = system or sys.platform
    env = os.environ if env is None else env
    home = Path(home) if home else Path.home()
    if system == "darwin":
        return home / "Library" / "Logs" / "Huawei"
    if system == "win32":
        base = env.get("LOCALAPPDATA") or str(home / "AppData" / "Local")
        return Path(base) / "Huawei"
    return home / ".cache" / "Huawei"


def log_file(data_dir, system=None, env=None, home=None):
    """`idea.log` for one IDE version.

    JetBrains nests logs under `<root>/<product>/log/` on Windows and Linux, but
    puts them directly in `<root>/<product>/` on macOS. Getting this wrong does
    not raise — it silently finds no log and reports a clean bill of health.
    """
    if not data_dir:
        return None
    system = system or sys.platform
    root = log_root(system=system, env=env, home=home)
    if system == "darwin":
        return root / data_dir / "idea.log"
    return root / data_dir / "log" / "idea.log"


def log_glob(system=None):
    """Glob (relative to log_root) matching every version's idea.log."""
    system = system or sys.platform
    return "*/idea.log" if system == "darwin" else "*/log/idea.log"


def cache_root(system=None, env=None, home=None):
    """Where downloads, backups and pre-rollback snapshots live."""
    system = system or sys.platform
    env = os.environ if env is None else env
    home = Path(home) if home else Path.home()
    base = env.get("BUDDY_CACHE")
    if base:
        return Path(base) / "deveco-plugin-doctor"
    if system == "win32":
        local = env.get("LOCALAPPDATA") or str(home / "AppData" / "Local")
        return Path(local) / "deveco-plugin-doctor"
    return home / ".cache" / "buddy_cn" / "deveco-plugin-doctor"


def find_config(ide, explicit=None):
    """Locate the per-version config dir that holds plugins/ and disabled_plugins.txt."""
    if explicit:
        p = Path(explicit).expanduser()
        if not p.is_dir():
            raise SystemExit("--config 指向的目录不存在: %s" % p)
        return p
    roots = config_roots()
    wanted = ide.get("data_dir")
    if wanted:
        for root in roots:
            if (root / wanted).is_dir():
                return root / wanted
    cands = []
    for root in roots:
        if root.is_dir():
            cands += [p for p in root.glob("DevEcoStudio*") if p.is_dir()]
    if not cands:
        return None
    cands.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return cands[0]


def read_plugin_meta(pdir):
    """Read plugin.xml from a plugin dir, looking inside its jars when needed."""
    for rel in (Path("META-INF") / "plugin.xml", Path("plugin.xml")):
        p = pdir / rel
        if p.is_file():
            try:
                meta = compat.parse_plugin_xml(p.read_bytes())
                if meta.get("xml_id"):
                    return meta
            except Exception:
                pass

    jars = [j for j in pdir.rglob("*.jar") if j.is_file()]
    if not jars:
        return None
    # Jar bytes are read one at a time in ranked order: a plugin tree can hold
    # tens of MB of natives and only one jar actually carries the descriptor.
    jars.sort(key=lambda j: compat.rank_jar(j.name, pdir.name))
    for jar in jars:
        try:
            meta = compat.descriptor_in_jar_bytes(jar.read_bytes())
        except OSError:
            continue
        if meta:
            return meta
    return None


def read_disabled(config_dir):
    f = config_dir / "disabled_plugins.txt"
    ids = set()
    if f.is_file():
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                ids.add(line)
    return ids


def bundled_ids(config_dir):
    """xmlIds that ship inside the IDE install for this version.

    `bundled_plugins.txt` in the per-version config dir is written by the IDE and
    lists `<id>|<category>` per line. It is the cheap, authoritative answer to
    "is this id also built in?" — without it, a user-directory residue of a
    bundled plugin looks like a self-compiled plugin and gets sent to manual
    review (or worse, deleted).
    """
    f = config_dir / "bundled_plugins.txt"
    ids = set()
    if not f.is_file():
        return ids
    for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        xml_id = line.split("|", 1)[0].strip()
        if xml_id:
            ids.add(xml_id)
    return ids


def plugins_install_dir(ide):
    """`<install>/plugins` (Windows/Linux) or `<app>/Contents/plugins` (macOS)."""
    rr = Path(ide.get("resource_root") or ide.get("install") or "")
    if rr.name == "Resources" and rr.parent.name == "Contents":
        return rr.parent / "plugins"
    return rr / "plugins"


# Bundled lookups are cached per install + xmlId for one process. The cache is
# not state: a miss is cached too, so repeated user rows for the same id do not
# re-walk the install tree.
_BUNDLED_CACHE = {}


def _loose_descriptor(pdir):
    """Cheap pass: only `<dir>/META-INF/plugin.xml` or `<dir>/plugin.xml`."""
    for rel in (Path("META-INF") / "plugin.xml", Path("plugin.xml")):
        p = pdir / rel
        if p.is_file():
            try:
                meta = compat.parse_plugin_xml(p.read_bytes())
            except Exception:
                continue
            if meta.get("xml_id"):
                return meta
    return None


def _lib_descriptor(pdir):
    """Descriptor from `<dir>/lib/*.jar` (or a top-level jar), no recursion.

    The spec's lookup is `lib/*.jar`. `read_plugin_meta` falls back to
    `rglob("*.jar")`, which can read hundreds of MB of natives while looking for
    one bundled id; this bounded pass keeps the cost proportional to the
    descriptors we actually need.
    """
    jars = []
    lib = pdir / "lib"
    if lib.is_dir():
        jars += sorted(lib.glob("*.jar"))
    jars += sorted(pdir.glob("*.jar"))
    for jar in jars:
        try:
            meta = compat.descriptor_in_jar_bytes(jar.read_bytes())
        except OSError:
            continue
        if meta:
            return meta
    return None


def _bundled_verdict(ide, xml_id, pdir, meta):
    build = compat.parse_ver(ide.get("build_num"))
    ok, why = compat.build_ok(build, meta.get("since"), meta.get("until"))
    return {
        "xml_id": xml_id,
        "dir": str(pdir),
        "name": meta.get("name"),
        "version": meta.get("version"),
        "since": meta.get("since"),
        "until": meta.get("until"),
        "compatible": ok if meta.get("version") or meta.get("since") or meta.get("until") else None,
        "reason": why,
    }


def bundled_meta(ide, xml_id, assume_present=False):
    """Version/range of the bundled copy of `xml_id`, or None if not bundled.

    The returned dict is exactly what `compat.decide_status(..., bundled=...)`
    expects, including a re-evaluated compatibility verdict against this build.
    `assume_present=True` is for callers that already know the id is in
    `bundled_plugins.txt`: an unreadable descriptor then yields a verdict with
    `compatible=None` instead of "not bundled".
    """
    if not xml_id:
        return None
    key = (ide.get("install"), ide.get("resource_root"), xml_id)
    if key in _BUNDLED_CACHE:
        result = _BUNDLED_CACHE[key]
    else:
        result = None
        pending = []
        root = plugins_install_dir(ide)
        if root.is_dir():
            # Most bundled plugins keep a loose descriptor; those are cheap.
            # Only the rest pay for jar inspection, and only once.
            for pdir in sorted(p for p in root.iterdir() if p.is_dir()):
                meta = _loose_descriptor(pdir)
                if meta:
                    if meta.get("xml_id") == xml_id:
                        result = _bundled_verdict(ide, xml_id, pdir, meta)
                        break
                else:
                    pending.append(pdir)
            if result is None:
                for pdir in pending:
                    meta = _lib_descriptor(pdir)
                    if meta and meta.get("xml_id") == xml_id:
                        result = _bundled_verdict(ide, xml_id, pdir, meta)
                        break
        _BUNDLED_CACHE[key] = result
    if result is None and assume_present:
        return {"xml_id": xml_id, "compatible": None,
                "reason": "读不到自带插件描述文件"}
    return result


def make_row(pdir, meta, disabled, build):
    """Single constructor for a plugin row, used by every scan branch."""
    if meta:
        ok, why = compat.build_ok(build, meta.get("since"), meta.get("until"))
        enabled = meta.get("xml_id") not in disabled
    else:
        meta = {}
        ok, why = None, "读不到 META-INF/plugin.xml"
        enabled = pdir.name not in disabled
    return {
        "dir": str(pdir),
        "dir_name": pdir.name,
        "xml_id": meta.get("xml_id"),
        "name": meta.get("name") or pdir.name,
        "version": meta.get("version"),
        "since": meta.get("since"),
        "until": meta.get("until"),
        "enabled": enabled,
        "bundled": False,
        "compatible": ok,
        "reason": why,
    }


def _loaded_scope(name, loaded):
    """Which copy the last IDE start actually loaded, by display name.

    The log lists display names, not xml ids. Returning "none" is deliberate:
    a user-directory plugin whose name appears in neither list is not in effect,
    which is exactly the residue this report is trying to expose.
    """
    n = (name or "").strip().lower()
    if not n:
        return None
    custom = {str(x).strip().lower() for x in (loaded or {}).get("custom", [])}
    bundled = {str(x).strip().lower() for x in (loaded or {}).get("bundled", [])}
    if n in custom:
        return "custom"
    if n in bundled:
        return "bundled"
    return "none"


def _effective_count(rows, loaded_known):
    """Directories that actually contribute a plugin: dedupe, drop non-loaded.

    Without a log we can only dedupe by xmlId; with one, a residue that the IDE
    did not load (`none`) or that is provided by the bundled copy (`bundled`)
    stops inflating the headline count.
    """
    seen = set()
    n = 0
    for r in rows:
        key = r.get("xml_id") or ("dir:" + r["dir_name"])
        if key in seen:
            continue
        if loaded_known and r.get("loaded") in ("none", "bundled"):
            continue
        seen.add(key)
        n += 1
    return n


def scan(ide, config_dir, only=None, loaded=None):
    """Scan the user plugin dir.

    `loaded` is the parsed result of `report.loaded_lists`: names the IDE
    actually loaded in the last start. It is read-only data passed in (rather
    than parsed here) so `ide` keeps its single dependency on `compat`.
    """
    plugins_dir = config_dir / "plugins"
    disabled = read_disabled(config_dir)
    bundled = bundled_ids(config_dir)
    loaded_known = bool(loaded) and bool(loaded.get("custom") or loaded.get("bundled"))
    build = compat.parse_ver(ide["build_num"])
    rows = []
    if plugins_dir.is_dir():
        for pdir in sorted(p for p in plugins_dir.iterdir() if p.is_dir()):
            meta = read_plugin_meta(pdir)
            row = make_row(pdir, meta, disabled, build)
            row["bundled"] = bool(row["xml_id"] and row["xml_id"] in bundled)
            row["loaded"] = _loaded_scope(row["name"], loaded) if loaded_known else None
            # Match on either identity: `--only org.toml.lang` must find a dir
            # named `toml`, and `--only toml` must still work.
            if only and row["dir_name"] not in only and row["xml_id"] not in only:
                continue
            rows.append(row)

    return {
        "plugins_dir": str(plugins_dir),
        "build": ide["build_num"],
        "build_short": compat.short_build(ide["build_num"]),
        "total": len(rows),
        "effective": _effective_count(rows, loaded_known),
        "loaded_known": loaded_known,
        "loaded_source": (loaded or {}).get("from"),
        "bundled_ids": sorted(bundled),
        "disabled": sorted(disabled),
        "incompatible": [r for r in rows if r["compatible"] is False],
        "unknown": [r for r in rows if r["compatible"] is None],
        "plugins": rows,
    }
