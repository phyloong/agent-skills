#!/usr/bin/env python3
"""Offline contract test for the plugin doctor — no network, no installed IDE.

Run after touching any decision logic:
    ../run.sh self-test          # macOS / Linux
    ..\run.cmd self-test         # Windows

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


def patch_log_layout(root):
    """Pin the log layout so tests do not depend on the host OS.

    `ide.log_file` is deliberately platform-specific (Windows nests under
    `log/`); the tests build one flat layout and must override the resolver, not
    re-implement the platform rules.
    """
    original = (ide.log_root, ide.log_file, ide.log_glob)
    ide.log_root = lambda system=None, env=None, home=None: root
    ide.log_file = lambda data_dir, system=None, env=None, home=None: root / data_dir / "idea.log"
    ide.log_glob = lambda system=None: "*/idea.log"
    return original


def restore_log_layout(original):
    ide.log_root, ide.log_file, ide.log_glob = original


PLUGIN_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<idea-plugin>
  <id>%s</id>
  <name>%s</name>
  <version>%s</version>
  <idea-version since-build="%s"%s/>
</idea-plugin>
"""


def make_plugin_xml(xml_id, version, since, until=None, name="Demo"):
    until_attr = ' until-build="%s"' % until if until else ""
    return PLUGIN_XML % (xml_id.encode(), name.encode(), version.encode(),
                         since.encode(), until_attr.encode())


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

    # The no-downgrade check may only order versions from the same numeric
    # family; cross-scheme strings are not comparable.
    check("same family is comparable", compat.versions_comparable("600.3.6+261", "600.3.4+261"), True)
    check("variant suffix is comparable",
          compat.versions_comparable("1.7.1-243", "1.20.0-261-macos-arm64"), True)
    check("different majors in the same scheme are comparable",
          compat.versions_comparable("2.0.0", "1.0.0"), True)
    check("year vs year is comparable",
          compat.versions_comparable("2024.1", "2025.2"), True)
    check("year vs build scheme is not comparable",
          compat.versions_comparable("2025.3.9", "261.22158.185"), False)
    check("empty is not comparable", compat.versions_comparable("", "1.0"), False)
    check("non-version text is not comparable",
          compat.versions_comparable("nightly", "1.0"), False)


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

    # Regression: target is None used to be checked before the local verdict,
    # so an unreadable descriptor on an off-market plugin became no-compatible.
    check("unreadable descriptor beats market absence",
          compat.decide_status(None, None, None, on_market=False)[0], "unknown")

    # A bundled id is never upgraded from the marketplace: the IDE already owns
    # that id, and installing a marketplace copy would shadow it.
    check("bundled + local incompatible + bundled compatible -> stale-copy",
          compat.decide_status(bad, "6.1.1.300", None, bundled={"compatible": True})[0],
          "stale-copy")
    check("bundled verdict wins over a marketplace target",
          compat.decide_status(bad, "6.1.1.300", {"version": "9.9"},
                               bundled={"compatible": True})[0], "stale-copy")
    got = compat.decide_status(bad, "6.1.1.300", None,
                               bundled={"compatible": True}, loaded="custom")
    check("stale-copy notes that the user copy is the one loading",
          "当前在加载" in got[1], True)
    got = compat.decide_status(bad, "6.1.1.300", None,
                               bundled={"compatible": True}, loaded="bundled")
    check("stale-copy keeps the bundled-provides wording otherwise",
          "实际由自带版本提供" in got[1], True)
    check("BundledCopy value is accepted",
          compat.decide_status(bad, "1.0", None,
                               bundled=compat.BundledCopy(compatible=True))[0],
          "stale-copy")
    check("stale-copy is not actionable", "stale-copy" in compat.ACTIONABLE, False)
    got = compat.decide_status(bad, "1.0", None, bundled={"compatible": False})
    check("bundled and also incompatible -> no-compatible", got[0], "no-compatible")
    check("no-compatible explains the bundled copy", "自带版本" in got[1], True)
    check("bundled but unreadable -> stale-copy with caveat",
          compat.decide_status(bad, "1.0", None, bundled=True)[0], "stale-copy")
    check("bundled + local compatible -> ok",
          compat.decide_status(good, "1.0", None, bundled={"compatible": True})[0], "ok")

    # When the market is absent but the id is not bundled, say so softly and
    # still return not-on-market.
    got = compat.decide_status(bad, version, None, bundled=False, on_market=False)
    check("not bundled + off-market -> not-on-market", got[0], "not-on-market")
    check("off-market wording is softened", "自编译" in got[1], True)

    # The marketplace target is the newest compatible update, but never
    # downgrade a working local copy that is newer than it.
    check("newer local is not downgraded",
          compat.decide_status(good, "2.0.0", {"version": "1.0.0"})[0], "ok")
    check("older local is still outdated",
          compat.decide_status(good, "1.0.0", {"version": "2.0.0"})[0], "outdated")
    # Cross-scheme strings are not ordered; fall back to the normal verdict
    # instead of keeping an old copy based on a meaningless comparison.
    check("cross-scheme local version is not treated as newer",
          compat.decide_status(good, "2025.3.9", {"version": "261.22158.185"})[0],
          "outdated")


def test_id_similarity():
    section("near-miss plugin ids")
    disabled = "com.huawei.intelligent-coding-assistant"
    codegenie = "com.huawei.deveco.intelligent-assistant"
    check("CodeGenie and the disabled id are near",
          compat.id_similarity(disabled, codegenie) >= 0.5, True)
    check("unrelated ids are not near",
          compat.id_similarity("org.toml.lang", "com.github.copilot") >= 0.5, False)
    check("exact id scores 1.0", compat.id_similarity(codegenie, codegenie), 1.0)
    check("substring scores high",
          compat.id_similarity("com.foo", "com.foo.bar"), 0.9)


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

    # Several compatible updates in one batch: always the newest (highest cdate),
    # never the first in API order.
    mixed = [update(6, "261.1", "261", "", cdate="100"),
             update(7, "261.9", "261", "", cdate="300"),
             update(8, "261.5", "261", "", cdate="200")]
    check("picks newest compatible in a batch", market.best_update(mixed, build)["id"], 7)


def _fake_updates(pages, page_size=100):
    def fake(plugin_id, size=page_size, page=1, timeout=25):
        idx = page - 1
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

        # A compatible build on page 1 does not stop the scan: the feed is not
        # strictly cdate-sorted, so a later page can still win.
        page1_hit = [update(4000 + i, "261.%d" % i, "261", "261.*", cdate=str(100 - i))
                     for i in range(100)]
        market.updates = _fake_updates([page1_hit, []])
        found, meta = market.find_best(1, build)
        check("first-hit page still returned", (found or {}).get("id"), 4000)
        check("continues past the first hit", meta["scanned"], 100)

        # The newest compatible build may be on a later page even when page 1
        # already has one.
        page_a = [update(5000 + i, "261.%d" % i, "261", "261.*", cdate=str(100 - i))
                  for i in range(100)]
        page_b = [update(6000 + i, "261.99.%d" % i, "261", "261.*", cdate=str(900 - i))
                  for i in range(100)]
        market.updates = _fake_updates([page_a, page_b, []])
        found, meta = market.find_best(1, build)
        check("newest compatible across pages", (found or {}).get("id"), 6000)
        check("scans both pages", meta["scanned"], 200)
    finally:
        market.updates = original


def test_updates_query_contract():
    section("marketplace paging query")
    original = market.http_json
    seen = []

    def capture(url, timeout=25):
        seen.append(url)
        return []
    try:
        market.http_json = capture
        market.updates(123, size=50, page=3)
    finally:
        market.http_json = original
    check("uses the page parameter", "page=3" in seen[0], True)
    # Regression: the server ignores `offset`, so every "next page" would
    # silently return page 1 and the scan could never reach older builds.
    check("does not send offset", "offset=" in seen[0], False)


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


def test_bundled_same_id():
    section("bundled same-id detection")
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        cfg = root / "cfg"
        cfg.mkdir()
        (cfg / "bundled_plugins.txt").write_text(
            "# bundled plugins, one per line\n"
            "com.huawei.deveco.intelligent-assistant|AI\n"
            "com.huawei.cangjie-support-plugin|Language\n"
            "\n", encoding="utf-8")
        ids = ide.bundled_ids(cfg)
        check("reads the first pipe field", sorted(ids),
              ["com.huawei.cangjie-support-plugin", "com.huawei.deveco.intelligent-assistant"])
        check("not-listed id is not bundled", "com.intellij.plugins.vscodekeymap" in ids, False)

        install = root / "install"
        pdir = install / "plugins" / "codegenie-plugin" / "META-INF"
        pdir.mkdir(parents=True)
        (pdir / "plugin.xml").write_bytes(make_plugin_xml(
            "com.huawei.deveco.intelligent-assistant", "26.0.0.851", "223.0", "261.*",
            name="CodeGenie"))
        ide_info = {"install": str(install), "resource_root": str(install),
                    "build_num": "261.23567"}
        meta = ide.bundled_meta(ide_info, "com.huawei.deveco.intelligent-assistant")
        check("reads bundled version", meta["version"], "26.0.0.851")
        check("bundled range is re-judged", meta["compatible"], True)
        check("unknown bundled id -> None", ide.bundled_meta(ide_info, "x.y"), None)

        # A stale bundled copy (upper bound on an older branch) must not be
        # reported as compatible; this is the "no-compatible, wait for IDE" arm.
        stale_install = root / "stale"
        spdir = stale_install / "plugins" / "old" / "META-INF"
        spdir.mkdir(parents=True)
        (spdir / "plugin.xml").write_bytes(make_plugin_xml("a.old", "1.0", "223", "243.*"))
        stale_info = {"install": str(stale_install), "resource_root": str(stale_install),
                      "build_num": "261.23567"}
        check("stale bundled copy is incompatible",
              ide.bundled_meta(stale_info, "a.old")["compatible"], False)

        # Descriptor only inside <dir>/lib/*.jar: the bounded lookup must find
        # it without recursing through the whole plugin tree.
        libdir = install / "plugins" / "jarred-plugin" / "lib"
        libdir.mkdir(parents=True)
        with zipfile.ZipFile(libdir / "jarred-26.0.jar", "w") as z:
            z.writestr("META-INF/plugin.xml",
                       make_plugin_xml("a.jarred", "26.0.0.1", "223", "261.*"))
        jarred = ide.bundled_meta(ide_info, "a.jarred")
        check("finds bundled descriptor in lib/*.jar", jarred["version"], "26.0.0.1")
        check("lib/*.jar verdict is re-judged", jarred["compatible"], True)

        # A caller that already knows the id is bundled still gets a verdict
        # when the descriptor cannot be read, instead of "not bundled".
        missing = ide.bundled_meta(ide_info, "a.missing", assume_present=True)
        check("assume_present yields an unknown verdict", missing["compatible"], None)

        # macOS layout: <app>/Contents/plugins, not Contents/Resources/plugins.
        mac = {"resource_root": str(root / "DevEco.app" / "Contents" / "Resources")}
        check("macOS bundled dir", str(ide.plugins_install_dir(mac)),
              str(root / "DevEco.app" / "Contents" / "plugins"))

        # The contract the report relies on: bundled=True + bundled copy
        # compatible -> stale-copy; bundled=False -> not-on-market preserved.
        check("bundled incompatible local copy becomes stale-copy",
              compat.decide_status(False, "6.1.1.300", None, bundled=meta)[0], "stale-copy")
        check("non-bundled missing plugin stays not-on-market",
              compat.decide_status(False, "1.0", None, bundled=False, on_market=False)[0],
              "not-on-market")


def test_effective_and_loaded():
    section("effective count and loaded scopes")
    with tempfile.TemporaryDirectory() as td:
        cfg = Path(td) / "cfg"
        plugins = cfg / "plugins"
        for name, xml_id, display in (
                ("toml", "org.toml.lang", "Toml"),
                ("toml-copy", "org.toml.lang", "Toml"),
                ("codegenie", "com.huawei.deveco.intelligent-assistant", "CodeGenie"),
                ("legacy", "a.legacy", "Legacy")):
            d = plugins / name / "META-INF"
            d.mkdir(parents=True)
            (d / "plugin.xml").write_bytes(make_plugin_xml(xml_id, "1.0", "241", name=display))
        (cfg / "bundled_plugins.txt").write_text(
            "com.huawei.deveco.intelligent-assistant|AI\n", encoding="utf-8")
        ide_info = {"build_num": "261.23567", "build_full": "DS-261.23567",
                    "data_dir": "DevEcoStudio26.0", "install": str(cfg),
                    "resource_root": str(cfg)}

        data = ide.scan(ide_info, cfg)
        check("dedupes by xmlId without a log", data["effective"], 3)
        check("total still counts directories", data["total"], 4)
        check("loaded is unknown without a log", data["plugins"][0]["loaded"], None)

        loaded = {"custom": ["Toml"], "bundled": ["CodeGenie"],
                  "from": str(cfg / "idea.log")}
        data = ide.scan(ide_info, cfg, loaded=loaded)
        by_dir = {r["dir_name"]: r for r in data["plugins"]}
        check("custom scope", by_dir["toml"]["loaded"], "custom")
        check("bundled scope", by_dir["codegenie"]["loaded"], "bundled")
        check("unloaded residue scope", by_dir["legacy"]["loaded"], "none")
        check("bundled flag is set", by_dir["codegenie"]["bundled"], True)
        check("effective excludes residues", data["effective"], 1)
        check("log source is reported", data["loaded_known"], True)


def test_loaded_lists_parsing():
    section("loaded plugin lists from the log")
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        logdir = root / "DevEcoStudio26.0"
        logdir.mkdir()
        (logdir / "idea.log").write_text("\n".join([
            "2026-10-30 12:00:00,000 [  1] INFO - AppStarter - IDE: DevEco Studio (build #DS-261.1)",
            "2026-10-30 12:00:01,000 [  1] INFO - Loaded custom plugins: Toml (261.22158), Other (1.0)",
            "2026-10-30 12:00:01,001 [  1] INFO - Loaded bundled plugins: CodeGenie (26.0.0.851)",
        ]), encoding="utf-8")
        original = patch_log_layout(root)
        try:
            loaded = report.loaded_lists({"data_dir": "DevEcoStudio26.0"}, logdir)
        finally:
            restore_log_layout(original)
        check("parses custom names", loaded["custom"], ["Toml", "Other"])
        check("parses bundled names", loaded["bundled"], ["CodeGenie"])
        check("records the source log", Path(loaded["from"]).name, "idea.log")


# ------------------------------------------------------------------ platform paths

def test_platform_paths():
    section("platform paths")
    home = "/Users/tester"
    # Compare Path objects, not strings: on Windows `Path("/Users/x")` renders
    # with backslashes, which is the same path and must not fail the test.
    check("mac config root",
          Path(str(ide.config_root(system="darwin", env={}, home=home))),
          Path("/Users/tester/Library/Application Support/Huawei"))
    check("mac cache root",
          Path(str(ide.cache_root(system="darwin", env={}, home=home))),
          Path("/Users/tester/.cache/buddy_cn/deveco-plugin-doctor"))

    wenv = {"APPDATA": "/w/Roaming", "LOCALAPPDATA": "/w/Local"}
    whome = "/w/Users/t"
    check("win config roots: roaming then local",
          [Path(str(p)) for p in ide.config_roots(system="win32", env=wenv, home=whome)],
          [Path("/w/Roaming/Huawei"), Path("/w/Local/Huawei")])
    check("win cache uses LOCALAPPDATA",
          Path(str(ide.cache_root(system="win32", env=wenv, home=whome))),
          Path("/w/Local/deveco-plugin-doctor"))
    check("BUDDY_CACHE overrides the platform default",
          Path(str(ide.cache_root(system="win32", env={"BUDDY_CACHE": "/c"}, home=whome))),
          Path("/c/deveco-plugin-doctor"))

    # The log layout differs per platform. A single wrong 'log' segment makes
    # post-check find nothing and report a clean bill of health, which is worse
    # than crashing - so this assertion is the point of the test.
    mac_log = ide.log_file("DevEcoStudio26.0", system="darwin", env={}, home=home)
    win_log = ide.log_file("DevEcoStudio26.0", system="win32", env=wenv, home=whome)
    check("mac log sits directly under the version dir", mac_log,
          Path("/Users/tester/Library/Logs/Huawei/DevEcoStudio26.0/idea.log"))
    check("win log nests under a log/ dir", win_log,
          Path("/w/Local/Huawei/DevEcoStudio26.0/log/idea.log"))
    check("mac log has no log segment", "log" in mac_log.parts, False)
    check("win log has a log segment", "log" in win_log.parts, True)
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

        original = patch_log_layout(root)
        try:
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
            restore_log_layout(original)


def test_post_check_severity_and_baseline():
    section("post-check severity and baseline")
    check("migrate notice is a deprecation",
          report.classify("PluginException: Migrate A to ProjectActivity"), "deprecation")
    check("explicit load failure beats a deprecated mention",
          report.classify("Failed to load plugin X: deprecated API"), "load-failure")
    check("explicit load failure beats a Migrate mention",
          report.classify("Failed to load plugin X: Migrate Y to ProjectActivity"),
          "load-failure")
    check("missing dependency", report.classify("Plugin X requires plugin Y"), "missing-dependency")

    dep = ("com.intellij.diagnostic.PluginException: Migrate %s to ProjectActivity "
           "[Plugin: com.huawei.cangjie-support-plugin]")
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        logdir = root / "DevEcoStudio26.0"
        logdir.mkdir()
        (logdir / "idea.log").write_text("\n".join([
            # Previous start: the same class of deprecation already existed.
            "2026-10-29 10:00:00,000 [  1] INFO - AppStarter - IDE: DevEco Studio (build #DS-261.1)",
            "2026-10-29 10:00:05,000 [  2] ERROR - " + (dep % "OldActivity"),
            "2026-10-30 12:00:00,000 [  1] INFO - AppStarter - IDE: DevEco Studio (build #DS-261.1)",
            # Different class name, same signature: must be 既存, not a regression.
            "2026-10-30 12:00:05,000 [  2] ERROR - " + (dep % "CangjieStartupActivity"),
            "2026-10-30 12:00:06,000 [  2] ERROR - " + (dep % "CangjieEditorActivity"),
            # Real failure introduced by the install.
            "2026-10-30 12:00:07,000 [  2] ERROR - Failed to load plugin Toml [Plugin: org.toml.lang]",
            "2026-10-30 12:00:08,000 [  2] ERROR - Plugin 'X' requires plugin 'Y' to be installed "
            "[Plugin: org.toml.lang]",
            # Untagged deprecation chatter is not a plugin hit.
            "2026-10-30 12:00:09,000 [  2] INFO - some deprecated API was used",
        ]), encoding="utf-8")

        original = patch_log_layout(root)
        try:
            res = report.post_check({"data_dir": "DevEcoStudio26.0"}, logdir,
                                    user_ids={"org.toml.lang"})
        finally:
            restore_log_layout(original)

    check("baseline is available", res["baseline_available"], True)
    check("untagged deprecated chatter ignored", len(res["hits"]), 4)

    deprecations = [h for h in res["hits"] if h["severity"] == "deprecation"]
    failures = [h for h in res["hits"] if h["severity"] == "load-failure"]
    deps = [h for h in res["hits"] if h["severity"] == "missing-dependency"]
    check("two deprecations classified", len(deprecations), 2)
    check("both deprecations are existing",
          sorted(h["baseline"] for h in deprecations), ["existing", "existing"])
    check("load failure classified", len(failures), 1)
    check("load failure is new", failures[0]["baseline"], "new")
    check("dependency failure classified", len(deps), 1)

    counts = report.summarise(res["hits"])
    check("deprecation summary counts existing", counts["deprecation"]["existing"], 2)
    check("load summary counts new", counts["load-failure"]["new"], 1)
    check("dependencies are blocking", report.needs_rollback(deps), True)
    check("deprecations alone do not trigger rollback",
          report.needs_rollback(deprecations), False)
    check("existing failures do not trigger rollback",
          report.needs_rollback([dict(failures[0], baseline="existing")]), False)


# ------------------------------------------------------------------ rendering

def test_render():
    section("report rendering")
    data = {
        "ide": {"version": "26.0.0.851", "build_full": "DS-261.23567.138.36.2600851"},
        "build": "261.23567.138.36.2600851",
        "build_short": "261.23567",
        "host": {"os": "macos", "arch": "arm64"},
        "scan": {"plugins_dir": "/tmp/plugins", "effective": 4, "loaded_known": True,
                 "disabled": ["com.huawei.intelligent-coding-assistant"]},
        "errors": [],
        "actions": [
            {"name": "Toml", "xml_id": "org.toml.lang", "dir_name": "toml", "version": "243.23654.183",
             "since": "243.23654", "until": "243.*", "compatible": False, "status": "upgrade",
             "enabled": True, "loaded": "custom", "target": {"version": "261.22158.185"},
             "action": "本地版本不兼容"},
            {"name": "Copilot", "xml_id": "com.github.copilot", "dir_name": "copilot",
             "version": "1.7.1-243", "since": "243.0", "until": None, "compatible": True,
             "status": "outdated", "enabled": False, "loaded": "custom",
             "target": {"version": "1.20.0-261-macos-arm64"}, "action": "本地可用但落后"},
            {"name": "Broken", "xml_id": "a.broken", "dir_name": "broken", "version": "1.0",
             "since": "243", "until": "243.*", "compatible": False, "status": "reinstall",
             "enabled": True, "loaded": "none", "target": {"version": "1.0"}, "action": "建议重装"},
            {"name": "CodeGenie", "xml_id": "com.huawei.deveco.intelligent-assistant",
             "dir_name": "codegenie", "version": "6.1.1.300", "since": "243", "until": "243.*",
             "compatible": False, "status": "stale-copy", "enabled": True, "loaded": "bundled",
             "target": None, "action": "用户目录残留副本"},
        ],
    }
    md = report.render_markdown(data)
    check("has header", "插件兼容性报告" in md, True)
    check("counts by verdict not status", "**2 个待处理的不兼容插件**" in md, True)
    check("stale copy is called out", "1 个为自带同 id 残留副本" in md, True)
    check("reinstall is labelled", "需重装" in md, True)
    check("renders the disabled column", "| 已禁用 |" in md, True)
    check("renders the runtime column", "| 运行层 |" in md, True)
    check("renders no-until", "无上限" in md, True)
    check("warns about the near-miss disabled id", "不是同一个插件" in md, True)
    check("stale copy does not get a warning marker", "自带同 id（残留副本） ⚠" in md, False)

    data["actions"][0]["history_truncated"] = True
    md_trunc = report.render_markdown(data)
    check("warns when a truncated scan may have missed a newer target",
          "更新历史未取完" in md_trunc, True)
    check("says the selected target may not be the newest",
          "所选目标可能不是最新兼容版" in md_trunc, True)
    data["actions"].append({
        "name": "NoCompat", "xml_id": "a.nocompat", "dir_name": "nocompat",
        "version": "1.0", "since": "243", "until": "243.*", "compatible": False,
        "status": "no-compatible", "enabled": True, "target": None,
        "action": "等上游", "history_truncated": True,
    })
    check("warns on truncated history for a negative verdict as well",
          "无兼容版」的结论也可能不完整" in report.render_markdown(data), True)


def main():
    for fn in (test_version_algebra, test_build_range, test_variants, test_decide_status,
               test_id_similarity, test_best_update, test_find_best_paging,
               test_updates_query_contract, test_plugin_xml,
               test_descriptor_discovery, test_artifact_verification, test_scan_and_only,
               test_bundled_same_id, test_effective_and_loaded, test_loaded_lists_parsing,
               test_platform_paths, test_post_check_window, test_post_check_severity_and_baseline,
               test_render):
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
