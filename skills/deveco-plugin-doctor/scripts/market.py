"""JetBrains Marketplace client: plugin lookup, version paging, download.

Contract notes (verified 2026-10-30, see references/marketplace-api.md):
  * `family=INTELLIJ` is mandatory and `xmlId` is singular.
  * The updates endpoint caps a page at 100 entries **regardless of `size`**,
    so long-lived plugins need `offset` paging — a single request silently
    truncates history and would turn "exists but older" into "no compatible
    version".
  * `pluginManager?action=download` is not used: it answers 301 for any build
    and guesses the platform wrong. Downloads go through the `file` path.
"""

import json
import os
import shutil
import urllib.error
import urllib.parse
import urllib.request

import compat

API = "https://plugins.jetbrains.com"
DOWNLOADS = "https://downloads.marketplace.jetbrains.com"
FAMILY = "INTELLIJ"
UA = "deveco-plugin-doctor/1.1 (+workbuddy skill)"

PAGE_SIZE = 100
MAX_PAGES = 10


def _open(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    return urllib.request.urlopen(req, timeout=timeout)


def http_json(url, timeout=25):
    with _open(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def lookup(xml_id, timeout=25):
    """xml id -> plugin object, or None when the marketplace does not know it."""
    q = urllib.parse.urlencode({"xmlId": xml_id, "family": FAMILY})
    try:
        return http_json("%s/api/plugins?%s" % (API, q), timeout=timeout)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def updates(plugin_id, size=PAGE_SIZE, offset=0, timeout=25):
    q = urllib.parse.urlencode({"size": size, "offset": offset})
    items = http_json("%s/api/plugins/%s/updates?%s" % (API, plugin_id, q), timeout=timeout)
    return items if isinstance(items, list) else []


def best_update(items, build, os_name=None, arch=None):
    """Newest stable, approved update that this build and this host can run."""
    pool = [i for i in items if (i.get("channel") or "") == ""]
    pool = [i for i in pool if i.get("listed", True) and i.get("approve", True)]
    pool = [i for i in pool if compat.build_ok(build, i.get("since"), i.get("until"))[0]]
    pool = compat.select_variant(pool, os_name=os_name, arch=arch)
    if not pool:
        return None
    pool.sort(key=lambda i: int(i.get("cdate") or 0), reverse=True)
    return pool[0]


def find_best(plugin_id, build, page=PAGE_SIZE, max_pages=MAX_PAGES, timeout=25):
    """Page through history until a compatible build appears.

    Returns (target or None, meta) where meta carries how much was scanned and
    whether the history was exhausted — a truncated scan must not be reported
    to the user as "the vendor published nothing compatible".
    """
    offset = 0
    scanned = 0
    for _ in range(max_pages):
        batch = updates(plugin_id, size=page, offset=offset, timeout=timeout)
        if not batch:
            return None, {"scanned": scanned, "exhausted": True}
        scanned += len(batch)
        hit = best_update(batch, build)
        if hit:
            return hit, {"scanned": scanned, "exhausted": True}
        if len(batch) < page:
            return None, {"scanned": scanned, "exhausted": True}
        offset += page
    return None, {"scanned": scanned, "exhausted": False}


def download_url(update):
    file_rel = update.get("file")
    if file_rel:
        return "%s/files/%s" % (DOWNLOADS, file_rel.lstrip("/"))
    return "%s/plugin/download?updateId=%s" % (API, update["id"])


def download(update, dest_dir, timeout=120):
    """Fetch the artifact into dest_dir, reusing a previous download if intact."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    url = download_url(update)
    name = os.path.basename(urllib.parse.urlparse(url).path) or ("plugin-%s.zip" % update["id"])
    dest = dest_dir / name
    if dest.is_file() and dest.stat().st_size > 0:
        return dest
    part = dest.with_suffix(dest.suffix + ".part")
    try:
        with _open(url, timeout=timeout) as resp, open(part, "wb") as fh:
            shutil.copyfileobj(resp, fh)
    except Exception:
        if part.exists():
            part.unlink()
        raise
    part.replace(dest)
    return dest
