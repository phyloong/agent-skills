---
name: cangjie-build
description: Build methodology for HarmonyOS apps that contain Cangjie (仓颉) source code. Load this skill when the project has .cj files, cjpm.toml, cangjieOptions in build-profile.json5, or when the build fails at the CompileCangjie / cjpm / cjc stage. Also load for questions about ark_interop (JSModule.registerModule, JSContext, JSCallInfo, JSValue, requireCJLib), ArkTS↔Cangjie interop contracts, .so module import from ArkTS, or signing/install of mixed ArkTS+Cangjie HAPs. Triggers - 仓颉, Cangjie, .cj, cjpm.toml, cjc, CompileCangjie, cangjieOptions, ark_interop, JSModule, JSValue, requireCJLib, libxxx.so, "仓颉模块", "互操作", ArkTS 调用 Cangjie.
---

# Cangjie-Build Skill

构建包含仓颉（Cangjie）源码的鸿蒙工程的方法论（平台无关，Windows/Linux/macOS 通用）。覆盖：识别、互操作契约、配置、构建任务链、签名、装机运行、排错、checklist、环境变量解析、Shell 环境。

---

## Agent 依赖

本 skill 设计为由 **DevEco Code agent** 加载并执行，依赖其提供的专用工具：`build_project`（构建）、`start_app`（装机运行）、`hdc_log`（设备/日志）、`arkts_check`（ArkTS 快检）、`arkts_knowledge_search`（官方 API 查询）。在缺乏这些工具的环境（普通终端、无 agent 的 IDE）中方法论仍适用，但需用等价的 `hvigorw` / `hdc` / `cjc` 命令替代专用工具，可复现性降低。

---

## 1. 识别：判断是不是仓颉混编工程

开工前扫三处信号，命中即按本 skill 流程处理：

| 信号 | 位置 | 含义 |
|---|---|---|
| `cjpm.toml` | 模块根（如 `entry/`） | 仓颉包管理/编译配置，由 cjc 驱动 |
| `*.cj` 源文件 | `<module>/src/main/cangjie/` | 仓颉源码 |
| `cangjieOptions.path` | `<module>/build-profile.json5` 的 `buildOption` | 把仓颉编译接进 hvigor 任务链 |
| `*.so` 依赖项（`file:` 协议指向 `cangjie/types/<libname>/`） | `<module>/oh-package.json5` 的 `dependencies` | ArkTS↔Cangjie 的类型契约桥 |

前三条命中即混编；第四条是 ArkTS 侧能 import 仓颉模块的前提。

---

## 2. 互操作契约：三处名称必须对齐

写或改仓颉代码前，三处名称必须一致，否则编译过、运行时 ArkTS 拿不到导出：

1. **包名**：`index.cj` 顶部 `package xxx` == `cjpm.toml` 的 `package.name` == 产物 `lib<package>.so` 的 `<package>` 段。
2. **导出名**：`JSModule.registerModule { _, exports => exports["foo"] = ... }` 里的 `"foo"` == `Index.d.ts` 里 `export declare function foo(...)`。
3. **函数签名**：被注册的仓颉函数类型固定为 `(JSContext, JSCallInfo) -> JSValue`，**必须 `return` 一个 `JSValue`**。

ArkTS 侧调用：
```ts
import { foo } from "lib<package>.so"
let r = foo(args)
```

### ark_interop API 速查

- `JSValue`：ArkTS 数据的统一类型，跨语言传参、类型判断、转换。
- `JSContext`：互操作上下文，用于构造 ArkTS 数据。
- `JSCallInfo`：一次 ArkTS 函数调用的入参集合 + this 指针。
- `JSModule.registerModule { ctx, exports => exports["name"] = ... }`：注册导出。
- 构造返回值：`ctx.string(s).toJSValue()` / `ctx.number(n).toJSValue()` / `ctx.undefined().toJSValue()` / `ctx.object().toJSValue()`。
- 取参转换：
  - `callInfo[0].toNumber()` → Float64（无参）
  - `callInfo[0].toString()` → String（仓颉侧无参；官方文档写 `JSValue.toString(JSContext)` 是泛指表述，cjc 实际签名 `()`，**以编译器报错为准**）
  - `callInfo[0].isObject()` / `.isNumber()` / `.isString()` 等类型校验
  - `callInfo[0].asObject(ctx)["key"]` → JSValue（读属性）

### 仓颉侧模板（`index.cj`）

```cangjie
package ohos_app_cangjie_entry          // 必须与 cjpm.toml 的 package.name 一致

import ohos.ark_interop.JSModule
import ohos.ark_interop.JSContext
import ohos.ark_interop.JSCallInfo
import ohos.ark_interop.JSValue

func testCJ(runtime: JSContext, callInfo: JSCallInfo): JSValue {
    let result = "Hello ${callInfo[0].toString()}"
    return runtime.string(result).toJSValue()   // 必须 return
}

let EXPORT_MODULE = JSModule.registerModule {
    runtime, exports => exports["testCJ"] = runtime.function(testCJ).toJSValue()
}
```

### ArkTS 侧契约（`Index.d.ts`）

```ts
export declare function testCJ(s: string): string
```

---

## 3. 配置要点（按文件）

### APP 级 `build-profile.json5`
- `signingConfigs`：**真机必填**，否则 `bm install` 返回 9568320；模拟器可空。
- `products[].targetSdkVersion / compatibleSdkVersion`。
- `strictMode.useNormalizedOHMUrl = true`：跨包 import 走规范化 OHM 路径。

### 模块级 `<module>/build-profile.json5`
- `apiType: "stageMode"`（仓颉互操作只在 Stage 模型）。
- `buildOption.cangjieOptions.path`：指向 `cjpm.toml`，**缺失则仓颉不参与构建**。
- `buildOption.nativeLib.filter.enableOverride: true`：允许仓颉 .so 写入 `libs/<abi>/`。

### `<module>/cjpm.toml`
- `cjc-version`：与 DevEco 自带 cjc 匹配，不匹配构建失败。
- `src-dir`：仓颉源目录；`output-type = "dynamic"`：产物为动态库 `.so`。
- `compile-option = "--dy-std --cfg=\"${COMPILE_CONDITION_ENTRY}\""`：动态链接标准库 + 注入编译条件宏。
- `[profile.customized-option]`：`debug = "-g -Woff all -Won apilevel-check"`，`release = "--fast-math -O2 -s -Woff all -Won apilevel-check"`。
- `[target.aarch64-linux-ohos]` / `[target.x86_64-linux-ohos]`：真机/模拟器 ABI 各自的 sysroot、库路径，用 `${DEVECO_CANGJIE_HOME}`、`${DEVECO_OH_NATIVE_HOME}`、`${*_LIBS}` 等占位符——这些**不是环境变量**，是 hvigor 注入给 cjpm 的属性，由 `DEVECO_CANGJIE_PATH` / `DEVECO_SDK_HOME` 派生（详见 §11）。

### `<module>/oh-package.json5`
```json5
"dependencies": {
  "libohos_app_cangjie_entry.so": "file:src/main/cangjie/types/libohos_app_cangjie_entry"
}
```
让 ArkTS 解析 `Index.d.ts` 的类型声明，建立 ArkTS→仓颉 .so 的依赖桥。

---

## 4. 构建命令

优先用工具，不手敲 hvigor：

```
build_project                            # 默认 debug + 全量 app
  module = "entry@default"               # 只构建某模块某 target
  build_mode = "debug" | "release"
  product = "default"
  log_path = "<绝对路径>/build_log.txt"  # 混编日志长，务必落盘
  clean = true                            # 仅在怀疑缓存污染时
```

底层等价（路径按 OS 与安装位置变化；`<DEVECO>` 即 `DEVECO_HOME` 的值）：
```
node <DEVECO>/tools/hvigor/bin/hvigorw.js --mode project -p product=default assembleApp -p buildMode=debug --no-daemon
```
Unix 上也可用同目录的 `hvigorw.sh` 包装脚本（自动定位 node）。

---

## 5. 构建任务 DAG（关键节点）

```
CangjiePreBuild
   └─► GenerateCangjieResource
         └─► CompileCangjie          ★ cjpm 按 cjpm.toml 编 .cj → .so
               └─► ProcessLibs / MoveCangjieLibs / ProcessCangjieLibs / DoNativeStrip / CacheNativeLibs
                     └─► CompileArkTS    ★ es2abc 编 .ets → abc
                           └─► PackageHap → PackingCheck → SignHap → assembleHap
                                 └─► PackageApp → SignApp → assembleApp
```

排错按阶段定位：
- `CompileCangjie` 失败 → 仓颉源码/cjpm.toml/环境变量问题，看 cjc 报错文本（带 `==> file:line:col`）。
- `CompileArkTS` 失败 → ArkTS 类型/资源/OHM 路径问题。
- `SignHap` 失败 → 签名配置问题。
- `Will skip sign` 警告 = 没配签名，真机装不上。

产物：`<module>/build/default/outputs/default/<module>-default-signed.hap`。

---

## 6. 签名

- **真机**：必须配 `signingConfigs`（DevEco Studio → File → Project Structure → Signing Configs → Automatically generate signature），它回写 APP 级 `build-profile.json5`。配后产物名带 `-signed.hap`。
- **模拟器**：可装未签名包，开发期省事。
- 配置变更后**必须重新构建**才生效，不能直接拿旧 HAP 装。

---

## 7. 装机运行

```
hdc_log list_devices                 # 列设备，先确认有几台、是真机还是模拟器
start_app hvd=<设备名或序列号>         # 内部 hdc install + aa start
```

底层等价：
```
hdc -t <dev> install <module>-default-signed.hap
hdc shell aa start -b <bundleName> -a <EntryAbility>
```

设备选择优先级：真机 > 已连接模拟器 > 未启动模拟器（`start_app` 会自动拉起）。多设备时让用户选。

- 真机拒装未签名包时：先 `hdc list targets -v` 看有无模拟器可切，再决定是让用户配签名还是切模拟器。
- 真机因未签名拒装：不要盲目重试，提示用户去 DevEco Studio 配签名。

---

## 8. 排错方法论（通用）

1. **日志落盘**：混编日志超终端上限会被截断，每次 `build_project` 带 `log_path`，事后清理。
2. **以编译器报错为唯一事实来源**：文档的 API 写法可能是泛指（如 `JSValue.toString(JSContext)`），cjc 实际可能要求 0 参。看报错里的 `expected N arguments, found M` 直接对齐参数个数。
3. **分语言归因**：
   - `CompileCangjie` 段错 → 查 `.cj` / `cjpm.toml` / `DEVECO_*` 环境变量。
   - `CompileArkTS` 段错 → 查 `.ets` / 资源 / `module.json5` / `oh-package.json5`。
4. **签名失败先查替代设备**：真机拒装未签名包时，先 `hdc list targets -v` 看有无模拟器可切，再决定上报策略。
5. **环境变量缺失**：真正要设的是 3 个：`DEVECO_HOME` / `DEVECO_SDK_HOME` / `DEVECO_CANGJIE_PATH`（详见 §11）。这几个缺失 → `cjpm.toml` 的 `${DEVECO_CANGJIE_HOME}` 等占位符解析为空 → cjc 找不到 sysroot → `CompileCangjie` 报链接错误。签名阶段另需 JDK 21+（`hap-sign-tool.jar` 是 Java JAR），但 `JAVA_HOME` env 非必需——PATH 上有 `java` 或用 DevEco 自带 JBR 均可。补救：从 DevEco Studio 内启动终端继承环境，或手动 `$env:` 补齐 3 个核心 env。注意 `local.properties` 可能是空的（仅注释头），不能依赖它。
6. **缓存污染**：增量构建反复诡异失败、又确认代码无误时，删 `.hvigor` 与 `build` 目录全量重建（`build_project clean=true`）。

### 常见 cjc 报错对照

| 报错 | 原因 | 处理 |
|---|---|---|
| `expected 0 arguments, found 1` | 给无参方法多传了参（如 `toString(runtime)`） | 去掉参数 |
| `unrecognized identifier 'x'` | 引用未定义标识符 | 检查变量是否声明 |
| `missing return in function expected to return 'JSValue'` | 互操作函数没 return | 加 `return ...toJSValue()` |
| `package 'xxx' not found` / 链接错误 | `DEVECO_HOME`/`DEVECO_SDK_HOME`/`DEVECO_CANGJIE_PATH` env 未设 → cjpm 占位符解析为空 | 补齐 3 个核心 env（见 §11），或从 DevEco 内启动终端 |
| `cjpm build failed` | cjpm.toml 配置或源码语法问题 | 看 cjc 输出的 `==> file:line:col` |

---

## 9. 最小可复现 Checklist

构建前自检：
- [ ] `cjpm.toml` 存在且 `cjc-version` 与 DevEco 自带 cjc 匹配
- [ ] `<module>/build-profile.json5` 有 `cangjieOptions.path`
- [ ] `index.cj` 顶部 `package` 与 `cjpm.toml` 的 `name` 一致
- [ ] `registerModule` 的导出键名与 `Index.d.ts` 的 `export` 同名
- [ ] 仓颉函数签名 `(JSContext, JSCallInfo) -> JSValue` 且 `return` 了
- [ ] `oh-package.json5` 以 `file:` 挂了 `.so` 依赖
- [ ] 真机构建：`signingConfigs` 已配；模拟器构建：可跳过
- [ ] 3 个核心 env 就绪：`DEVECO_HOME` / `DEVECO_SDK_HOME` / `DEVECO_CANGJIE_PATH`（见 §11）
- [ ] 签名阶段有 JDK 21+ `java`（PATH / `JAVA_HOME` / DevEco JBR 三选一）
- [ ] 设备已连接（`hdc list targets`）

全绿后：`build_project` → `start_app`。

---

## 10. 标准执行顺序

1. **勘察**：并行读 `build-profile.json5`、`cjpm.toml`、`oh-package.json5`、`Index.d.ts`、`index.cj`、`module.json5`、`Index.ets`，确认是混编工程并对齐三处名称契约。
2. **查文档**：不确定的 ark_interop API 用 `arkts_knowledge_search` 查官方示例，不靠记忆写代码。
3. **构建**：`build_project`（带 `log_path`），看 `CompileCangjie` / `CompileArkTS` / `SignHap` 是否全绿。
4. **迭代**：以 cjc/es2abc 报错为准修正，再次构建直到 `BUILD SUCCESSFUL`。
5. **设备**：`hdc_log list_devices` 选目标，真机优先。
6. **装机**：`start_app`；真机未签名拒装时排查模拟器或提示用户配签名。
7. **清理**：删掉落盘日志（PS `Remove-Item build_log.txt`；bash `rm -f build_log.txt`）。

每步都用专用工具（`build_project` / `start_app` / `hdc_log` / `arkts_check`），不手敲 hvigor / hdc 命令，确保可复现。

---

## 11. 环境变量解析模型与 Shell 环境

### 11.1 Shell 环境（按宿主 OS）

`bash` 工具实际派发的 shell 取决于宿主 OS——务必按所在 shell 语法写命令，否则报错：

| OS | 默认 Shell | 检测命令 |
|---|---|---|
| Windows | PowerShell 5.1（Desktop，非 PS 7/Core） | `$PSVersionTable` |
| Linux | bash | `echo $SHELL` / `bash --version` |
| macOS | zsh（终端默认）/ bash | `echo $SHELL` |

**语法差异速查**（按所在 shell 选）：

| 操作 | PowerShell | bash / zsh |
|---|---|---|
| 串联"前成功才后" | `cmd1; if ($?) { cmd2 }` | `cmd1 && cmd2` |
| 文件查找 | `Get-ChildItem -Recurse -Filter xxx` | `find . -name 'xxx'` |
| 路径存在性 | `Test-Path -LiteralPath <path>` | `test -f <path>` / `[ -f <path> ]` |
| 调用带空格可执行 | `& "C:\path\exe.exe" args` | `"C:\path\exe.exe" args` 或直接引号 |
| 转义字符 | 反引号 `` ` `` | 反斜杠 `\` |
| 双引号插值 | `"Hello $var"` | `"Hello $var"` |
| 设环境变量（进程级） | `$env:VAR = "value"` | `export VAR="value"` |
| 设环境变量（永久） | `setx VAR "value"` | 写入 `~/.bashrc` / `~/.zshrc` |
| 读环境变量 | `$env:VAR` 或 `Get-ChildItem env:` | `$VAR` 或 `env \| grep xxx` |

### 11.2 环境变量解析模型（关键，别混淆两层）

仓颉构建涉及两层变量。**变量名跨平台一致，值由 DevEco Studio 启动器按宿主 OS 注入进程**。

**第一层：Shell 进程环境变量**（DevEco Studio 启动器注入，跨平台同名）：

| env 变量 | 含义 | 典型值（按 OS） |
|---|---|---|
| `DEVECO_HOME` | DevEco 安装根，hvigor 据此定位 `tools/hvigor`、`tools/node` | Win: `C:\Program Files\Huawei\DevEco Studio`；macOS: `/Applications/DevEco Studio.app`；Linux: 安装时选定目录（如 `/opt/deveco-studio`） |
| `DEVECO_SDK_HOME` | HarmonyOS/OpenHarmony SDK 根，含 hdc、sysroot、ArkTS 编译器、native 头/库 | `<DEVECO_HOME>/sdk/default`（三平台相对结构一致） |
| `DEVECO_CANGJIE_PATH` | ★ 仓颉工具链根（cjc 编译器、仓颉标准库），`CompileCangjie` 据此找 cjc | Win: `${env:USERPROFILE}\.cangjie-sdk\<ver>\cangjie`；macOS/Linux: `~/.cangjie-sdk/<ver>/cangjie` |
| `JAVA_HOME` | JDK（**仅签名阶段需要**，`hap-sign-tool.jar` 是 Java JAR；非必需，见下） | 任意 JDK 21+；或用 DevEco 自带 JBR |

另有 `DEVECO`（=`1`）、`DEVECO_PROCESS_ROLE`、`DEVECO_PID`、`DEVECO_RUN_ID` 是会话标识，构建链路本身不读。**真正必需的是前 3 个**（`DEVECO_HOME` / `DEVECO_SDK_HOME` / `DEVECO_CANGJIE_PATH`）；`JAVA_HOME` 仅签名阶段需要，可由 PATH 上的 `java` 或 DevEco 自带 JBR 替代。

**检测当前值**：
- PowerShell: `Get-ChildItem env:DEVECO_*` 或 `$env:DEVECO_HOME`
- bash/zsh: `env | grep DEVECO` 或 `echo $DEVECO_HOME`

**DevEco 自带 JBR 位置**（签名阶段 `java` 的免安装来源）：Win `…\DevEco Studio\jbr\bin\java.exe`；macOS `<DevEco.app>/Contents/jbr/...`（bundle 内，具体子路径以实际为准）；Linux `<DEVECO_HOME>/jbr/bin/java`。

**第二层：`cjpm.toml` 里的 `${...}` 占位符**——**不是环境变量**，是 hvigor 启动 cjpm 时按第一层 SDK 路径计算后注入的 **cjpm 属性**（`${VAR}` 在 cjpm 里优先按属性、再按环境变量解析）：

| `cjpm.toml` 占位符 | 解析来源 | 解析后 |
|---|---|---|
| `${DEVECO_CANGJIE_HOME}` | 来自 `DEVECO_CANGJIE_PATH` | 仓颉工具链根（同 `DEVECO_CANGJIE_PATH`） |
| `${DEVECO_OH_NATIVE_HOME}` | `DEVECO_SDK_HOME` 下 `openharmony/native` | `<DEVECO_SDK_HOME>/openharmony/native` |
| `${COMPILE_CONDITION_ENTRY}` | hvigor 按构建模式/product 计算 | 编译条件宏字符串（注入 `--cfg`） |
| `${AARCH64_LIBS}` / `${AARCH64_MACRO_LIBS}` / `${AARCH64_KIT_LIBS}` | `DEVECO_SDK_HOME` 下 aarch64 ABI 库目录 | aarch64-linux-ohos `.so` 搜索路径 |
| `${X86_64_OHOS_LIBS}` / `${X86_64_OHOS_MACRO_LIBS}` / `${X86_64_OHOS_KIT_LIBS}` | `DEVECO_SDK_HOME` 下 x86_64 OHOS ABI 库目录 | x86_64-linux-ohos `.so` 搜索路径 |
| `${X86_64_LIBS}` / `${X86_64_MACRO_LIBS}` / `${X86_64_KIT_LIBS}` | host ABI 库目录 | 随宿主 OS 变化（Win x86_64-w64-mingw32 / Linux x86_64-linux / macOS x86_64-apple-darwin 或 arm64-apple-darwin） |

### 11.3 `local.properties` 可能是空的

DevEco 通常会把 SDK 路径写进 `local.properties`，但实测可能只有注释头、全空——这种情况下构建**完全依赖进程环境变量**（11.2 第一层），而非文件。所以"在 DevEco Studio 内打开工程"之所以有效，不是因为它写了 `local.properties`，而是因为它启动的进程继承了 `DEVECO_*` env。该行为跨平台一致。

### 11.4 裸终端构建的坑与补救（按 shell 给两版）

在没经过 DevEco 的终端里直接跑 hvigorw（或 `build_project`），若 11.2 第一层 env 缺失 → 第二层占位符解析为空 → cjc 找不到 sysroot → `CompileCangjie` 报链接错误。补救（3 个必需 env，按所在 shell 选语法）：

**PowerShell（Windows）**：
```powershell
$env:DEVECO_HOME         = "C:\Program Files\Huawei\DevEco Studio"
$env:DEVECO_SDK_HOME     = "$env:DEVECO_HOME\sdk\default"
$env:DEVECO_CANGJIE_PATH = "$env:USERPROFILE\.cangjie-sdk\6.1\cangjie"
```

**bash / zsh（Linux / macOS）**：
```bash
# macOS
export DEVECO_HOME="/Applications/DevEco Studio.app"
# Linux（按实际安装路径）
# export DEVECO_HOME="/opt/deveco-studio"
export DEVECO_SDK_HOME="$DEVECO_HOME/sdk/default"
export DEVECO_CANGJIE_PATH="$HOME/.cangjie-sdk/6.1/cangjie"
```

**签名阶段另需 JDK 21+ 的 `java`**——三种来源任选其一：① 已在系统 PATH（`java -version` 能跑即可），② 设 `JAVA_HOME`（PS `$env:JAVA_HOME=...`；bash `export JAVA_HOME=...`），③ 用 DevEco 自带 JBR（路径见 11.2 末）。

或直接从 DevEco Studio 内的终端启动（继承环境，零配置，三平台通用）。
