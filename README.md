# agent-skills

个人 opencode / coding-agent skill 集合，通过 [`skills`](https://skills.sh) CLI 跨设备安装与同步。

## 安装

### 全局安装（个人跨设备共享）

```bash
npx skills add git@gitcode.com:phyloong/agent-skills.git -g -a opencode -y
```

只装到 opencode；如要多 agent 同步（cursor / codex / claude-code 等），把 `-a opencode` 换成 `-a opencode cursor codex` 或 `-a '*'`。

### 项目级安装（团队共享，落 `skills-lock.json`）

在目标项目根目录执行：

```bash
npx skills add git@gitcode.com:phyloong/agent-skills.git
```

新设备 / CI 复现同一组 skill：

```bash
npx skills experimental_install
```

## 更新（同步最新版）

```bash
npx skills update -g     # 全局
npx skills update        # 项目级
```

`npx skills` 默认用 symlink 安装，单一 canonical 副本，update 后自动生效，无需重新安装。

## 结构约定

```
skills/
  <name>/
    SKILL.md            # 文件名固定全大写
```

- 一个 skill 一个目录，目录名 == frontmatter `name`（小写、连字符分隔，1–64 字符）
- frontmatter 必填 `name` 和 `description`；可选 `license` / `compatibility` / `metadata`
- 多语言/多平台内容写在同一个 `SKILL.md` 内

## 新建 skill

```bash
npx skills init my-skill          # 生成 skills/my-skill/SKILL.md 骨架
```

或复制现有 skill 目录改名后改 frontmatter 和正文。

## 已收录

- **cangjie-build** — 鸿蒙 ArkTS + 仓颉（Cangjie）混编工程的构建方法论：识别、互操作契约、配置、构建任务链、签名、装机、排错、环境变量解析。
- **cangjie-arkts-e2e** — Cangjie+ArkTS 互操作的特性穿刺 / 端到端验证（spike / pilot / 方案穿刺）：组织多语言代码、对齐跨语言契约、跑端到端验证闭环（逐文件编译→集成→构建→装机→运行→证伪边界）。
- **gitcode-pr-review** — GitCode 平台 Pull Request 自动化代码审查：获取 PR 信息、安全/质量审查、行级评论发布（需 GitCode Token）。*镜像自 `openCsiTool/openCsiToolSkills` 仓库 `skills/86` 变体（上游在 Windows 上因含反斜杠文件名无法整仓 checkout，此处为干净镜像）。*
- **cangjie-lang-features** — 仓颉编程语言核心特性文档（基础概念、数据类型、class/struct/enum/interface/generic、collections、concurrency、macro、cffi、pattern_match、reflect/annotation 等 29 篇参考）。*镜像自 `openCsiTool/openCsiToolSkills` 仓库 `skills/124` 变体。*
- **deveco-harmonyos** — HarmonyOS/ArkTS 应用开发问题的权威咨询通道：调用本机 deveco agent（`deveco run` CLI）获取权威答案，含环境变量注入、NDJSON 文本过滤、可信度评估与回退策略。
- **cangjie-lib-analyzer** — 仓颉库深度分析：只需给定项目路径，自动探索元信息（覆盖独立 cjpm 工程与鸿蒙混编模块两种形态）、编排多子代理协作、迭代式红蓝对抗审查，产出证据可追溯的 Markdown 说明报告（用途、组织结构、公开类型、类型关系、底层能力）。
- **subagent-orchestration** — 目标驱动的多子代理协作编排器：规划 agent 把目标拆成按依赖排序的任务 DAG（每任务带 DoD 与 write-scope 独占），调研/开发/测试 agent 分角色执行并按子任务性质与难度路由模型档位，每步结果经红蓝对抗迭代审查、验收门禁裁决通过才放行有依赖的下一步（独立子任务并行），任务书基于 Phase 0 项目约束档案定制，全程留痕于 `.local/orchestration/<run-id>/`（工作区已用 `.cache` 时为 `.cache/orchestration/<run-id>/`），每子任务一个文件夹。
