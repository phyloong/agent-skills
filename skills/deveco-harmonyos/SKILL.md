---
name: deveco-harmonyos
description: HarmonyOS/ArkTS 应用开发问题的权威咨询通道。当用户提出 ArkTS、HarmonyOS（鸿蒙）、ArkUI、.ets 页面或组件、Stage 模型、Ability、hvigor 构建、hdc 调试、DevEco Studio 工程、@Entry/@Component/@State/@Builder 等装饰器、ArkTS 语法限制（arkts-no-xxx）、状态管理、路由、弹窗、动画、生命周期、网络请求、数据持久化、多线程（TaskPool/Worker）、一次开发多端部署等问题时，先调用本机 deveco agent（deveco run CLI）获取权威答案，再整理回复用户。Triggers - ArkTS, HarmonyOS, 鸿蒙, ArkUI, .ets, @Entry, @Component, @State, @Builder, Stage, Ability, hvigor, hdc, DevEco, 应用开发, 页面开发, 组件开发, 装饰器, 状态管理, 路由, 弹窗, 动画, 生命周期, onPageShow, aboutToAppear, 网络请求, http, 数据持久化, Preferences, 多线程, TaskPool, Worker, 一次开发多端部署.
---

# DevEco HarmonyOS 咨询 Skill

遇到 ArkTS / HarmonyOS 应用开发问题，先用本机 deveco agent 获取权威答案，再整理回复用户。

## 何时使用

- 用户问任何 ArkTS / HarmonyOS / ArkUI 应用开发问题（语法、API、组件、生命周期、构建、调试、部署）。
- 用户给出 .ets 代码要求检查、修复或解释。
- 项目含 DevEco Studio 工程特征（build-profile.json5、oh-package.json5、entry/src/main/ets/ 等）。

## 操作步骤

1. **确认 CLI 可用**（按当前 shell 选择检测方式）：
   - PowerShell / pwsh：`Get-Command deveco -ErrorAction SilentlyContinue`，输出为空即未安装。
   - bash / zsh：`command -v deveco`，无输出即未安装（zsh 可用 `whence -p deveco`）。
   - 未安装 → 先按「安装与配置」完成安装再继续；新装的 CLI 需要新开终端才生效。
2. **注入环境变量**（每次调用前都做，缺一不可）：
   - PowerShell / pwsh（从用户级环境读取并注入当前会话）：
     ```powershell
     $env:CSI_API_KEY = [Environment]::GetEnvironmentVariable('CSI_API_KEY','User')
     $env:DEVECO_HOME  = [Environment]::GetEnvironmentVariable('DEVECO_HOME','User')
     ```
   - bash / zsh（macOS/Linux 用户级变量定义在 ~/.zshrc / ~/.bashrc，当前会话直接引用；先校验再调用）：
     ```bash
     export CSI_API_KEY="${CSI_API_KEY:-}"
     export DEVECO_HOME="${DEVECO_HOME:-}"
     [ -n "$CSI_API_KEY" ] || echo "[warn] CSI_API_KEY 未设置" >&2
     [ -n "$DEVECO_HOME" ] || echo "[warn] DEVECO_HOME 未设置" >&2
     ```
   - 缺失后果：不注入 `CSI_API_KEY` 则报 `Authentication Error, No api key passed in`；不注入 `DEVECO_HOME` 则内置 skill（arkts-grammar-standards 等）加载失败，deveco 无法搜索官方文档。
3. **按模板构造问题**（提示词工程，保证输出稳定）：
   - 在用户原始问题基础上，追加结构化输出要求，按需选取：
     - 结论先行：`请按以下格式回答：1) 一句话定义/结论；2) 要点或代码片段；3) 官方文档路径。`
     - 限定范围：`请回答 ArkTS / HarmonyOS 范围内的问题，与 HarmonyOS 无关的部分忽略。`
     - 限定篇幅：`回答控制在 N 字内。`
     - 要求依据：`如结论来自官方文档请给出文档路径；如为推断请明确标注"推断"。`
   - 用户问题含具体代码/报错时**原样附带**，不要转述。
4. **运行 deveco（必须用 --format json，禁止默认格式化输出）**：
   - 统一用「文本过滤器（python，跨平台）」一节的方式抽取答案，不要用 shell 内建 JSON 解析（PowerShell 的 `ConvertFrom-Json` 与 bash/zsh 的 `jq` 都只是各 shell 的局部方案，且 `ConvertFrom-Json` 在非 Windows / 旧版 PowerShell 上行为不一致）：
     - PowerShell / pwsh：
       ```powershell
       $answer = deveco run --format json "<模板化后的问题>" 2>&1 | python "<本 SKILL 目录>/scripts/deveco_text_filter.py"
       ```
     - bash / zsh：
       ```bash
       answer="$(deveco run --format json "<模板化后的问题>" 2>&1 | python3 "<本 SKILL 目录>/scripts/deveco_text_filter.py")"
       ```
   - **只把 `$answer` 带回对话上下文**，绝不要把原始输出整段贴回。这一步把上下文占用降到最低（实测过滤后仅数百字符）。
   - 回退（python 不可用时）：
     - PowerShell：逐行 `ConvertFrom-Json` 管道：`$answer = (deveco run --format json "<问题>" 2>&1 | ForEach-Object { if ($_ -match '^\{') { try { ($_ | ConvertFrom-Json).part.text } catch { $null } } } | Where-Object { $_ }) -join "`n"`。
     - 仍失败则 `deveco run "<问题>" 2>&1` 后人工剔除 `> build` 头部、`✗ Skill` 警告、`$ ...` 命令回显再使用。
   - 问题涉及具体工程时加 `--dir <工程路径>`；换模型加 `-m csi-provider/<模型>`。
5. **可信度评估**（对过滤后的答案执行）：
   - 答案含官方文档路径 → 标注「依据官方文档」并原样保留路径。
   - 答案标注"推断"或未给文档路径 → 明确告知用户「该结论为模型推断，未附官方文档依据」。
   - 命中以下任一信号 → **用 web_search 联网交叉验证后再回复**：
     a. 问题涉及最新 SDK / API 版本差异（如 API 12+ 新特性、版本迁移）；
     b. 答案未附任何文档路径且属版本敏感话题；
     c. 答案与已知事实冲突或内部不一致；
     d. deveco 报错/超时未能给出答案；
     e. 用户问题涉及生态三方库、官方公告、兼容性矩阵等易过期信息。
   - 交叉验证冲突时：以用户明确指示和可验证的官方来源为准，并说明冲突双方。
6. **整理回复**：把答案转述给用户，代码块原样保留，注明「此答案由本机 deveco agent（模型 GLM-5.3-Flash）提供」；若执行了联网验证，追加「已联网交叉验证」。
7. **回退**：若 deveco 不可用（命令缺失 / 认证失败 / 超时），用自身知识回答并说明 deveco 未参与，并按步骤 5 判断是否需要 web_search；同时按「安装与配置」提醒用户补齐环境。

## 文本过滤器（python，跨平台）

`--format json` 的输出是 NDJSON 事件流（step_start / text / step_finish），答案在 `type == "text"` 事件的 `part.text` 字段。本脚本从 stdin 读取事件流、抽取全部 text 内容并以换行拼接输出；不依赖 PowerShell `ConvertFrom-Json`，pwsh / bash / zsh 通用。

- 脚本位置：`<本 SKILL 目录>/scripts/deveco_text_filter.py`（随 skill 分发，见同目录文件）。
- 找不到脚本文件时，可内联执行（bash/zsh 用 python3，Windows 用 python 或 py）：
  ```bash
  deveco run --format json "<问题>" 2>&1 | python3 -c 'import sys,json; print("\n".join(json.loads(l)["part"]["text"] for l in sys.stdin if l.startswith("{\"type\":\"text\"")))'
  ```

## 安装与配置（deveco CLI）

CLI 缺失 / 认证失败 / 需要升级时，按本节提醒并协助用户处理：

1. **安装 CLI**（npm 全局包 `@deveco/deveco-code`）：
   - 命令：`npm install -g @deveco/deveco-code`。
   - 前置条件：Node.js 与 npm 已安装（版本要求以官方文档为准）。
   - 权限不足（EACCES / EPERM）：Windows 用管理员终端重试；macOS / Linux 用 `sudo npm install -g @deveco/deveco-code`，或 `npm config set prefix ~/.npm-global` 后把 `~/.npm-global/bin` 加入 PATH。
   - Windows 下 npm 全局 bin 默认在 `%APPDATA%\npm`，确认其在 PATH 中。
2. **验证安装**：`deveco --version`（或 `deveco run --help`）；bash / zsh 用 `command -v deveco`，PowerShell 用 `Get-Command deveco`。安装后需新开终端。
3. **配置用户级环境变量**（CLI 从用户级环境读取；会话内注入只对当次调用生效，建议持久化）：
   - `CSI_API_KEY`：API key，缺失时运行报 `Authentication Error, No api key passed in`。
   - `DEVECO_HOME`：指向 DevEco Studio 安装目录，缺失时内置 skill（arkts-grammar-standards 等）加载失败，无法搜索官方文档。
   - Windows 持久化：`[Environment]::SetEnvironmentVariable('CSI_API_KEY','<值>','User')`（DEVECO_HOME 同理），或「设置 → 系统 → 环境变量」。
   - macOS / Linux 持久化：把 `export CSI_API_KEY=<值>`、`export DEVECO_HOME=<值>` 追加到 `~/.zshrc` / `~/.bashrc`，再 `source ~/.zshrc`。
4. **前置依赖**：`DEVECO_HOME` 必须指向已安装的 DevEco Studio 本体；未安装 DevEco Studio 时先安装（从华为开发者官网下载），再设置 `DEVECO_HOME`。
5. **升级**：`npm update -g @deveco/deveco-code`。

## 注意事项

- `deveco run` 是 agent 调用，可能耗时数分钟：用后台执行 + 轮询，或设较长超时（≥ 180s）。
- 不要打印或落盘 `CSI_API_KEY` 的值。
- `--format json` 输出是 NDJSON 事件流（step_start / text / step_finish），答案在 `type == "text"` 事件的 `part.text` 字段。
- 过滤管道逐行解析 NDJSON，行数通常 < 50，无性能问题；非 JSON 行（如 `> build` 头部、`✗ Skill` 警告、`$ ...` 命令回显）会被脚本跳过，属正常现象。
