# AGENTS.md

Guidance for coding agents (Claude Code, OpenCode, etc.) working in this repository.

This is a personal collection of coding-agent skills, distributed via the [`skills`](https://skills.sh) CLI. There is no repo-wide build, lint, or test pipeline — the artifacts are the skill documents. The one exception is `gitcode-pr-review/scripts/test_parse.py`, an offline self-test (no network, no token) that must be run whenever that skill's parser or report format changes. Correctness of structure and conventions matters more than tooling.

## Commit messages

Commit messages must follow the [Conventional Commits specification](https://www.conventionalcommits.org/en/v1.0.0/).

## Repository purpose and structure

```
skills/
  <name>/
    SKILL.md            # exactly this casing (all caps)
```

- One skill per directory; the directory name must equal the frontmatter `name` (lowercase, hyphen-separated, 1–64 chars).
- `SKILL.md` frontmatter requires `name` and `description`; optional `license`, `compatibility`, `metadata`.
- Supporting content lives in subdirectories (`references/`, `scripts/`, `<topic>/README.md`), referenced by relative path from `SKILL.md`.
- `.skills-cache/` is an npx-skills cache, not source of truth — never edit it.

### Existing skills

- **cangjie-build** — build methodology for HarmonyOS ArkTS + Cangjie mixed projects (identify, interop contract, config, build chain, signing, install, troubleshooting).
- **cangjie-arkts-e2e** — feature spike / pilot / 方案穿刺 end-to-end verification for Cangjie↔ArkTS interop (code organization, contract alignment, verify loop).
- **gitcode-pr-review** — GitCode PR automated review: fetch PR, security/quality review, publish inline comments (requires GitCode token). Includes Python scripts in `scripts/`; `scripts/test_parse.py` is an offline contract test (no network, no token) — run it after touching `pr-comment.py`. **This is now a local fork** (2026-10-23): upstream had several silent-failure bugs in its parser (a `[!]` section heading was swallowed into the previous section, full-width `：` in the code-fence header silently degraded line comments to top-level comments, etc.). Those are fixed here and locked in by `test_parse.py`. When pulling upstream, **merge, never overwrite the directory**.
- **cangjie-lang-features** — Cangjie language feature docs, 29 topic READMEs indexed from its `SKILL.md`.
- **deveco-harmonyos** — authoritative Q&A channel for HarmonyOS/ArkTS app development: delegates questions to the local deveco agent (`deveco run` CLI), with env-var injection, NDJSON text filtering (`scripts/deveco_text_filter.py`), credibility assessment, and fallback strategy.
- **cangjie-lib-analyzer** — deep analysis of a Cangjie library from a single project path: auto-discovers meta info (standalone cjpm projects and HarmonyOS mixed modules), orchestrates subagents, runs iterative red/blue adversarial review, and produces an evidence-traceable Markdown report (`references/` protocols + `scripts/scan_project.py`). Its report's evidence levels A–F are defined once in `references/evidence-protocol.md`; `subagent-orchestration` deliberately uses a different axis (P0/P1/P2 issue severity), so the two numbering schemes do not collide. **Cangjie-domain only** — orchestration mechanics (role system, brief self-containment, review rounds, convergence table, escalate, failure handling, model tiers) are consumed from `subagent-orchestration`, not restated here.
- **subagent-orchestration** — goal-driven multi-subagent orchestration: planner decomposes the goal into a dependency-ordered task DAG (per-task DoD, write-scope exclusivity), researcher/developer/tester execute with model-tier routing per task nature and difficulty, iterative red-blue adversarial review with an acceptance gate (dependent tasks wait for `accepted`; independent tasks run in parallel), subagent briefs customized from a Phase-0 project context profile, full trace under `.local/orchestration/<run-id>/` (or `.cache/orchestration/<run-id>/` when the workspace already uses `.cache`), one folder per task. **This skill is the sole authority for orchestration logic**; its `references/README.md` defines the consumption contract that domain skills (currently `cangjie-lib-analyzer`) must follow — reference, never copy, so the two cannot drift apart.

Two of these came from the `openCsiTool/openCsiToolSkills` repo (skills/86 and skills/124). `cangjie-lang-features` is still a clean mirror; `gitcode-pr-review` started as one but has diverged (see its entry above) and must be merged rather than overwritten when upstream is pulled. Upstream could not be checked out whole on Windows due to backslash filenames; avoid gratuitous divergence from upstream.

### Skill layering (orchestration engine vs domain instance)

`subagent-orchestration` is the generic engine; `cangjie-lib-analyzer` is a domain instance that consumes it. The split is: **anything true in another domain belongs to the engine** (how to dispatch, how to review adversarially, how to converge, how to leave a trace, how to stop loss); **anything true only in this domain belongs to the instance** (what to read, what structure to emit, how evidence is graded, domain-specific discovery checklists). When editing either skill, keep the engine free of domain artifacts and keep the instance free of orchestration restatements — a duplicated rule is a rule that will eventually contradict itself in one of the two copies.

### Cross-harness constraint

These skills are consumed by **Claude Code, opencode, codex and codebuddy**, not by one harness. Two consequences constrain every edit:

**1. `description` budgets are the tightest common denominator.** opencode caps `description` at 1,024 characters and Claude Code drops descriptions entirely once the skill listing exceeds ~1% of the context window — starting with the least-used skills. Long descriptions are therefore a routing liability, not a routing aid. Keep them short (the current two are ~200 chars) and put the trigger vocabulary in the body, not in a trailing `Triggers -` dump.

**2. Hooks must never become a hard dependency.** The three harnesses are mutually incompatible here: Claude Code declares shell hooks in `settings.json`/plugin `hooks/hooks.json`; codex CLI needs `codex_hooks = true` in `config.toml` and has no `SubagentStop`; opencode uses in-process TypeScript plugins (`.opencode/plugins/*.ts`) with no per-subagent event at all. A `hooks/` directory in this repo would work on exactly one harness while silently doing nothing on the others. Enforcement is therefore specified as a portable protocol in `subagent-orchestration/references/enforcement.md` — explicit invocation plus a written-artifact self-check that works everywhere — with per-harness hook snippets offered only as optional reinforcement.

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
