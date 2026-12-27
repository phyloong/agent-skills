# AGENTS.md

Guidance for coding agents (Claude Code, OpenCode, etc.) working in this repository.

This is a personal collection of coding-agent skills, distributed via the [`skills`](https://skills.sh) CLI. There is no repo-wide build, lint, or test pipeline — the artifacts are the skill documents. The exceptions are two offline self-tests: `gitcode-pr-review/scripts/test_parse.py`, which must be run whenever that skill's parser or report format changes, and `deveco-plugin-doctor/scripts/test_compat.py`, which must be run whenever that skill's decision logic, artifact verification or report format changes. Both need no network and no installed IDE. Correctness of structure and conventions matters more than tooling.

## Commit messages

Commit messages must follow the [Conventional Commits specification](https://www.conventionalcommits.org/en/v1.0.0/).

## Repository purpose and structure

```
skills/
  <name>/
    SKILL.md            # exactly this casing (all caps)
archive/
  <name>/               # retired skills, not installed or synced
```

- One skill per directory; the directory name must equal the frontmatter `name` (lowercase, hyphen-separated, 1–64 chars).
- `SKILL.md` frontmatter requires `name` and `description`; optional `license`, `compatibility`, `metadata`.
- Supporting content lives in subdirectories (`references/`, `scripts/`, `<topic>/README.md`), referenced by relative path from `SKILL.md`. The one documented exception is a skill's platform entry-point launchers at the skill root (`run.sh` / `run.cmd` / `run.ps1`), which are the invocation surface users type; `deveco-plugin-doctor` uses this shape.
- `.skills-cache/` is an npx-skills cache, not source of truth — never edit it.

### Existing skills

- **cangjie-build** — build methodology for HarmonyOS ArkTS + Cangjie mixed projects (identify, interop contract, config, build chain, signing, install, troubleshooting).
- **cangjie-arkts-e2e** — feature spike / pilot / 方案穿刺 end-to-end verification for Cangjie↔ArkTS interop (code organization, contract alignment, verify loop).
- **gitcode-pr-review** — GitCode PR automated review: fetch PR, security/quality review, publish inline comments (requires GitCode token). Includes Python scripts in `scripts/`; `scripts/test_parse.py` is an offline contract test (no network, no token) — run it after touching any script under `skills/gitcode-pr-review/scripts/`. **This is now a local fork** (2026-10-23): upstream had several silent-failure bugs in its parser (a `[!]` section heading was swallowed into the previous section, full-width `：` in the code-fence header silently degraded line comments to top-level comments, etc.). Those are fixed here and locked in by `test_parse.py`. Two execution paths share one report parser: REST scripts (`get_pr_info.py`, `pr-comment.py`) and the `gitcode` CLI (`atomgit-cli`, `--transport cli` in `pr-comment.py`; on Windows use `gitcode`, never `gc`). Verified against the live API on 2026-11-05: the PR page URL is `/merge_requests/<n>` while the API path is `/pulls/<n>`; `position` is the **new-side file line number**, not a diff offset; `/pulls/<n>/files` returns every file (no default page truncation); tokens are never passed by value: both scripts take `--token-env <ENV_NAME>` and `scripts/probe_token.py <ENV_NAME>` verifies one variable — the discovery procedure is documented **once** in `SKILL.md §Token`; shared constants/URL parsing live in `scripts/gitcode_common.py`, and both scripts accept `--url` so a PR link is split once; a repeated review must fetch with a forced refspec (`+merge-requests/<n>/head:refs/remotes/pr-review/<n>`) or an existing local branch rejects the fetch. When pulling upstream, **merge, never overwrite the directory**.
- **cangjie-lang-features** — Cangjie language feature docs, 29 topic READMEs indexed from its `SKILL.md`.
- **deveco-harmonyos** — authoritative Q&A channel for HarmonyOS/ArkTS app development: delegates questions to the local deveco agent (`deveco run` CLI), with env-var injection, NDJSON text filtering (`scripts/deveco_text_filter.py`), credibility assessment, and fallback strategy.
- **cangjie-lib-analyzer** — deep analysis of a Cangjie library from a single project path: auto-discovers meta info (standalone cjpm projects and HarmonyOS mixed modules), orchestrates subagents, runs iterative red/blue adversarial review, and produces an evidence-traceable Markdown report (`references/` protocols + `scripts/scan_project.py`). Its report's evidence levels A–F are defined once in `references/evidence-protocol.md`; issue severity P0/P1/P2 is a separate axis defined in its own `references/orchestration.md`. **Cangjie-domain only, self-contained, orchestrator-only** — a scout, researchers, merger, writer, red/blue/auditor and reporter write all concrete artifacts; the main agent only writes `run.md`/`orchestration.md`/`briefs/` and reads ≤10-line summaries. Its orchestration (profiles, roles, quality gate, convergence table, summary contract, failure handling) lives in `references/orchestration.md`; it does not reference other skills.
- **deveco-plugin-doctor** — third-party plugin compatibility triage and repair for DevEco Studio: reads the installed IDE build from `build.txt`, evaluates every user plugin's `since`/`until` range, resolves the **newest compatible stable** marketplace version fitting both that build and the host OS/arch, then installs it after backup with automatic rollback. `scripts/test_compat.py` is an offline contract test (no network, no IDE) covering build-range edge cases, platform-variant selection, artifact verification, bundled-same-id verdicts, log severity/baseline classification and effective-count rules — run it after touching any decision logic (`doctor.py self-test`, or directly). Three marketplace pitfalls are documented rather than re-discovered each time: `pluginManager?action=download` returns a 301 for *any* build (a redirect is not a compatibility verdict) and silently picks a platform variant (linux-arm64 on a macOS host); modern artifacts keep `META-INF/plugin.xml` inside a nested jar rather than as a loose file; and the updates endpoint pages with **1-based `page`**, while `offset` is silently ignored (re-verified 2026-10-31) — an offset-based client loops over page 1 forever. The feed is also not strictly `cdate`-sorted, so the client inspects every page in its budget (50 pages / 5,000 updates) and keeps the highest-`cdate` compatible candidate; a scan that still hits the budget is flagged so an older target is never silently presented as the newest. Three operational rules: `bundled_plugins.txt` is consulted **before** the marketplace so a user-directory residue of an IDE-bundled id becomes `stale-copy` (never "self-compiled", never auto-deleted); `post-check` classifies hits by severity and compares them with the previous IDE start so pre-existing deprecation warnings cannot trigger a rollback; and `run.sh` / `run.cmd` / `run.ps1` probe `$PYTHON → python → py -3 → python3 → uv` because Windows may provide none of `python`/`py`/`python3` (the `python` al... [truncated]
- **qu-ai-wei** — 中文文本去 AI 味（上游 skill 名为「去AI味」）：编辑/审阅/改写中文文章、报告、文案时，清除长句、提纲式拼接、抽象名词堆叠、互联网与商务黑话、AI 口吻过渡词、否定式排比、模糊归因、三段式堆叠和通用乐观结尾，改写成平实具体的中文。单文件 skill，无脚本。**镜像**自 `hardydai-cell/qu-ai-wei`（`skills/qu-ai-wei/SKILL.md`），唯一本地差异是 frontmatter `name` 由中文改为 ASCII `qu-ai-wei` 以满足本仓库「目录名 == name」约定，触发词（去AI味 / 去 AI 味 / 中文改写）保留在 `description` 与 `metadata.trigger` 中；`metadata.upstream` 记录了来源。拉取上游时**合并**，不要用上游文件覆盖（会把 name 改回中文）。
- **run-and-screenshot** — run a shell command or wrapper script and render its terminal transcript as a PNG screenshot (`scripts/run-and-screenshot.sh`; bash on Linux/macOS only — **Windows is not supported**). Captures stdout/stderr plus a `set -x` trace, writes `<name>.log` / `<name>.raw.log` / `<name>.png`, and supports `--cwd`, `--env`/`--env-file`, `--timeout` (GNU `timeout` or macOS `gtimeout`, duration validated), line filters, `--redact`, `--shell` (exactly one command string), and `--no-image`. All `--filter-*` / `--redact` regexes and render/timeout dependencies are prevalidated before the command runs (invalid patterns or missing dependencies never execute the command); `node` + `sharp` are prechecked unless `--no-image`; exit code follows the command, `2` = parameter/dependency error, `3` = PNG render failure. `SKILL.md` refers to it as `<skill-dir>/scripts/run-and-screenshot.sh` (no hardcoded harness path). Empty-array expansions use `${arr[@]+"${arr[@]}"}` for macOS bash 3.2 compatibility.

Three of these are mirrors. `qu-ai-wei` comes from `hardydai-cell/qu-ai-wei` and is a clean mirror apart from the ASCII `name` fix described above (upstream had only a single `SKILL.md`). The other two came from the `openCsiTool/openCsiToolSkills` repo (skills/86 and skills/124). `cangjie-lang-features` mirrors upstream content with **two local fixes** (2026-10-23: `pattern_match/README.md` and `reflect_and_annotation/README.md` were missing a closing code fence at EOF; fixed locally rather than left unrenderable) — when pulling upstream, merge those two files rather than overwriting them. `gitcode-pr-review` started as a clean mirror but has diverged substantially (see its entry above) and must likewise be merged rather than overwritten. Upstream could not be checked out whole on Windows due to backslash filenames; avoid gratuitous divergence from upstream.

Markdown structure is not mechanically checked by any tooling here, so structural rot goes unnoticed: a fence "fixed" by counting backticks does not work (4-backtick wrappers around 3-backtick examples flip the parity), and a document can end inside an open fence for months. The check is a fence stack — track the opening run length and character, close only on the same character with a run at least as long — plus stripping code spans before looking for `](...)` links, because `func [](args...)` reads as a link otherwise.

### Skill independence

`cangjie-lib-analyzer` is self-contained: it owns its orchestration protocol (`references/orchestration.md` + its domain references) and must not reference other skills. The former `subagent-orchestration` engine is archived under `archive/subagent-orchestration/` and is no longer shipped.

Convergence and rigor stay local: the analyzer keeps its convergence criteria and domain criteria in its own `orchestration.md`. Anything that makes a run heavier by default — an unconditional review round, a mandatory planner, a full trace tree for a one-file change, a per-task round default of 3 — is a regression, not extra safety.

### Cross-harness constraint

These skills are consumed by **Claude Code, opencode, codex and codebuddy**, not by one harness. Three consequences constrain every edit:

**1. `description` budgets are the tightest common denominator.** opencode caps `description` at 1,024 characters and Claude Code drops descriptions entirely once the skill listing exceeds ~1% of the context window — starting with the least-used skills. Long descriptions are therefore a routing liability, not a routing aid. Keep them short (the current two are ~200 chars) and put the trigger vocabulary in the body, not in a trailing `Triggers -` dump.

**2. Hooks must never become a hard dependency.** The three harnesses are mutually incompatible here: Claude Code declares shell hooks in `settings.json`/plugin `hooks/hooks.json`; codex CLI needs `codex_hooks = true` in `config.toml` and has no `SubagentStop`; opencode uses in-process TypeScript plugins (`.opencode/plugins/*.ts`) with no per-subagent event at all. A `hooks/` directory in this repo would work on exactly one harness while silently doing nothing on the others. Enforcement is therefore file-based and portable: the main agent only reads summaries, and every run is auditable from `run.md`; no `hooks/` directory is shipped.

**3. Native orchestration already exists — never reimplement it.** As of 2026-10 all four harnesses ship orchestration primitives (Claude Code Tasks/Agent Teams/Dynamic Workflows, opencode permission-scoped subagents, codex `spawn_agent` with `fork_turns`, codebuddy teams plus a dependency-aware task list). The rule applies to every orchestration skill: use native primitives and never double-schedule. Do not copy a per-harness inventory here; it will rot. The rule: **the skill supplies judgements the platform will not make (rigor triage, executable DoD, write-scope, whose review is independent, convergence, honest failure reporting) and defers on everything else.** Two schedulers running at once — platform Teams/Workflows plus a skill-authored DAG, wave plan and status file — is the single largest source of long runtimes, and it is forbidden.

## Creating or editing a skill

- New skill: `npx skills init my-skill` (generates `skills/my-skill/SKILL.md` skeleton), or copy an existing skill directory and rename it plus its frontmatter.
- Keep the `description` trigger-rich: list the file names, tool names, keywords (including Chinese triggers where relevant, e.g. 仓颉, 穿刺) that should cause the skill to load. Description is the routing mechanism — agents match on it.
- Multi-language/multi-platform content goes in one `SKILL.md`, not separate files.
- Skill content is methodology, not narrative: tables, checklists, code templates, decision rules. State what to verify (e.g. "compiler errors are the source of truth over docs") rather than generic advice.

## Installation / sync commands (for the consumer side)

```bash
npx skills add git@gitcode.com:phyloong/agent-skills.git -g -a opencode -y   # global install
npx skills add git@gitcode.com:phyloong/agent-skills.git                    # project-level (skills-lock.json)
npx skills experimental_install                                             # reproduce from skills-lock.json (new device/CI)
npx skills update -g                                                        # update global
npx skills update                                                           # update project-level
```

Installs are symlinks to a canonical copy, so updates take effect without reinstalling.

## Domain context (relevant when editing the Cangjie/ArkTS skills)

- These skills are designed to be executed by the **DevEco Code agent** and reference its tools (`build_project`, `start_app`, `hdc_log`, `arkts_check`, `arkts_knowledge_search`). In plain terminals, their equivalent `hvigorw` / `hdc` / `cjc` commands apply but reproducibility is lower.
- Core interop contract: package name (`index.cj` `package` == `cjpm.toml` `package.name` == `lib<package>.so`), export names (`JSModule.registerModule` keys == `Index.d.ts` declarations), and Cangjie function signature `(JSContext, JSCallInfo) -> JSValue` must all align.
- Verification doctrine in these skills: compiler errors beat documentation; compiles ≠ runs (verify on device); falsification before confirmation.
