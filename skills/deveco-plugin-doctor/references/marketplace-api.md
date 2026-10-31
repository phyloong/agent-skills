# JetBrains Marketplace API — verified contract

All facts below were verified against the live marketplace on 2026-10-30 and
re-verified on 2026-10-31 from a machine running DevEco Studio 26.0.0.851
(`DS-261.23567.138.36.2600851`). Re-verify only if a call starts failing; do
not re-derive from blog posts.

Send a browser-ish `User-Agent`; an empty UA is throttled.

## 1. xmlId → numeric plugin id

```
GET https://plugins.jetbrains.com/api/plugins?xmlId=<xmlId>&family=INTELLIJ
```

- Returns the plugin object: `{id, name, xmlId, description, ...}`.
- `family=INTELLIJ` is **mandatory**; without it the API answers
  `400 Parameter 'family' should be specified`.
- The parameter is singular `xmlId`. `xmlIds` (plural) fails with
  `400 Parameter 'xmlId' should be specified`.
- Unknown xmlId → HTTP 404. Treat as "not on the marketplace" — but **not**
  immediately as "self-built": the id may belong to an IDE-bundled plugin or a
  vendor-private channel. Cross-check `bundled_plugins.txt` first (see
  `compat-rules.md`); only then report the softened "IDE 自带 / 私有渠道 / 自编译"
  wording.
- There is **no** `/api/search/plugins` endpoint — it returns
  `{"statusCode":400,"message":"Bad request"}`. Do not use it.

## 2. Version history with compatibility ranges

```
GET https://plugins.jetbrains.com/api/plugins/<numericId>/updates?size=200
```

Returns a list. The fields that matter:

| field | meaning |
|---|---|
| `id` | update id — use it for the download URL |
| `version` | display version, e.g. `261.22158.185`, `1.20.0-261-macos-arm64` |
| `since` / `until` | declared build range, same semantics as `plugin.xml` |
| `channel` | `""` = stable, `eap`/`beta` otherwise |
| `file` | artifact path, e.g. `8195/989161/toml-261.22158.185.zip` |
| `cdate` | publish time in **milliseconds as a string** — sort by this, never by version string |
| `listed`, `approve` | `false` for pulled or pending builds; filter them out |

`size` does **not** work as a "give me everything" knob: the server caps a
response at **100 entries regardless of what you ask for** (measured: `size=100`,
`size=200` and `size=5000` all return 100).

**Pagination is `page`, 1-based — not `offset`.** Re-verified 2026-10-31:

```
GET /api/plugins/8195/updates?size=5&page=2   # entries 6–10
GET /api/plugins/8195/updates?size=5&offset=5 # entries 1–5 AGAIN (offset ignored)
```

`page=0` behaves like `page=1`. This is a silent trap: a client using `offset`
loops over page 1 forever, never reaches older builds, and may report "history
truncated" without ever seeing the rest. Any client that sends one request and
concludes "no compatible version exists" is wrong for a plugin with more than
100 releases — it must page with `page`, and distinguish "history exhausted"
from "stopped paging".

The feed is **not strictly sorted by `cdate`**: GitToolBox (id 7499) page 1
contains `600.1.13+241` with a newer `cdate` than the entry before it. So the
client must inspect every page in its budget and keep the highest-cdate
compatible candidate; returning the first page with a hit can miss the newest
compatible build.

The client budget is 50 pages (5,000 updates). A scan that exhausts the budget
is reported as truncated, because the selected target may not be the newest
compatible build; it is never silently presented as the newest.

Sorting by `cdate` is not a nicety: version strings across branches
(`2025.3.9`, `261.22158.185`, `600.3.6+261`) do not order lexicographically or
numerically in any useful way.

**Ordering:** the endpoint returns entries newest-first (verified 2026-10-30:
`org.toml.lang` page 1 ran `1793353776000, 1792750931000, 1792064189000, ...`).
The client still sorts each batch by `cdate` and keeps the highest-cdate
compatible candidate across pages, so the selected target is always the newest
**compatible stable** update — never "the first one that happened to match".
If a feed ever comes back unordered, the client keeps paging instead of
returning the first hit.

## 3. Download — two ways, prefer the direct one

**Direct (recommended, no redirect):**

```
https://downloads.marketplace.jetbrains.com/files/<file>
```

where `<file>` is the `file` field verbatim. Returns `200` with the zip.

`https://plugins.jetbrains.com/files/<file>` also works but answers `301` to the
`downloads.marketplace.jetbrains.com` host.

**By update id (fallback when `file` is absent):**

```
https://plugins.jetbrains.com/plugin/download?updateId=<update id>
```

Answers `301` with a **relative** `Location` such as
`/files/8195/989161/toml-261.22158.185.zip?updateId=989161&pluginId=8195`.
Resolve it against `https://plugins.jetbrains.com`.

## 4. The trap: `pluginManager?action=download` is not a compatibility oracle

```
GET https://plugins.jetbrains.com/pluginManager?action=download&id=<xmlId>&build=<build>
```

This endpoint is widely used and is **unsafe to trust** for two independent
reasons:

**It answers for any build.** Requesting `org.toml.lang` with `build=203.1`
still returns `301`, pointing at the 2022-era
`intellij-toml-0.2.131.3366-202.zip`. A redirect is not a compatibility verdict;
the version in the filename must be checked against `since`/`until` yourself.

**It picks the platform for you, and guesses wrong.** With no OS hint it
resolved GitHub Copilot to `github-copilot-intellij-1.20.0-261-linux-arm64.zip`
on a macOS/arm64 host. Installing that yields a plugin whose native binaries
cannot load.

Use it only as a last-resort id resolver: its `Location` query string carries
`pluginId=<numericId>`, which is a reliable way to get the numeric id when
`/api/plugins?xmlId=` is unavailable.

## 5. Artifact layout

Modern artifacts put the descriptor **inside** a nested jar:

```
toml/lib/modules/intellij.toml.backend.jar   <- META-INF/plugin.xml lives here
toml/lib/modules/intellij.toml.frontend.jar
```

Older/simple ones have it loose at the zip's second level
(`<name>/META-INF/plugin.xml`). Any verification code must handle both, and
must skip `annotations-*.jar` (which has no descriptor).
