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

不适用：内置插件（随 IDE 分发，见 `references/compat-rules.md`）；插件自身的功能问题（转 `deveco-harmonyos`）。

## 执行流程

脚本位于 `<本 SKILL 目录>/scripts/doctor.py`，调用时拼成绝对路径。
Python 解释器：macOS / Linux 用 `python3`，Windows 用 `python` 或 `py`。

### 1. 扫描（纯本地，零副作用，先跑这个）

```bash
python3 <SKILL 目录>/scripts/doctor.py scan
```

输出用户插件总数、不兼容清单及原因（如 `超出 until-build 243.*`）。
读不到描述文件的插件单独归入"无法识别"，不要臆测其状态。

### 2. 出计划（联网查市场）

```bash
python3 <SKILL 目录>/scripts/doctor.py plan
```

每个插件落到一个状态，据此决定动作：

| 状态 | 含义 | 默认动作 |
|---|---|---|
| `正常` | 本地兼容且已是最新兼容版 | 不动 |
| `可升级` | 本地声明兼容，但市场有更新 | 建议升级（非必须） |
| `需升级` | 本地声明不兼容，市场有兼容版 | 升级 |
| `需重装` | 本地副本声明不兼容，但市场同版本声称兼容（本地被改动或损坏） | 重装同一版本 |
| `无兼容版` | 本地不兼容，市场也没有适配当前 build 的版本 | 人工决策：等上游 / 换替代品 / 卸载 |
| `非市场插件` | 市场查不到该 xmlId（自编译、企业内部分发） | 无法自动处理，说明原因 |
| `查询失败` | 网络或接口异常 | 保留现状，报告错误，不要重试到超时 |

**把这张表原样呈现给用户**，不要只报"发现 N 个问题"。

### 3. 安装（有副作用，必须先经用户确认）

```bash
python3 <SKILL 目录>/scripts/doctor.py install --dry-run   # 预览，随时可跑
python3 <SKILL 目录>/scripts/doctor.py install --yes       # 实际执行
```

- 不带 `--yes` 只打印计划并退出，这是有意的：不要替用户跳过确认。
- 脚本自身会拒绝在 IDE 运行时安装，并强制备份到 `~/.cache/buddy_cn/deveco-plugin-doctor/backup/<时间戳>/`。
- 每个包装完都会重新读一遍 `plugin.xml` 校验 xmlId；解压失败自动从备份回滚。

### 4. 装完必须复核

提示用户重启 IDE，然后：

```bash
python3 <SKILL 目录>/scripts/doctor.py post-check
```

它只看**当前版本**的日志、且只看**最后一次启动之后**的行，并把命中按插件归属分成两类：

- **可疑**：标签是用户插件，或根本没标签（`Failed to load plugin X` 常常不带标签，宁可误报也不能漏）。这类要逐条报告。
- **内置/平台插件**：如 `[Plugin: com.huawei.ohos]` 的 `Migrate ... to ProjectActivity` deprecation 告警，每次启动都有，与本次安装无关，只报数量。

**声明兼容不等于运行可用**（原因见 `references/compat-rules.md`）。有可疑命中就如实报告，
确认由本次安装导致时用 `rollback --yes` 还原，不要粉饰成"已修复"。

## 命令参考

| 命令 | 作用 | 副作用 |
|---|---|---|
| `scan` | 本地扫描与判定 | 无 |
| `plan` | 扫描 + 市场解析 | 无（只读网络） |
| `install --dry-run` | 打印将要安装的清单 | 无 |
| `install --yes` | 下载、校验、备份、替换 | **修改插件目录** |
| `rollback --dry-run` | 打印将要还原的目录 | 无 |
| `rollback --yes` | 从备份还原（还原前再快照一次当前状态） | **修改插件目录** |
| `post-check` | 检索当前会话日志中的插件加载失败 | 无 |

通用参数：

| 参数 | 用途 |
|---|---|
| `--json` | 机器可读输出，便于二次处理或对比历史 |
| `--out <file>` | 报告落盘 |
| `--only <id,id>` | 只处理指定插件（xmlId 或目录名，逗号分隔；两者都能匹配） |
| `--ide <path>` | 非默认安装路径 |
| `--config <path>` | 非默认配置目录 |
| `--backup <path>` | `rollback` 指定备份目录（默认取最新一次） |
| `--all-logs` | `post-check` 连其他版本的日志一起查（默认只看当前版本） |
| `--all-hits` | `post-check` 连内置插件的告警也逐条列出 |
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

平台差异已处理：

- **输出编码**：`⚠`、`—` 在中文 Windows 的 cp936 码页下无法编码。脚本对重定向输出强制
  UTF-8（`errors="replace"`），真实控制台交给解释器（PEP 528）。
- **进程检测**：Windows 走 `tasklist`（按字节解码，避免码页不匹配抛异常），macOS 走 `pgrep`。
  两者都是尽力而为；检测异常会打印警告，不会假装"没在运行"。
- **只读文件**：Windows 解压出的插件可能带只读位，`rmtree` 会 `PermissionError`；
  删除前先 `chmod` 再重试。
- **缓存位置**：Windows 用 `%LOCALAPPDATA%`，不用 `~/.cache`。

已知限制：

- 未在真机验证 Windows 端到端（路径映射、候选安装位置、日志布局由离线测试覆盖）。
  首次在 Windows 上跑，建议先 `scan` + `plan` 核对路径是否符合本机实际，再 `install`。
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

## 已知局限

- 只判定 `plugin.xml` 声明的区间，不做 API 级静态分析。
- 无法处理需要账号/许可证激活的插件（只装包，不激活）。
- 华为定制分支可能让声明兼容的插件在运行期失败，只能靠 `post-check` 兜底。
- Windows 下若 IDE 装在非标准位置，需显式 `--ide`。

## 文件

| 路径 | 内容 |
|---|---|
| `scripts/doctor.py` | CLI 入口与计划编排（只编排，不实现细节） |
| `scripts/compat.py` | 纯判定：build 区间、平台变体、状态裁决、描述文件解析 |
| `scripts/ide.py` | 安装位置/配置目录发现、本地插件扫描 |
| `scripts/market.py` | 市场查询、`offset` 翻页、下载 |
| `scripts/installer.py` | 下载校验、备份替换、回滚 |
| `scripts/report.py` | Markdown 报告、日志窗口与归属分类 |
| `scripts/test_compat.py` | 离线契约测试，改判定逻辑后必跑 |
| `references/compat-rules.md` | build 区间语义、平台变体、声明兼容与运行可用的差距 |
| `references/marketplace-api.md` | 已验证的市场接口契约及 `pluginManager` 的坑 |

模块之间只允许单向依赖：`doctor → {ide, market, installer, report} → compat`，
`report`/`installer` 可以引用 `ide`。不要在 `compat.py` 里引入 I/O。

改动判定逻辑、产物校验或平台变体规则后，先跑离线测试：

```bash
python3 <SKILL 目录>/scripts/test_compat.py
```
