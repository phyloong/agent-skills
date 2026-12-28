# AGENTS.md

Guidance for coding agents (Claude Code, OpenCode, etc.) working in this repository.

This is a personal collection of coding-agent skills, distributed via the [`skills`](https://skills.sh) CLI. There is no repo-wide build, lint, or test pipeline — the artifacts are the skill documents. The exceptions are four offline self-tests (no network, token, or installed IDE), each run after touching the relevant skill:

- `gitcode-pr-review/scripts/test_parse.py` — parser or report format changes
- `deveco-plugin-doctor/scripts/test_compat.py` — compatibility decision logic, artifact verification, or report format changes
- `cangjie-issue-hub/scripts/test_hub.py` — request building, enum tables, or error handling changes
- `cangjie-bcr/scripts/test_bcr.py` — collector, compatibility-conclusion candidate collection, schemas, or example changes

Correctness of structure and conventions matters more than tooling.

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
- Supporting content lives in subdirectories (`references/`, `scripts/`, `<topic>/README.md`), referenced by relative path from `SKILL.md`. The one documented exception is a skill's platform entry-point launchers at the skill root (`run.sh` / `run.cmd` / `run.ps1`), which are the invocation surface users type; `deveco-plugin-doctor`, `cangjie-issue-hub` and `cangjie-bcr` use this shape.
- `.skills-cache/` is an npx-skills cache, not source of truth — never edit it.

### Existing skills

- **cangjie-build** — HarmonyOS ArkTS + Cangjie mixed-project build methodology (interop contract, config, build chain, signing, install, troubleshooting).
- **cangjie-arkts-e2e** — Cangjie↔ArkTS interop feature spike / pilot / 方案穿刺 end-to-end verification.
- **gitcode-pr-review** — GitCode PR automated review and inline comment publishing (local fork; offline parser contract test in `scripts/test_parse.py`).
- **cangjie-bcr** — generate, validate, and render a 不兼容变更申请表 from a GitCode issue/PR and its PR family.
- **cangjie-lang-features** — Cangjie language feature docs, 29 topic READMEs indexed from `SKILL.md`.
- **deveco-harmonyos** — authoritative HarmonyOS/ArkTS Q&A channel via the local deveco agent.
- **cangjie-lib-analyzer** — self-contained Cangjie library deep analysis and evidence-traceable Markdown report.
- **deveco-plugin-doctor** — DevEco Studio third-party plugin compatibility triage and repair.
- **cangjie-issue-hub** — CLI for the Cangjie Issue Hub REST API (issue triage, notes, links, reports).
- **qu-ai-wei** — 中文文本去 AI 味 editing skill (mirror).
- **run-and-screenshot** — run a shell command or wrapper script and render its terminal transcript as a PNG screenshot (Linux/macOS only).

### Mirrors

Three skills mirror upstream repositories; pull upstream changes by **merging**, never overwriting the skill directory.

- **qu-ai-wei** — from `hardydai-cell/qu-ai-wei` (upstream is a single `SKILL.md`); the only local change is the ASCII `name` (upstream used Chinese) plus trigger metadata.
- **cangjie-lang-features** — from `openCsiTool/openCsiToolSkills` (`skills/124`); preserve the two local EOF code-fence fixes (2026-10-23) in `pattern_match/README.md` and `reflect_and_annotation/README.md` when merging.
- **gitcode-pr-review** — started from `openCsiTool/openCsiToolSkills` (`skills/86`), now a local fork with parser and transport fixes; see its `SKILL.md`.

Upstream could not be checked out whole on Windows due to backslash filenames; avoid gratuitous divergence from upstream.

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
- Markdown structure is not mechanically checked: verify fences with a stack (matching character, closer run at least as long as opener), and strip code spans before checking `](...)` links.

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
