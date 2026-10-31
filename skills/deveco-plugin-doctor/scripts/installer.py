"""Installing artifacts into the plugin dir, and rolling back."""

import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import compat
import ide
import market

WINDOWS_IMAGE_HINTS = ("devecostudio", "deveco studio")
MAC_PROCESS_PATTERNS = ("DevEco-Studio", "devecostudio")


def ide_running():
    """Is the IDE up? Installing while it runs corrupts the plugin cache."""
    try:
        if sys.platform == "win32":
            # Decode from bytes on purpose: `text=True` uses the console codepage,
            # which can differ from tasklist's output encoding and raise on
            # non-ASCII image names. ASCII image names survive a utf-8/replace
            # decode regardless.
            proc = subprocess.run(["tasklist"], capture_output=True, timeout=20)
            out = (proc.stdout or b"").decode("utf-8", errors="replace").lower()
            return any(hint in out for hint in WINDOWS_IMAGE_HINTS)
        for pat in MAC_PROCESS_PATTERNS:
            if subprocess.run(["pgrep", "-f", pat], capture_output=True, timeout=20).returncode == 0:
                return True
    except (OSError, subprocess.SubprocessError) as e:
        # Reporting "not running" is the dangerous default: it would let an
        # install proceed against a live IDE. Say so instead of swallowing it.
        print("[warn] 无法确认 DevEco Studio 是否在运行（%s），请自行确认后再继续" % e, file=sys.stderr)
        return False
    return False


def _rmtree(path, ignore_errors=False):
    """rmtree that survives the read-only flag Windows sets on extracted files."""
    path = Path(path)
    try:
        shutil.rmtree(path)
        return
    except FileNotFoundError:
        return
    except PermissionError:
        if ignore_errors:
            return
    except OSError:
        if ignore_errors:
            return
    for p in [path, *path.rglob("*")]:
        try:
            os.chmod(p, 0o700)
        except OSError:
            pass
    try:
        shutil.rmtree(path)
    except OSError:
        if not ignore_errors:
            raise


def zip_root_dir(zf):
    """Common top-level directory of a plugin zip, or None when it is flat."""
    tops = set()
    for n in zf.namelist():
        if n.endswith("/") and n.count("/") == 1:
            tops.add(n[:-1])
        elif n.count("/") >= 1:
            tops.add(n.split("/", 1)[0])
    return tops.pop() if len(tops) == 1 else None


def verify_artifact(zip_path, expect_xml_id, build):
    """Confirm the downloaded zip is the intended plugin and still compatible."""
    with zipfile.ZipFile(zip_path) as z:
        meta = compat.descriptor_from_artifact(z)
    if not meta:
        return False, "压缩包内没有 META-INF/plugin.xml"
    if meta.get("xml_id") != expect_xml_id:
        return False, "xmlId 不匹配：期望 %s，实际 %s" % (expect_xml_id, meta.get("xml_id"))
    ok, why = compat.build_ok(build, meta.get("since"), meta.get("until"))
    if not ok:
        return False, "包内声明的兼容区间不满足当前 build：%s" % why
    return True, meta


def stamp():
    return time.strftime("%Y%m%d-%H%M%S")


def human_size(num):
    if not num:
        return "未知"
    value = float(num)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return ("%d %s" % (value, unit)) if unit == "B" else ("%.1f %s" % (value, unit))
        value /= 1024.0
    return "未知"


def list_backups(cache_root):
    root = Path(cache_root) / "backup"
    if not root.is_dir():
        return []
    return sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name, reverse=True)


def install(plan, build, dry=False, include_disabled=False, cache_root=None):
    """Apply an actionable plan. `plan` is the dict returned by doctor.build_plan."""
    if not dry and ide_running():
        raise SystemExit("检测到 DevEco Studio 正在运行，请先完全退出 IDE 再安装（插件在启动时被锁定）")

    todo = [a for a in plan["actions"] if a.get("status") in compat.ACTIONABLE]
    skipped = [a for a in todo if a.get("enabled") is False and not include_disabled]
    if skipped:
        todo = [a for a in todo if a not in skipped]
        print("跳过 %d 个已禁用插件（如确需升级加 --include-disabled）：%s"
              % (len(skipped), ", ".join(a.get("name") or a["xml_id"] for a in skipped)))
    if not todo:
        print("没有需要安装的插件。")
        return []

    plugins_dir = Path(plan["scan"]["plugins_dir"])
    if not plugins_dir.is_dir():
        raise SystemExit("插件目录不存在: %s" % plugins_dir)

    cache_root = Path(cache_root) if cache_root else ide.cache_root()
    backup_root = cache_root / "backup" / stamp()
    results = []

    for row in todo:
        target = row.get("target") or {}
        label = "%s %s -> %s" % (row.get("name") or row["xml_id"], row.get("version"), target.get("version"))
        if dry:
            # A preview that only says "will install X" cannot replace a blind
            # run. Show the exact artifact, its size, where the old copy goes,
            # and what will be checked before the directory is replaced.
            url = target.get("url") or "—"
            size = market.content_length(url) if target.get("url") else None
            backup_dir = backup_root / Path(row["dir"]).name
            build_text = (".".join(str(x) for x in build)
                          if isinstance(build, (tuple, list)) else str(build))
            print("[dry-run] 将安装 %s" % label)
            print("          下载: %s" % url)
            print("          大小: %s" % human_size(size))
            print("          备份: %s" % backup_dir)
            print("          校验: 包内 xmlId = %s；since/until 覆盖 build %s；解压后复核 xmlId"
                  % (row["xml_id"], build_text))
            results.append({"xml_id": row["xml_id"], "ok": True, "dry": True,
                            "url": url, "size": size, "backup": str(backup_dir)})
            continue

        try:
            zip_path = market.download(target, cache_root / "downloads")
        except Exception as e:
            print("[fail] 下载失败 %s: %s" % (label, e))
            results.append({"xml_id": row["xml_id"], "ok": False, "error": str(e)})
            continue

        ok, meta_or_err = verify_artifact(zip_path, row["xml_id"], build)
        if not ok:
            print("[fail] 包校验未通过 %s: %s" % (label, meta_or_err))
            results.append({"xml_id": row["xml_id"], "ok": False, "error": meta_or_err})
            continue

        old_dir = Path(row["dir"])
        backup_dir = backup_root / old_dir.name
        backup_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(old_dir, backup_dir, symlinks=True)

        try:
            with zipfile.ZipFile(zip_path) as z:
                top = zip_root_dir(z)
                _rmtree(old_dir)
                if top:
                    z.extractall(plugins_dir)
                    new_dir = plugins_dir / top
                else:
                    old_dir.mkdir(parents=True, exist_ok=True)
                    z.extractall(old_dir)
                    new_dir = old_dir
        except Exception as e:
            _rmtree(old_dir, ignore_errors=True)
            shutil.copytree(backup_dir, old_dir, symlinks=True)
            print("[fail] 解压失败已回滚 %s: %s" % (label, e))
            results.append({"xml_id": row["xml_id"], "ok": False, "error": str(e), "rolled_back": True})
            continue

        new_meta = ide.read_plugin_meta(new_dir) or {}
        verified = new_meta.get("xml_id") == row["xml_id"]
        print("[ok] %s%s -> %s" % (label, "" if verified else " (警告：目录内 xmlId 校验失败)", new_meta.get("version")))
        results.append({
            "xml_id": row["xml_id"],
            "ok": verified,
            "installed_version": new_meta.get("version"),
            "dir": str(new_dir),
            "backup": str(backup_dir),
        })

    installed = [r for r in results if r.get("ok")]
    if installed and not dry:
        print("\n已安装 %d 个，备份位于: %s" % (len(installed), backup_root))
        print("请重启 DevEco Studio，然后运行: doctor.py post-check")
    return results


def rollback(plugins_dir, backup_dir, cache_root=None, dry=False):
    """Restore the plugin dirs captured in `backup_dir`.

    The current state is snapshotted first, so a rollback is itself revertible.
    """
    plugins_dir = Path(plugins_dir)
    backup_dir = Path(backup_dir)
    if not backup_dir.is_dir():
        raise SystemExit("备份目录不存在: %s" % backup_dir)
    if not plugins_dir.is_dir():
        raise SystemExit("插件目录不存在: %s" % plugins_dir)
    if not dry and ide_running():
        raise SystemExit("检测到 DevEco Studio 正在运行，请先完全退出 IDE 再回滚")

    names = sorted(p.name for p in backup_dir.iterdir() if p.is_dir())
    if not names:
        raise SystemExit("备份目录为空: %s" % backup_dir)

    cache_root = Path(cache_root) if cache_root else ide.cache_root()
    snap = cache_root / "backup" / ("pre-rollback-" + stamp())
    restored = []
    for name in names:
        src = backup_dir / name
        dst = plugins_dir / name
        if dry:
            print("[dry-run] 将还原 %s" % name)
            restored.append(name)
            continue
        if dst.exists():
            snap.mkdir(parents=True, exist_ok=True)
            shutil.copytree(dst, snap / name, symlinks=True)
            _rmtree(dst)
        shutil.copytree(src, dst, symlinks=True)
        meta = ide.read_plugin_meta(dst) or {}
        print("[ok] 已还原 %s -> %s" % (name, meta.get("version") or "?"))
        restored.append(name)

    if dry:
        print("[dry-run] 共 %d 个目录，未改动任何文件" % len(restored))
    else:
        print("\n已还原 %d 个目录，回滚前状态的快照: %s" % (len(restored), snap))
        print("请重启 DevEco Studio。")
    return restored
