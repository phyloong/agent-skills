---
name: cangjie-arkts-e2e
description: Load when asked to do a feature spike / pilot / 方案穿刺 on a Cangjie+ArkTS interop project — verify whether some implementation approach, API, or interop pattern actually works end-to-end. Use when the task is "验证 xx 方案可不可行", "穿刺 xx 特性", "做个 pilot 看能不能跑", "spike", "端到端验证", "探针验证", "测一下 xx 互操作". Covers how to organize the multi-language code (.cj / .d.ts / .ets / .ts / .d.ets), how to align the cross-language contract, how to run the end-to-end verify loop (per-file compile → integrate → build → install → run → falsify boundary), and which tools to use (build_project / start_app / hdc_log / arkts_check / arkts_knowledge_search). Not for routine build/troubleshoot — that is the build skill's job.
---

# Cangjie+ArkTS 特性穿刺端到端验证 Skill

对 Cangjie+ArkTS 混编工程里的某个**实现方案/特性/互操作模式**做"穿刺"（spike）：用最小的可弃原型验证它到底能不能跑通、边界在哪、哪些写法编译过但运行时崩。重点是**代码怎么组织**、**端到端怎么验证**、**用什么工具**——不绑定特定 codegen 工具，适用于任何 ArkTS↔Cangjie 互操作穿刺（双向调用、类型映射、继承边界、native 能力打通等）。

---

## Agent 依赖

本 skill 设计为由 **DevEco Code agent** 加载并执行，依赖其提供的专用工具：`build_project`（构建）、`start_app`（装机运行）、`hdc_log`（设备/日志）、`arkts_check`（ArkTS 快检）、`arkts_knowledge_search`（官方 API 查询）。在缺乏这些工具的环境（普通终端、无 agent 的 IDE）中方法论仍适用，但需用等价的 `hvigorw` / `hdc` / `cjc` 命令替代专用工具，可复现性降低。

---

## When To Load

满足任一即加载：

- 用户要"验证/穿刺/pilot"某互操作方案或特性是否可行（ArkTS 调 Cangjie、Cangjie 调 ArkTS、某 API 边界、某类型映射）。
- 需要搭最小原型 + 端到端跑通 + 给出"可行/不可行+证据"结论。
- 探针驱动：写最小 `.cj`/`.d.ts`/`.ets` 探针验证某写法能否编译+运行。
- 验证"看似支持但实际不行"的边界（继承、多实现、索引签名、跨语言类型传递）。

**不加载**：单纯构建/装机/排错；单纯修 ArkTS 语法错误；运行时崩溃诊断。

---

## 核心心法（三条，贯穿全流程）

1. **编译器是唯一事实来源**——文档/API 说明可能泛指或过时，以 cjc/es2abc 实际报错为准（`expected N arguments, found M`）。文档说"支持"但编译器拒绝，就是不支持。
2. **编译过 ≠ 能运行**——分两阶段验证：① cjc 逐文件编译过；② 设备 build+install+run 真跑通。编译过的互操作可能在运行时拿不到导出、类型不匹配、继承边界崩。
3. **证伪优先于证实**——对"看起来支持"的边界特性，优先设计证伪探针尝试打破；能证伪就明确记"不可行+报错证据"，比含糊"部分支持"有价值。

---

## 代码组织规范

穿刺涉及多语言文件，放置与命名约定如下。**写代码前先对齐契约，否则编译过、运行时 ArkTS 拿不到导出。**

### 多语言文件分层

```
<module>/                          # 通常 entry/
├── src/main/
│   ├── cangjie/                    # Cangjie 源（cjpm src-dir，进编译）
│   │   ├── index.cj                # 入口：package + JSModule.registerModule 导出
│   │   └── <feature>.cj            # 穿刺特性实现（扁平化放根，别进带连字符子目录）
│   │   └── types/lib<package>.so/
│   │       └── Index.d.ts         # ★ 契约桥：ArkTS 侧 import 的类型声明
│   ├── ets/
│   │   ├── pages/Index.ets         # UI：加按钮触发穿刺函数，@State 接结果
│   │   └── spike_<name>/           # 穿刺 ArkTS 实现（隔离，避免污染主逻辑）
│   │       └── <feature>.ets
│   └── cpp/                        # 若穿刺涉及 C++ NAPI
│       └── types/libentry/Index.d.ts
├── spike_decl/                     # ★ 探针输入（测试用 .d.ts/.cj），不进 cjpm src-dir
├── spike_out/                      # ★ 生成产物（若用 codegen），不进 cangjie/ src-dir
├── build-profile.json5             # arkOptions.runtimeOnly.sources 需补 .ets 路径
├── oh-package.json5                # .so file: 依赖声明
└── cjpm.toml                       # package.name / src-dir / target ABI
```

### 契约对齐三处（写代码前先对齐）

1. **包名**：`index.cj` 顶部 `package X` == `cjpm.toml` 的 `package.name` == 产物 `libX.so` 的 `X`。
2. **导出名**：`JSModule.registerModule { _, exports => exports["f"] = ... }` 的 `"f"` == `Index.d.ts` 里 `export declare function f(...)`。
3. **函数签名**：互操作函数固定 `(JSContext, JSCallInfo) -> JSValue`，**必须 `return` 一个 `JSValue`**（`ctx.string(s).toJSValue()` / `ctx.number(n).toJSValue()` / `ctx.undefined().toJSValue()`）。

ArkTS 侧调用：`import { f } from "lib<package>.so"` → `let r = f(args)`。

### 探针与生成产物隔离（关键，别污染主源）

- **探针输入**（测试用的 `.d.ts`/`.cj` 输入样例）放 `spike_decl/`，**不进 cjpm `src-dir`**——否则被当正式源编译，与手写 `index.cj` 冲突。
- **codegen 产物**（若穿刺用了代码生成工具）放 `spike_out/`，同样不进 `cangjie/`。
- 只把**验证通过需集成**的产物**扁平化**复制到 `cangjie/` 根（别进带连字符/纯数字的子目录——cjpm 子包命名拒绝非标识符段）。

### 集成时需改的现有文件清单

穿刺要从"单文件验证"升级到"设备集成"时，必改这几处：

| 文件 | 改什么 |
|---|---|
| `cangjie/index.cj` | 加穿刺函数 + 在 registerModule 里 `exports["f"] = ...` |
| `cangjie/types/lib<package>.so/Index.d.ts` | 加 `export declare function f(...)` 声明 |
| `ets/spike_<name>/<feature>.ets` | ArkTS 侧实现（被 Cangjie 反调时） |
| `ets/pages/Index.ets` | 加按钮 + `@State` + `import { f } from "lib<package>.so"` |
| `build-profile.json5` | `arkOptions.runtimeOnly.sources` 数组补 `./src/main/ets/spike_<name>/*.ets` |

探针模板（各特性维度的最小 `.d.ts`/`.cj` 写法）见 [reference/probe-templates.md](./reference/probe-templates.md)。

---

## 6 阶段流水线

每阶段有：目标 / 做法 / 产出 / 陷阱。不跳阶段——前一阶段产出是后一阶段输入。

### 阶段 1：勘察与基线
**目标**：理解穿刺目标的输入/输出契约、运行机制、版本，建立最小可复现基线。
**做法**：并行读相关源码入口、契约文件（`Index.d.ts`/`index.cj`）、`cjpm.toml`、官方文档；摸清互操作数据流；先跑通一次"hello world"级最小调用，确认环境（`cjc`/依赖）就绪；记录版本耦合（Cangjie 输出绑定特定 cjc 版本，漂移会编译失败）。
**产出**：互操作机制一句话总结 + 最小可复现基线 + 版本耦合说明。
**陷阱**：不理解机制就广写探针 → 产出大量无效探针。

### 阶段 2：探针设计
**目标**：按特性维度设计最小、正交、单焦点探针，每个聚焦一类特性。
**做法**：按穿刺目标的特性域分维度（类型映射→class/interface/enum/泛型；边界→继承/多实现/索引签名）；每维度一探针文件，文件名即维度名便于归因；每探针内逐特性最小化、加编号注释；边界探针单独成文件；覆盖①常见应支持的②边界易错的③文档语焉不详的。
**产出**：N 个正交探针 + 每文件内编号特性清单。
**陷阱**：①探针太大太杂失败时无法定位；②用保留字作探针名（`Callback`/`spawn`/纯数字段/带连字符路径）→ 工具本身崩溃污染结果；③漏边界探针只报"支持"不留"不可行"证据。

### 阶段 3：逐文件编译验证
**目标**：对每个探针产物做**独立**编译，得 PASS/FAIL 矩阵 + bug 编号。
**做法**：对每个 `.cj` 用 cjc 单独编译（`cjc <file>.cj --import-path ... -Woff all --error-count-limit 20`），不依赖整体工程；记录 PASS/FAIL + 报错首行 + 归因到探针内哪条特性；失败归因为**工具/语言 bug**（B 编号），不是探针错（探针是合法输入）。
**产出**：N 文件 PASS/FAIL 矩阵 + bug 清单（编号+触发输入+报错+根因+复现命令）。
**陷阱**：①整体编译一次看总结果失败时无法定位；②把 bug 当探针错去"修探针"；③只看产物不看中间体无法定位转换断点。

### 阶段 4：边界证伪
**目标**：对"看似支持"的边界特性设计证伪探针尝试打破，得明确"不可行+报错证据"。
**做法**：每个边界特性写**多种尝试**探针（继承边界：①不显式 super ②拿 JSObject 传 super ③子类化非 open 类），每种独立编译；预期失败记每种报错首行+为何不可行；意外成功则升级"可行"并补设备验证；把不可行根因归类（语言限制/契约限制/工具 bug）。
**产出**：边界特性×尝试方式证伪矩阵 + 每条不可行的报错证据 + 根因归类。
**陷阱**：①只试一种就下"不可行"结论可能漏可行路径；②证伪成功就停没区分"工具 bug（可能修）vs 语言/契约根本限制（不会修）"。

### 阶段 5：设备端到端验证
**目标**：把"编译过"的子集集成进真机工程，build→install→run，验证真能跑通。
**做法**：只选阶段 3 PASS 的特性做集成（FAIL 留作文档记录）；按"代码组织规范"集成（改 5 处文件）；`build_project`（带 `log_path` 落盘）；`hdc_log list_devices` → `start_app`，真机优先；运行后看 UI 反馈/日志确认端到端跑通。
**产出**：每特性"设备验证 PASS/FAIL" + 运行证据（截图/日志）。
**陷阱**：①跳过设备验证直接下"支持"结论（编译过的可能运行时拿不到导出/类型不匹配）；②集成时把产物放进带连字符子目录（cjpm 拒绝）；③没装签名就推真机（用 GUI 配签名或先切模拟器）。

### 阶段 6：文档化
**目标**：产出可交付的穿刺报告：特性矩阵 + bug 清单 + 限制结论 + 复现步骤。
**做法**：骨架=①互操作机制 ②类型映射表 ③特性支持矩阵 ④边界探针与证伪 ⑤工程状态（集成/留参考）⑥设备验证结果 ⑦关键结论；支持状态分档 ✅良好/⚠️部分(记缺陷)/❌不支持(记报错)/🚫静默丢弃；限制结论带**报错证据**不写"可能不行"；路径用环境变量形式（Win `${env:USERPROFILE}`/`${env:APPDATA}`；Unix `$HOME`）而非硬编码用户名；通读全文找前后矛盾逐条修正。
**产出**：单一穿刺报告，自洽、可复现、无硬编码用户名。
**陷阱**：①结论含糊无证据无决策价值；②路径硬编码用户名跨机器失效+隐私泄露；③不做事实自检前后矛盾。

---

## 端到端验证工具链

每步用专用工具，不裸敲 hvigor/hdc/cjc 命令做核心验证，保证可复现：

| 阶段 | 工具 | 用途 |
|---|---|---|
| 改 `.ets` 后 | `arkts_check` | 快静态检查，比全量 build 快，catch ArkTS strict 违规 |
| 构建 | `build_project`（带 `log_path`） | 混编日志长超 2000 行会被截断，务必落盘；增量构建默认 |
| 设备探测 | `hdc_log(action="list_devices")` | 装机前确认设备数与类型 |
| 装机运行 | `start_app(hvd=<设备>)` | 内部 `hdc install` + `aa start`，真机优先 |
| 不确定的 API | `arkts_knowledge_search` | 查官方 `@kit.*`/`@ohos.*`/装饰器/生命周期，不靠记忆写代码 |
| 清理 | PS `Remove-Item build_log.txt` / bash `rm -f build_log.txt` | 日志用后即清，不污染工程目录 |

### 平台与 Shell 环境

方法论平台无关，但执行命令的 shell 语法与 env 值随宿主 OS 变。

| OS | 默认 Shell | 检测 |
|---|---|---|
| Windows | PowerShell 5.1（Desktop，非 PS7） | `$PSVersionTable` |
| Linux | bash | `echo $SHELL` |
| macOS | zsh / bash | `echo $SHELL` |

语法差异（按所在 shell 选，避免语法报错）：

| 操作 | PowerShell | bash / zsh |
|---|---|---|
| 串联"前成功才后" | `cmd1; if ($?) { cmd2 }` | `cmd1 && cmd2` |
| 设进程级 env | `$env:VAR = "value"` | `export VAR="value"` |
| 路径存在性 | `Test-Path -LiteralPath <p>` | `test -f <p>` |
| 调带空格可执行 | `& "C:\path\exe.exe" args` | `"path/exe" args` |
| 删文件 | `Remove-Item -LiteralPath <p>` | `rm -f <p>` |

### 构建前提（env var，跨平台）

`build_project` 工具的 hvigor 进程需要一组 DevEco 环境变量。**变量名跨平台一致，值由 DevEco 启动器按宿主 OS 注入进程**。从 DevEco Studio 内启动的终端会话自动继承；裸终端需手动补齐以下 4 个（实测补救集）：

| 变量 | 用途 | Windows | macOS | Linux |
|---|---|---|---|---|
| `DEVECO_HOME` | hvigor 定位 `tools/hvigor`、`tools/node` | `C:\Program Files\Huawei\DevEco Studio` | `/Applications/DevEco Studio.app` | 安装时选定（如 `/opt/deveco-studio`） |
| `DEVECO_SDK_HOME` | SDK 组件定位（带 `default` 后缀） | `<DEVECO_HOME>\sdk\default` | `<DEVECO_HOME>/sdk/default` | 同 macOS |
| `DEVECO_CANGJIE_PATH` | `CompileCangjie` 找 cjc | `${env:USERPROFILE}\.cangjie-sdk\<ver>\cangjie` | `~/.cangjie-sdk/<ver>/cangjie` | `~/.cangjie-sdk/<ver>/cangjie` |
| `JAVA_HOME` | 签名 `SignHap` 用（可省，见下） | `<DEVECO_HOME>\jbr`（DevEco 自带 JBR）或 PATH `java` | 同 | 同 |

另有 `DEVECO=1` 等 `DEVECO_*` 会话标识由 DevEco 启动器/`build_project` 工具自动注入，用户无需手动设置（未出现在补救集中）。

裸终端补救（按所在 shell）：

PowerShell（Windows）：
```powershell
$env:DEVECO_HOME         = "C:\Program Files\Huawei\DevEco Studio"
$env:DEVECO_SDK_HOME     = "$env:DEVECO_HOME\sdk\default"
$env:DEVECO_CANGJIE_PATH = "$env:USERPROFILE\.cangjie-sdk\6.1\cangjie"
$env:JAVA_HOME           = "$env:DEVECO_HOME\jbr"   # DevEco 自带 JBR；或 PATH 已有 java 可省
```

bash / zsh（macOS / Linux）：
```bash
# macOS
export DEVECO_HOME="/Applications/DevEco Studio.app"
# Linux（按实际安装路径）
# export DEVECO_HOME="/opt/deveco-studio"
export DEVECO_SDK_HOME="$DEVECO_HOME/sdk/default"
export DEVECO_CANGJIE_PATH="$HOME/.cangjie-sdk/6.1/cangjie"
export JAVA_HOME="$DEVECO_HOME/jbr"   # DevEco 自带 JBR；或 PATH 已有 java 可省
```

**JAVA_HOME 非必需**——签名阶段另需 JDK 21+ 的 `java`，三种来源任选：① PATH 上已有 `java`（`java -version` 能跑即可），② 设 `JAVA_HOME`（见上），③ 用 DevEco 自带 JBR（路径见上表 JAVA_HOME 行）。DevEco 自带 JBR 位置：Win `<DEVECO_HOME>\jbr\bin\java.exe`；macOS `<DevEco.app>/Contents/jbr/...`（bundle 内，子路径以实际为准）；Linux `<DEVECO_HOME>/jbr/bin/java`。

**无需改 `hvigor/hvigor-config.json5` 的 `dependencies`**（保持空 `{}`，cangjie 插件由 `build_project` 工具/hvigor 自动加载）。

### cjpm.toml 占位符（第二层，非 env）

`cjpm.toml` 里的 `${DEVECO_CANGJIE_HOME}`、`${DEVECO_OH_NATIVE_HOME}`、`${COMPILE_CONDITION_ENTRY}`、`${*_LIBS}` 等占位符**不是环境变量**，是 hvigor 启动 cjpm 时按上表第一层 SDK 路径计算后注入的 **cjpm 属性**（`${VAR}` 在 cjpm 里优先按属性、再按环境变量解析）。第一层 env 缺失 → 占位符解析为空 → cjc 找不到 sysroot → `CompileCangjie` 报链接错误。

> 注：env 缺失时 `build_project` 会在配置阶段失败（`cangjieOptions` schema 报 `property name must be valid`，或 `SDK component missing`）。各变量精确失败模式未逐一隔离——直接调 `hvigorw.js` 即使 env 齐全也报 `SDK component missing`（只有 `build_project` 工具能跑通），故以"4 变量补救集就位 + 用 `build_project` 工具"为可靠前提。

---

## 经验陷阱集

- **env 前提**：env 缺失会让 `build_project` 卡在配置阶段（`cangjieOptions` schema 报错或 `SDK component missing`）。裸终端先补齐 4 个核心 env（见上）。不要直接调 `hvigorw.js` 验证——它即使 env 齐全也报 `SDK component missing`，只有 `build_project` 工具能跑通。
- **"文档说支持"陷阱**：文档/示例可能写泛指 API（如 `JSValue.toString(JSContext)`），cjc 实际签名 0 参。以报错 `expected N arguments, found M` 为准对齐，别照文档抄。
- **编译过≠运行**：cjc 逐文件编译过的互操作，集成后可能运行时拿不到导出（三处契约不对齐）/类型不匹配/继承边界崩。必须阶段 5 设备验证。
- **集成位置坑**：生成产物扁平化放 `cangjie/` 根，别进带连字符/纯数字子目录（cjpm 子包命名拒绝非标识符段）。
- **路径硬编码**：文档写死含用户名的绝对路径 → 跨机器失效+暴露用户名。改用环境变量形式（Win `${env:USERPROFILE}`/`${env:APPDATA}`；Unix `$HOME`/`~`），开头注明"示例值按实际替换"。
- **日志截断**：混编 build 日志超 2000 行被截断到末 50 行，看不清 CompileCangjie 段。每次带 `log_path` 落盘，事后清理。

---

## 标准执行顺序

1. 勘察基线（阶段1）→ 2. 探针设计（阶段2）→ 3. 逐文件编译验证+bug 编号（阶段3）→ 4. 边界证伪（阶段4）→ 5. 选 PASS 子集设备集成+`build_project`+`start_app`（阶段5）→ 6. 文档化+事实自检（阶段6）。

集成迭代循环：改 `.ets` → `arkts_check` → `build_project` → 失败则看 build 日志 ERROR 修 → 成功则 `start_app`。

---

## 约束

- **不下无证据结论**：每个"可行/不可行"都要有探针编号或报错首行支撑。
- **不把 bug 当输入错误修**：探针是合法输入，编译失败是语言/工具侧 bug，编号记录而非改探针绕过（除非可绕过且文档标注）。
- **不跳设备验证下"可行"结论**：编译过 ≠ 能运行。
- **不硬编码用户名/绝对路径**：文档用 env var 形式。
- **不做 broad 重构**：穿刺产出是文档+最小集成，不重构被验证对象本身。
- **env 未就位不盲跑 build**：先确认 4 个核心 env 在 Process 级（见上表），否则 `build_project` 卡在配置阶段浪费时间。
- **用专用工具不用裸命令**：build 用 `build_project` 不裸敲 hvigorw；装机用 `start_app` 不裸敲 hdc；不确定的 API 用 `arkts_knowledge_search` 不靠记忆。
