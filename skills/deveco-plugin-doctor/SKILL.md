---
name: deveco-plugin-doctor
description: 体检本机 DevEco Studio 第三方插件的版本兼容性，统计不兼容插件，并从 JetBrains 市场解析、校验、安装适配当前 IDE build 与宿主 OS/架构的最新版本。用于插件升级后失效、插件装不上、批量升级第三方插件、升级 IDE 前的兼容性预检。
---

# DevEco Studio 插件兼容性体检与修复

用 `scripts/doctor.py` 做确定性判定，不靠人眼比对版本号。脚本只用标准库，无需 pip 安装。

触发词：插件不兼容、插件装不上、插件失效、plugin incompatible、升级插件、批量升级插件、插件报错、DevEco 升级后插件坏了、plugin conflict。

## 何时使用

- 升级 DevEco Studio 后，用户反馈插件失效、IDE 启动报插件错误。
- 用户想批量升级第三方插件，或想知道哪些插件该换版本。
- 升级 IDE 之前做兼容性预检，评估风险面。
- 用户只想要一份"哪些插件不兼容"的清单。

不适用：内置插件**本身**的功能问题（随 IDE 分发，见 `references/compat-rules.md`）；
但用户目录里与内置插件同 id 的残留副本属于本 skill 的判定范围。插件自身的功能问题
转 `deveco-harmonyos`。

## 执行流程

脚本位于 `<本 SKILL 目录>/scripts/doctor.py`。**不要写死解释器**——Windows 上
`python` / `py` / `python3` 可能全部不存在，`python` 还可能只是 Microsoft Store
的占位别名。统一走同目录下的薄封装：

| 平台 | 调用方式 |
|---|---|
| macOS / Linux | `<SKILL 目录>/run.sh <子命令>` |
| Windows cmd | `<SKILL 目录>\run.cmd <子命令>` |
| Windows PowerShell | `pwsh -File <SKILL 目录>\run.ps1 <子命令>` |

封装按 `$PYTHON` → `python` → `py -3` → `python3` → `uv run --no-project --python 3.12 python`
的顺序探测，命中 Store 假别名时自动跳过。已有可用解释器时也可直接调用
`python <SKILL 目录>/scripts/doctor.py <子命令>`，但示例一律用封装。

### 1. 扫描（纯本地，零副作用，先跑这个）

```bash
<SKILL 目录>/run.sh scan            # macOS / Linux
<SKILL 目录>\run.cmd scan           # Windows
```

输出**插件目录数**与**生效数**两个口径：

- `插件目录数`：`plugins/` 下有几个目录（声明层）。
- `生效数`：按 xmlId 去重，并从最近一次启动日志的
  `Loaded custom plugins` / `Loaded bundled plugins` 剔除未加载或由自带版本提供的
  副本（运行层）。日志不可用时只能去重，报告会注明。

读不到描述文件的插件单独归入"无法识别"，不要臆测其状态。`disabled_plugins.txt`
中精确命中的插件会单独列出（`已禁用 N 个`）；`--loaded` 的逐行输出也会标出禁用状态。
需要逐行查看每个目录到底由谁加载时加 `--loaded`。

### 2. 出计划（联网查市场）

```bash
<SKILL 目录>/run.sh plan
```

每个插件落到一个状态，据此决定动作：

| 状态 | 含义 | 默认动作 |
|---|---|---|
| `正常` | 本地兼容且已是最新兼容版；或本地版本比市场最新兼容版还新 | 不动 |
| `可升级` | 本地声明兼容，但市场有更新 | 建议升级（非必须） |
| `需升级` | 本地声明不兼容，市场有兼容版 | 升级 |
| `需重装` | 本地副本声明不兼容，但市场同版本声称兼容（本地被改动或损坏） | 重装同一版本 |
| `自带同 id（残留副本）` | 本地不兼容，但该 xmlId 是 IDE 自带插件，且自带版本兼容当前 build（读不到自带版本时也会给出带说明的 `stale-copy`） | 用户目录残留副本；建议移到备份，**不自动删除、不安装** |
| `无兼容版` | 本地不兼容，市场也没有适配当前 build 的版本；若该 id 自带，则表示自带版本也不兼容 | 人工决策：等上游 / 等 IDE 升级 / 换替代品 / 卸载 |
| `非市场插件` | 市场查不到该 xmlId（可能是 IDE 自带、厂商私有渠道或自编译） | 先查自带目录；确认不是自带后才说明无法自动处理 |
| `查询失败` | 网络或接口异常 | 保留现状，报告错误，不要重试到超时 |

**判定「自带同 id」的依据**：`<配置目录>/bundled_plugins.txt`（每行 `id|category`）
列出当前 IDE 内置插件。命中该 id 后，脚本会到
`<安装目录>/plugins/<目录>/lib/*.jar`（macOS 为 `<App>/Contents/plugins/...`）
读取自带版本的 `plugin.xml` 并重新判定区间。用户目录里的同 id 副本通常是旧版残留，
IDE 实际加载的是自带版本——本次实测 CodeGenie 即为这种情况。遇到它时**不要**
按「非市场插件」让用户手工处理，更不要删除。

**把这张表原样呈现给用户**，不要只报"发现 N 个问题"。

### 3. 安装（有副作用，必须先经用户确认）

```bash
<SKILL 目录>/run.sh install --dry-run   # 预览，随时可跑
<SKILL 目录>/run.sh install --yes       # 实际执行
```

- 不带 `--yes` 只打印计划并退出，这是有意的：不要替用户跳过确认。
- `--dry-run` 会给出**下载 URL、包大小、备份目标、校验项**，不只是"将安装 X"；
  可以先用它替代盲跑。
- 脚本自身会拒绝在 IDE 运行时安装，并强制备份到
  `~/.cache/buddy_cn/deveco-plugin-doctor/backup/<时间戳>/`
  （Windows 为 `%LOCALAPPDATA%\deveco-plugin-doctor\backup\<时间戳>\`）。
- 每个包装完都会重新读一遍 `plugin.xml` 校验 xmlId；解压失败自动从备份回滚。

### 4. 装完必须复核

提示用户重启 IDE，然后：

```bash
<SKILL 目录>/run.sh post-check
```

它只看**当前版本**的日志，把命中分成三个级别，并与**上一次 IDE 启动**做基线比对：

| 级别 | 典型签名 | 能否作为回滚依据 |
|---|---|---|
| 加载失败 | `Failed to load plugin` / `Cannot load plugin` / `... cannot be loaded` | 是（新增时） |
| 依赖缺失 | `requires plugin` / `depends on` | 是（新增时） |
| 弃用告警 | `Migrate ... to ProjectActivity` / `deprecated` | **否**，不改运行行为 |

默认输出只给各级数量（如「加载失败 0 / 依赖缺失 0 / 弃用告警 3（新增 0 / 既存 3）」），
并逐条列出需要关注的加载失败/依赖缺失；`--all-hits` 才展开全部命中。每条命中带
`[新增]` 或 `[既存]`：既存表示上一次启动就有，不能算到本次安装头上。

- **内置/平台插件**（标签不在用户插件列表中）只计数，除非 `--all-hits`，否则不逐条列。
- 只有存在**新增的加载失败/依赖缺失**时才建议 `rollback --yes`；三条弃用告警
  不构成回滚理由。宁可误报也不能漏，但误报必须可读。

**声明兼容不等于运行可用**（原因见 `references/compat-rules.md`）。有新增失败就如实报告，
确认由本次安装导致时用 `rollback --yes` 还原，不要粉饰成"已修复"。

## 命令参考

| 命令 | 作用 | 副作用 |
|---|---|---|
| `scan` | 本地扫描与判定，输出去重/日志确认后的生效数 | 无（只读日志） |
| `scan --loaded` | 额外逐行列出最近一次启动的实际加载方 | 无 |
| `plan` | 扫描 + 市场解析 | 无（只读网络） |
| `install --dry-run` | 打印下载 URL、包大小、备份目标与校验项 | 无（会做 HEAD 取大小） |
| `install --yes` | 下载、校验、备份、替换 | **修改插件目录** |
| `rollback --dry-run` | 打印将要还原的目录 | 无 |
| `rollback --yes` | 从备份还原（还原前再快照一次当前状态） | **修改插件目录** |
| `post-check` | 检索当前/上一次启动日志，按级别与基线报告 | 无 |
| `self-test` | 跑离线契约测试（不需要 IDE / 网络） | 无 |

通用参数：

| 参数 | 用途 |
|---|---|
| `--json` | 机器可读输出，便于二次处理或对比历史 |
| `--out <file>` | 报告落盘 |
| `--only <id,id>` | 只处理指定插件（xmlId 或目录名，逗号分隔；两者都能匹配） |
| `--ide <path>` | 非默认安装路径 |
| `--config <path>` | 非默认配置目录 |
| `--backup <path>` | `rollback` 指定备份目录（默认取最新一次） |
| `--loaded` | `scan` 逐行显示 `用户插件 / IDE 自带 / 未加载` |
| `--all-logs` | `post-check` 连其他版本的日志一起查（默认只看当前版本） |
| `--all-hits` | `post-check` 展开所有级别（含弃用告警与内置插件） |
| `--include-disabled` | 连已禁用插件一起升级（默认跳过） |

## 跨平台（macOS / Windows）

脚本只用标准库，路径按平台解析，不要手工拼接或写死。

| 用途 | macOS | Windows |
|---|---|---|
| IDE 安装 | `/Applications/DevEco-Studio.app` | `%ProgramFiles%\Huawei\DevEco Studio*`、`%LOCALAPPDATA%\Programs\Huawei\DevEco Studio*` |
| build 信息 | `Contents/Resources/build.txt` | `<安装目录>\build.txt` |
| 配置目录 | `~/Library/Application Support/Huawei/<dataDir>` | `%APPDATA%\Huawei\<dataDir>`，其次 `%LOCALAPPDATA%\Huawei\<dataDir>` |
| 日志 | `~/Library/Logs/Huawei/<dataDir>/idea.log` | `%LOCALAPPDATA%\Huawei\<dataDir>\log\idea.log` |
| 缓存/备份 | `~/.cache/buddy_cn/deveco-plugin-doctor` | `%LOCALAPPDATA%\deveco-plugin-doctor` |

`<dataDir>` 取自 `product-info.json` 的 `dataDirectoryName`（如 `DevEcoStudio26.0`），
不要按版本号猜。日志路径在 Windows 上多一层 `log\`，写错不会报错、只会"查不到"——
所以这一层由 `ide.log_file()` 统一负责，**不要自己拼**。

解释器按 `run.sh` / `run.cmd` / `run.ps1` 的探测顺序解析，不要假设
`python` / `py` / `python3` 一定存在：实测某台 Windows 11 上三者全部缺失，
只有 uv 管理的 Python 3.14。Store 假别名会以非零码退出并输出
`Microsoft Store`，封装据此继续探测下一个；也可以用 `PYTHON=<绝对路径>`
强制指定。

平台差异已处理：

- **输出编码**：`⚠`、`—` 在中文 Windows 的 cp936 码页下无法编码。脚本对重定向输出强制
  UTF-8（`errors="replace"`），真实控制台交给解释器（PEP 528）。
- **进程检测**：Windows 走 `tasklist`（按字节解码，避免码页不匹配抛异常），macOS 走 `pgrep`。
  两者都是尽力而为；检测异常会打印警告，不会假装"没在运行"。
- **只读文件**：Windows 解压出的插件可能带只读位，`rmtree` 会 `PermissionError`；
  删除前先 `chmod` 再重试。
- **缓存位置**：Windows 用 `%LOCALAPPDATA%`，不用 `~/.cache`。
- **批处理换行**：`run.cmd` 必须保持 CRLF，LF-only 的 `.cmd` 会被 cmd 按错误方式解析。
  `run.sh` 保持 LF。

Windows 真机实测记录（DevEco Studio 26.0.0.851 / build `261.23567`）：

| 项 | 实测值 | 状态 |
|---|---|---|
| 用户插件目录 | `%APPDATA%\Huawei\DevEcoStudio26.0\plugins` | 已验证 |
| 日志 | `%LOCALAPPDATA%\Huawei\DevEcoStudio26.0\log\idea.log` | 已验证 |
| 备份 | `%LOCALAPPDATA%\deveco-plugin-doctor\backup\<ts>` | 已验证 |
| `bundled_plugins.txt` | `%APPDATA%\Huawei\DevEcoStudio26.0\bundled_plugins.txt` | 已验证 |

已知限制：

- Windows 端到端已在上述版本实测（扫描、日志解析、自带同 id 判定、备份路径）。
  其他 DevEco 版本仍建议先 `scan` + `plan` 核对路径，再 `install`。
- 备份路径很深时可能触及 Windows 260 字符路径上限；如遇 `OSError`，把 `BUDDY_CACHE`
  指到短路径（如 `C:\dpd`）再跑。

## 安全红线

- **不要**在用户未确认时执行 `install --yes`；先给 `plan` 的表格。
- **不要**手工 `rm -rf` 插件目录，也不要绕过脚本改 `disabled_plugins.txt`——禁用状态由用户掌握。
- **不要**跳过 `post-check` 就宣布修复完成。
- 不确定 IDE 是否在运行时，先让用户退出 IDE，不要在运行中强行写入。
- `--include-disabled` 会让 Copilot 这类用户主动禁用的插件被升级，只在用户明确要求时使用。

## 解读要点

- 报"不兼容"只代表**声明层**过不去（`since`/`until` 卡住），不代表插件功能一定坏了；反过来，声明兼容也不保证运行可用。
- `无上限`（缺 `until-build`）是插件作者的常见省略写法，不等于"永久兼容"。
- 带原生组件的插件（Copilot 等）必须选对平台包；`plan` 已按宿主 OS/arch 过滤，若用户手动下载 ZIP，提醒其不要拿错平台。
- 插件体积较大的下载会耗时，单个插件几秒到几十秒属正常，不要误判为卡死。
- 市场返回的版本**始终取兼容范围内 `cdate` 最新的稳定版**；翻页上限为 50 页（5000 条），
  若历史仍未取完，报告会明确标注「所选目标可能不是最新兼容版」，不会静默给出较旧版本。
- 只有版本串属于同一数字族时才比较本地与市场版本（如 `600.x` 对 `600.y`）；跨族版本
  （年份版本 vs build 版本）不据此判定"本地更新"，避免错误保留旧副本。
- 如果本地版本比市场最新兼容版还新（侧载/厂商分支），保留本地，不降级。
- 「已禁用」只看 `disabled_plugins.txt` 的精确 xmlId；与插件 id 相近的禁用项会单独提示「不是同一个插件」，不要据此判断某插件被禁用。

## 已知局限

- 只判定 `plugin.xml` 声明的区间，不做 API 级静态分析。
- 无法处理需要账号/许可证激活的插件（只装包，不激活）。
- 华为定制分支可能让声明兼容的插件在运行期失败，只能靠 `post-check` 兜底。
- Windows 下若 IDE 装在非标准位置，需显式 `--ide`。

## 文件

| 路径 | 内容 |
|---|---|
| `run.sh` / `run.cmd` / `run.ps1` | 解释器探测封装（`$PYTHON` → `python` → `py -3` → `python3` → `uv`） |
| `scripts/doctor.py` | CLI 入口与计划编排（只编排，不实现细节） |
| `scripts/compat.py` | 纯判定：build 区间、平台变体、状态裁决、描述文件解析 |
| `scripts/ide.py` | 安装位置/配置目录发现、本地插件扫描、自带插件索引 |
| `scripts/market.py` | 市场查询、`page` 翻页、取最新兼容版、下载 |
| `scripts/installer.py` | 下载校验、备份替换、回滚、dry-run 预览 |
| `scripts/report.py` | Markdown 报告、日志分级/基线、加载列表解析 |
| `scripts/test_compat.py` | 离线契约测试，改判定逻辑后必跑 |
| `references/compat-rules.md` | build 区间语义、平台变体、同 id 双副本、声明兼容与运行可用的差距 |
| `references/marketplace-api.md` | 已验证的市场接口契约及 `pluginManager` 的坑 |

模块之间只允许单向依赖：`doctor → {ide, market, installer, report} → compat`，
`report`/`installer` 可以引用 `ide`。不要在 `compat.py` 里引入 I/O。

改动判定逻辑、产物校验或平台变体规则后，先跑离线测试：

```bash
<SKILL 目录>/run.sh self-test      # macOS / Linux
<SKILL 目录>\run.cmd self-test     # Windows
```

测试不需要网络、不需要已安装 IDE，覆盖 build 区间、平台变体、状态裁决（含
`stale-copy`）、自带插件索引、日志分级与基线、生效计数、产物校验。
