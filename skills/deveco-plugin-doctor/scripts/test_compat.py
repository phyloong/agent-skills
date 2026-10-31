#!/usr/bin/env python3
"""Offline contract test for the plugin doctor — no network, no installed IDE.

Run after touching any decision logic:
    python3 scripts/test_compat.py

Covers the places where a silent bug would either corrupt a user's IDE or hand
them a confidently wrong verdict: build-range evaluation, platform-variant
selection, the status verdict, marketplace paging, artifact verification, and
the log window used to decide whether an install actually worked.
"""

import os
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import compat  # noqa: E402
import ide  # noqa: E402
import installer  # noqa: E402
import market  # noqa: E402
import report  # noqa: E402

FAILED = []


def check(name, got, want):
    if got != want:
        FAILED.append("%s: got %r, want %r" % (name, got, want))
        print("  FAIL %-52s got=%r want=%r" % (name, got, want))
    else:
        print("  ok   %s" % name)


def section(title):
    print("\n== %s" % title)


PLUGIN_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<idea-plugin>
  <id>%s</id>
  <name>Demo</name>
  <version>%s</version>
  <idea-version since-build="%s"%s/>
</idea-plugin>
"""


def make_plugin_xml(xml_id, version, since, until=None):
    until_attr = ' until-build="%s"' % until if until else ""
    return PLUGIN_XML % (xml_id.encode(), version.encode(), since.encode(), until_attr.encode())


def update(uid, version, since, until="", cdate="100", channel="", **kw):
    base = {"id": uid, "version": version, "since": since, "until": until,
            "cdate": cdate, "channel": channel, "listed": True, "approve": True}
    base.update(kw)
    return base


# ------------------------------------------------------------------ version algebra

def test_version_algebra():
    section("version algebra")
    check("parse_ver('261.23567.138.36')", compat.parse_ver("261.23567.138.36"), (261, 23567, 138, 36))
    check("parse_ver('')", compat.parse_ver(""), ())
    check("parse_ver('600.3.6+261')[:3]", compat.parse_ver("600.3.6+261")[:3], (600, 3, 6))
    check("strip_product_code('DS-261.23567.138.36.2600851')",
          compat.strip_product_code("DS-261.23567.138.36.2600851"), "261.23567.138.36.2600851")
    check("strip_product_code('261.23567')", compat.strip_product_code("261.23567"), "261.23567")
    check("strip_product_code('')", compat.strip_product_code(""), "")
    check("short_build('261.23567.138.36')", compat.short_build("261.23567.138.36"), "261.23567")
    check("cmp_ver padded", compat.cmp_ver((261, 23567), (261, 23567, 0, 0)), 0)


# ------------------------------------------------------------------ build range

def test_build_range():
    section("build range evaluation")
    b = compat.parse_ver("261.23567.138.36.2600851")

    check("toml 243.* on 261 -> incompatible", compat.build_ok(b, "243.23654", "243.*")[0], False)
    check("keymap 261.* on 261 -> compatible", compat.build_ok(b, "261.22158", "261.*")[0], True)
    check("gittoolbox since==build -> compatible", compat.build_ok(b, "261.23567", "262.*")[0], True)
    check("rainbow no until -> compatible", compat.build_ok(b, "241", None)[0], True)
    check("indent 232 no until -> compatible", compat.build_ok(b, "232", None)[0], True)

    check("since above build", compat.build_ok(b, "261.23568", None)[0], False)
    check("exact until equal", compat.build_ok(compat.parse_ver("262.1"), "261", "262.1")[0], True)
    check("exact until exceeded", compat.build_ok(compat.parse_ver("262.2"), "261", "262.1")[0], False)
    check("until 262.* allows 261", compat.build_ok(b, None, "262.*")[0], True)
    check("until 262.* rejects 263", compat.build_ok(compat.parse_ver("263.1"), None, "262.*")[0], False)
    check("no bounds at all", compat.build_ok(b, None, None)[0], True)
    check("empty strings treated as absent", compat.build_ok(b, "", "")[0], True)
    check("reason mentions until-build", "until-build" in compat.build_ok(b, "243.23654", "243.*")[1], True)


# ------------------------------------------------------------------ variants

def test_variants():
    section("platform variant selection")
    items = [
        update(1, "1.20.0-261-linux-arm64", "261.0", cdate="9"),
        update(2, "1.20.0-261-linux-x64", "261.0", cdate="8"),
        update(3, "1.20.0-261-macos-arm64", "261.0", cdate="7"),
        update(4, "1.20.0-261-macos-x64", "261.0", cdate="6"),
        update(5, "1.20.0-261-windows-x64", "261.0", cdate="5"),
    ]
    check("macos/arm64 picks exactly one",
          [i["version"] for i in compat.select_variant(items, "macos", "arm64")], ["1.20.0-261-macos-arm64"])
    check("windows/x64 picks exactly one",
          [i["version"] for i in compat.select_variant(items, "windows", "x64")], ["1.20.0-261-windows-x64"])
    check("x86 mac gets x64 build",
          [i["version"] for i in compat.select_variant(items, "macos", "x64")], ["1.20.0-261-macos-x64"])
    check("variant_of full suffix", compat.variant_of("1.20.0-261-macos-arm64"), ("macos", "arm64"))
    check("variant_of bare arch", compat.variant_of("2.0-aarch64"), None)

    plain = [update(1, "2025.3.9", "241"), update(2, "2025.3.1", "241")]
    check("non-variant plugin untouched", len(compat.select_variant(plain, "macos", "arm64")), 2)

    mixed = [update(9, "1.20.0-252", "252.0", "253.*", cdate="99")] + items
    check("universal build dropped once variants exist",
          [i["version"] for i in compat.select_variant(mixed, "macos", "arm64")], ["1.20.0-261-macos-arm64"])


# ------------------------------------------------------------------ status verdict

def test_decide_status():
    section("status verdict")
    good, bad, version = True, False, "1.7.1-243"

    check("compatible + latest -> ok",
          compat.decide_status(good, version, {"version": version})[0], "ok")
    check("compatible + newer -> outdated",
          compat.decide_status(good, version, {"version": "2.0"})[0], "outdated")
    check("incompatible + newer -> upgrade",
          compat.decide_status(bad, version, {"version": "2.0"})[0], "upgrade")

    # Regression: an incompatible local copy whose marketplace twin carries the
    # same version must not be reported as healthy, or it silently drops out of
    # the install queue while the report claims "0 incompatible".
    got = compat.decide_status(bad, version, {"version": version})
    check("incompatible + same version -> reinstall", got[0], "reinstall")
    check("reinstall is actionable", got[0] in compat.ACTIONABLE, True)

    check("no target -> no-compatible", compat.decide_status(bad, version, None)[0], "no-compatible")
    check("unreadable descriptor -> unknown", compat.decide_status(None, None, None)[0], "unknown")
    check("ACTIONABLE covers all mutating states",
          sorted(compat.ACTIONABLE), ["outdated", "reinstall", "upgrade"])


# ------------------------------------------------------------------ marketplace

def test_best_update():
    section("best update pick")
    build = compat.parse_ver("261.23567")
    pool = [
        update(1, "263.7307.44", "263.7307", "263.7307.*", cdate="300"),
        update(2, "261.22158.185", "261.22158", "261.*", cdate="200"),
        update(3, "243.9999", "243", "243.*", cdate="100"),
    ]
    check("skips too-new and too-old", (market.best_update(pool, build) or {}).get("id"), 2)
    eap = pool + [update(4, "262.0-EAP", "262", "", cdate="400", channel="eap")]
    check("eap excluded", market.best_update(eap, build)["id"], 2)
    check("nothing compatible -> None", market.best_update([pool[2]], build), None)
    unlisted = [update(5, "261.1", "261", "", listed=False)]
    check("unlisted excluded", market.best_update(unlisted, build), None)


def _fake_updates(pages, page_size=100):
    def fake(plugin_id, size=page_size, offset=0, timeout=25):
        idx = offset // size if size else 0
        return pages[idx] if 0 <= idx < len(pages) else []
    return fake


def test_find_best_paging():
    section("marketplace paging")
    build = compat.parse_ver("261.23567")
    original = market.updates
    try:
        # History longer than one page: the compatible build sits on page 2.
        page1 = [update(1000 + i, "263.%d" % i, "263", "263.*", cdate=str(1000 - i)) for i in range(100)]
        page2 = [update(2000, "261.22158.185", "261.22158", "261.*", cdate="5")]
        market.updates = _fake_updates([page1, page2])
        found, meta = market.find_best(1, build)
        check("finds compatible entry on page 2", (found or {}).get("id"), 2000)
        check("reports exhausted history", meta["exhausted"], True)
        check("scanned both pages", meta["scanned"], 101)

        # Short history, nothing compatible -> a real negative, not a truncation.
        market.updates = _fake_updates([[], []])
        found, meta = market.find_best(1, build)
        check("empty history -> None", found, None)
        check("empty history is exhausted", meta["exhausted"], True)

        # History longer than the page budget: must NOT be reported as exhausted.
        full = [update(3000 + i, "263.%d" % i, "263", "263.*", cdate=str(500 - i)) for i in range(100)]
        market.updates = _fake_updates([full, full, full])
        found, meta = market.find_best(1, build, max_pages=2)
        check("page budget hit -> None", found, None)
        check("page budget hit is NOT exhausted", meta["exhausted"], False)
        check("page budget hit scanned 200", meta["scanned"], 200)

        # A plugin that already has a compatible build must not trigger paging.
        calls = []

        def counting(plugin_id, size=100, offset=0, timeout=25):
            calls.append(offset)
            return [update(4000, "261.1", "261", "261.*", cdate="1")]
        market.updates = counting
        market.find_best(1, build)
        check("stops after first hit", calls, [0])
    finally:
        market.updates = original


# ------------------------------------------------------------------ descriptors

def test_plugin_xml():
    section("plugin.xml parsing")
    meta = compat.parse_plugin_xml(make_plugin_xml("org.toml.lang", "243.23654.183", "243.23654", "243.*"))
    check("xml_id", meta["xml_id"], "org.toml.lang")
    check("version", meta["version"], "243.23654.183")
    check("since", meta["since"], "243.23654")
    check("until", meta["until"], "243.*")
    check("missing until -> None",
          compat.parse_plugin_xml(make_plugin_xml("x.y", "1.0", "232"))["until"], None)


def test_descriptor_discovery():
    section("descriptor discovery")
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        # Copilot shape: descriptor in a versioned jar, not the dir-named one
        pdir = root / "github-copilot-intellij"
        lib = pdir / "lib"
        lib.mkdir(parents=True)
        with zipfile.ZipFile(lib / "annotations-26.0.2.jar", "w") as z:
            z.writestr("META-INF/MANIFEST.MF", "x")
        with zipfile.ZipFile(lib / "github-copilot-intellij-1.7.1-243.jar", "w") as z:
            z.writestr("META-INF/plugin.xml", make_plugin_xml("com.github.copilot", "1.7.1-243", "243.0"))
        check("finds descriptor in sibling jar", ide.read_plugin_meta(pdir)["xml_id"], "com.github.copilot")

        pdir2 = root / "plain"
        (pdir2 / "META-INF").mkdir(parents=True)
        (pdir2 / "META-INF" / "plugin.xml").write_bytes(make_plugin_xml("a.b", "1.0", "241"))
        check("finds unpacked descriptor", ide.read_plugin_meta(pdir2)["xml_id"], "a.b")

        pdir3 = root / "empty"
        pdir3.mkdir()
        check("no descriptor -> None", ide.read_plugin_meta(pdir3), None)

        pdir4 = root / "broken"
        (pdir4 / "lib").mkdir(parents=True)
        (pdir4 / "lib" / "x.jar").write_bytes(b"not a zip")
        check("corrupt jar -> None", ide.read_plugin_meta(pdir4), None)


def test_artifact_verification():
    section("artifact verification")
    build = compat.parse_ver("261.23567")
    with tempfile.TemporaryDirectory() as td:
        good = Path(td) / "good.zip"
        with zipfile.ZipFile(good, "w") as z:
            z.writestr("toml/lib/toml.jar", "x")
            z.writestr("toml/META-INF/plugin.xml",
                       make_plugin_xml("org.toml.lang", "261.22158.185", "261.22158", "261.*"))
        with zipfile.ZipFile(good) as z:
            check("single top dir", installer.zip_root_dir(z), "toml")
        check("verify ok", installer.verify_artifact(good, "org.toml.lang", build)[0], True)
        check("xmlId mismatch rejected", installer.verify_artifact(good, "other.plugin", build)[0], False)

        # Real toml artifact shape: no loose descriptor, it lives inside
        # toml/lib/modules/*.jar.
        inner = Path(td) / "inner.jar"
        with zipfile.ZipFile(inner, "w") as iz:
            iz.writestr("META-INF/plugin.xml",
                        make_plugin_xml("org.toml.lang", "261.22158.185", "261.22158", "261.*"))
        nested = Path(td) / "nested.zip"
        with zipfile.ZipFile(nested, "w") as z:
            z.writestr("toml/lib/modules/annotations-1.0.jar", b"not a zip")
            z.writestr("toml/lib/modules/intellij.toml.backend.jar", inner.read_bytes())
        check("descriptor inside nested jar", installer.verify_artifact(nested, "org.toml.lang", build)[0], True)

        stale = Path(td) / "stale.zip"
        with zipfile.ZipFile(stale, "w") as z:
            z.writestr("toml/META-INF/plugin.xml", make_plugin_xml("org.toml.lang", "243.1", "243", "243.*"))
        ok, err = installer.verify_artifact(stale, "org.toml.lang", build)
        check("incompatible artifact rejected", ok, False)
        check("rejection explains until-build", "until-build" in err, True)

        node = Path(td) / "nodesc.zip"
        with zipfile.ZipFile(node, "w") as z:
            z.writestr("x/lib/x.jar", "x")
        check("no descriptor rejected", installer.verify_artifact(node, "a.b", build)[0], False)

        flat = Path(td) / "flat.zip"
        with zipfile.ZipFile(flat, "w") as z:
            z.writestr("lib/x.jar", "x")
            z.writestr("META-INF/plugin.xml", make_plugin_xml("a.b", "1.0", "241"))
        with zipfile.ZipFile(flat) as z:
            check("flat zip -> None root", installer.zip_root_dir(z), None)


# ------------------------------------------------------------------ local scan

def test_scan_and_only():
    section("local scan and --only")
    with tempfile.TemporaryDirectory() as td:
        cfg = Path(td)
        plugins = cfg / "plugins"
        for name, xml_id, until in (("toml", "org.toml.lang", "243.*"), ("gittoolbox", "zielu.gittoolbox", "262.*")):
            d = plugins / name / "META-INF"
            d.mkdir(parents=True)
            (d / "plugin.xml").write_bytes(make_plugin_xml(xml_id, "1.0", "243", until))
        (cfg / "disabled_plugins.txt").write_text("zielu.gittoolbox\n", encoding="utf-8")
        ide_info = {"build_num": "261.23567", "build_full": "DS-261.23567", "data_dir": "DevEcoStudio26.0"}

        data = ide.scan(ide_info, cfg)
        check("scans both plugins", data["total"], 2)
        check("finds the incompatible one", [r["dir_name"] for r in data["incompatible"]], ["toml"])
        gtb = next(r for r in data["plugins"] if r["dir_name"] == "gittoolbox")
        check("disabled state read", gtb["enabled"], False)

        # --only must match on xmlId even when the directory is named differently
        by_xml = ide.scan(ide_info, cfg, only={"org.toml.lang"})
        check("--only by xmlId", [r["dir_name"] for r in by_xml["plugins"]], ["toml"])
        by_dir = ide.scan(ide_info, cfg, only={"gittoolbox"})
        check("--only by dir name", [r["dir_name"] for r in by_dir["plugins"]], ["gittoolbox"])


# ------------------------------------------------------------------ platform paths

def test_platform_paths():
    section("platform paths")
    home = "/Users/tester"
    check("mac config root",
          str(ide.config_root(system="darwin", env={}, home=home)),
          "/Users/tester/Library/Application Support/Huawei")
    check("mac cache root",
          str(ide.cache_root(system="darwin", env={}, home=home)),
          "/Users/tester/.cache/buddy_cn/deveco-plugin-doctor")

    wenv = {"APPDATA": "/w/Roaming", "LOCALAPPDATA": "/w/Local"}
    whome = "/w/Users/t"
    check("win config roots: roaming then local",
          [str(p) for p in ide.config_roots(system="win32", env=wenv, home=whome)],
          ["/w/Roaming/Huawei", "/w/Local/Huawei"])
    check("win cache uses LOCALAPPDATA",
          str(ide.cache_root(system="win32", env=wenv, home=whome)),
          "/w/Local/deveco-plugin-doctor")
    check("BUDDY_CACHE overrides the platform default",
          str(ide.cache_root(system="win32", env={"BUDDY_CACHE": "/c"}, home=whome)),
          "/c/deveco-plugin-doctor")

    # The log layout differs per platform. A single wrong '/log' segment makes
    # post-check find nothing and report a clean bill of health, which is worse
    # than crashing - so this assertion is the point of the test.
    mac_log = str(ide.log_file("DevEcoStudio26.0", system="darwin", env={}, home=home))
    win_log = str(ide.log_file("DevEcoStudio26.0", system="win32", env=wenv, home=whome))
    check("mac log sits directly under the version dir", mac_log,
          "/Users/tester/Library/Logs/Huawei/DevEcoStudio26.0/idea.log")
    check("win log nests under a log/ dir", win_log,
          "/w/Local/Huawei/DevEcoStudio26.0/log/idea.log")
    check("mac log has no log segment", "/log/" in mac_log, False)
    check("win log has a log segment", "/log/" in win_log, True)
    check("glob matches the platform layout",
          (ide.log_glob(system="darwin"), ide.log_glob(system="win32")),
          ("*/idea.log", "*/log/idea.log"))
    check("missing data dir yields no log path", ide.log_file("", system="win32", env=wenv, home=whome), None)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        # Windows-style install: build.txt at the root, no Contents/Resources.
        root_install = tmp / "DevEco Studio 26.0"
        root_install.mkdir()
        (root_install / "build.txt").write_text("DS-261.23567.138.36.2600851\n", encoding="utf-8")
        (root_install / "product-info.json").write_text(
            '{"version": "26.0.0.851", "dataDirectoryName": "DevEcoStudio26.0"}', encoding="utf-8")
        found = ide.find_ide(str(root_install))
        check("flat (Windows-style) install layout", found["build_num"], "261.23567.138.36.2600851")
        check("reads dataDirectoryName", found["data_dir"], "DevEcoStudio26.0")

        # Install candidates: machine-wide and per-user.
        pf = tmp / "PF"
        (pf / "Huawei" / "DevEco Studio 26.0").mkdir(parents=True)
        local = tmp / "Local"
        (local / "Programs" / "Huawei" / "DevEco Studio").mkdir(parents=True)
        cands = [str(p) for p in ide._ide_candidates(
            None, system="win32", env={"ProgramFiles": str(pf), "LOCALAPPDATA": str(local)}, home=str(tmp))]
        check("finds machine-wide install", any(c.endswith("DevEco Studio 26.0") for c in cands), True)
        check("finds per-user install", any("Programs" in c for c in cands), True)

        # find_config must search every root, not just the first.
        a, b = tmp / "Roam" / "Huawei", tmp / "LocalAppData" / "Huawei"
        (b / "DevEcoStudio26.0" / "plugins").mkdir(parents=True)
        original = ide.config_roots
        try:
            ide.config_roots = lambda system=None, env=None, home=None: [a, b]
            cfg = ide.find_config({"data_dir": "DevEcoStudio26.0"})
            check("find_config searches past the first root", str(cfg), str(b / "DevEcoStudio26.0"))
        finally:
            ide.config_roots = original


# ------------------------------------------------------------------ log window

def test_post_check_window():
    section("post-check log window")
    old = [
        "2026-05-24 01:00:00,000 [  1] INFO - PluginException: old failure",
        "2026-05-24 01:00:01,000 [  1] INFO - AppStarter - IDE: DevEco Studio (build #DS-243.1)",
        "2026-05-24 01:00:02,000 [  1] INFO - all good",
    ]
    check("window starts at last banner", report.window_start(old), 1)
    check("no banner -> scan whole file", report.window_start(["x", "y"]), 0)

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        logdir = root / "DevEcoStudio26.0"
        logdir.mkdir()
        (logdir / "idea.log").write_text("\n".join([
            "2026-05-24 01:00:00,000 [  1] INFO - PluginException: stale failure",
            "2026-05-24 01:00:01,000 [  1] INFO - AppStarter - IDE: DevEco Studio (build #DS-243.1)",
            "2026-10-30 12:00:00,000 [  1] INFO - AppStarter - IDE: DevEco Studio (build #DS-261.1)",
            "2026-10-30 12:00:05,000 [  1] ERROR - Failed to load plugin Toml [Plugin: org.toml.lang]",
            # Deprecation notice from a bundled plugin: fires on every start and
            # must not be reported as an install regression.
            "2026-10-30 12:00:06,000 [  1] ERROR - com.intellij.diagnostic.PluginException: "
            "Migrate X to ProjectActivity [Plugin: com.huawei.ohos]",
            # Untagged failure: cannot be attributed, must stay visible.
            "2026-10-30 12:00:07,000 [  1] ERROR - PluginException: something else broke",
        ]), encoding="utf-8")
        other = root / "DevEcoStudio6.0"
        other.mkdir()
        (other / "idea.log").write_text("2026-05-01 00:00:00,000 INFO - PluginException: other version",
                                        encoding="utf-8")

        original = ide.log_root
        try:
            ide.log_root = lambda system=None, env=None, home=None: root
            res = report.post_check({"data_dir": "DevEcoStudio26.0"}, logdir)
            check("only the current version's log", len(res["checked"]), 1)
            check("stale failure ignored", len(res["hits"]), 3)

            res = report.post_check({"data_dir": "DevEcoStudio26.0"}, logdir, user_ids={"org.toml.lang"})
            mine = [h for h in res["hits"] if h["user_plugin"] is not False]
            noise = [h for h in res["hits"] if h["user_plugin"] is False]
            check("actionable = tagged-user + untagged", len(mine), 2)
            check("tagged user plugin resolves to True",
                  [h["user_plugin"] for h in mine if h["plugin"] == "org.toml.lang"], [True])
            check("untagged stays visible as unattributed",
                  [h["user_plugin"] for h in mine if h["plugin"] is None], [None])
            check("bundled deprecation classified as noise", len(noise), 1)
            check("noise carries the plugin id", noise[0]["plugin"], "com.huawei.ohos")

            res_all = report.post_check({"data_dir": "DevEcoStudio26.0"}, logdir, all_logs=True)
            check("--all-logs opts in to other versions", len(res_all["checked"]), 2)
            check("no duplicate entries", len(set(res_all["checked"])), len(res_all["checked"]))
        finally:
            ide.log_root = original


# ------------------------------------------------------------------ rendering

def test_render():
    section("report rendering")
    data = {
        "ide": {"version": "26.0.0.851", "build_full": "DS-261.23567.138.36.2600851"},
        "build": "261.23567.138.36.2600851",
        "build_short": "261.23567",
        "host": {"os": "macos", "arch": "arm64"},
        "scan": {"plugins_dir": "/tmp/plugins"},
        "errors": [],
        "actions": [
            {"name": "Toml", "xml_id": "org.toml.lang", "dir_name": "toml", "version": "243.23654.183",
             "since": "243.23654", "until": "243.*", "compatible": False, "status": "upgrade",
             "enabled": True, "target": {"version": "261.22158.185"}, "action": "本地版本不兼容"},
            {"name": "Copilot", "xml_id": "com.github.copilot", "dir_name": "copilot",
             "version": "1.7.1-243", "since": "243.0", "until": None, "compatible": True, "status": "outdated",
             "enabled": False, "target": {"version": "1.20.0-261-macos-arm64"}, "action": "本地可用但落后"},
            {"name": "Broken", "xml_id": "a.broken", "dir_name": "broken", "version": "1.0",
             "since": "243", "until": "243.*", "compatible": False, "status": "reinstall",
             "enabled": True, "target": {"version": "1.0"}, "action": "建议重装"},
        ],
    }
    md = report.render_markdown(data)
    check("has header", "插件兼容性报告" in md, True)
    check("counts by verdict not status", "**2 个不兼容**" in md, True)
    check("reinstall is labelled", "需重装" in md, True)
    check("marks disabled", "已禁用" in md, True)
    check("renders no-until", "无上限" in md, True)

    data["actions"][0]["history_truncated"] = True
    check("warns on truncated history", "历史版本列表未取完" in report.render_markdown(data), True)


def main():
    for fn in (test_version_algebra, test_build_range, test_variants, test_decide_status,
               test_best_update, test_find_best_paging, test_plugin_xml, test_descriptor_discovery,
               test_artifact_verification, test_scan_and_only, test_platform_paths,
               test_post_check_window, test_render):
        fn()
    print("")
    if FAILED:
        print("FAILED (%d)" % len(FAILED))
        for f in FAILED:
            print("  - %s" % f)
        return 1
    print("ALL PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
