# 兼容性判定规则

## build 号从哪里来

| 平台 | 位置 |
|---|---|
| macOS | `/Applications/DevEco-Studio.app/Contents/Resources/build.txt` |
| Windows | `<安装目录>\build.txt` |

内容形如 `DS-261.23567.138.36.2600851`。去掉产品码前缀 `DS-` 后得到
`261.23567.138.36.2600851`，**全部数字段**都参与比较，前缀短的一方按补零处理
（`261.23567` 与 `261.23567.138.36.2600851` 相等）。报告里只展示前两段
（`261.23567`）便于阅读。

`product-info.json` 的 `dataDirectoryName`（如 `DevEcoStudio26.0`）决定配置目录名，
不要硬编码版本号。

## 区间语义

插件在 `plugin.xml` 里用 `<idea-version since-build="..." until-build="..."/>`
声明可运行的 build 区间。

| 写法 | 含义 |
|---|---|
| `since-build="241"` | build ≥ 241 |
| `until-build="243.*"` | 仅限 243 分支，261 视为**不兼容** |
| `until-build="262.1"` | build ≤ 262.1（含） |
| 缺省 `until-build` | 无上限，任何更新的 build 都算"声明兼容" |

判定：`since <= build <= until`。实测样例（build = 261.23567）：

| 声明 | 结果 | 说明 |
|---|---|---|
| since 243.23654, until 243.* | 不兼容 | 上限卡在 243 分支 |
| since 261.22158, until 261.* | 兼容 | |
| since 261.23567, until 262.* | 兼容 | 恰好等于下限 |
| since 241, 无 until | 兼容 | |
| since 261.23568, 无 until | 不兼容 | 差 1 也拒 |

## 平台变体

部分插件（带原生组件的，如 GitHub Copilot）按 OS/arch 分发包，并把平台写进版本号：

```
1.20.0-261-linux-arm64
1.20.0-261-linux-x64
1.20.0-261-macos-arm64
1.20.0-261-macos-x64
1.20.0-261-windows-arm64
1.20.0-261-windows-x64
```

规则：**只要列表里存在带平台后缀的条目，该插件就是平台相关的**，此时必须
①只保留 `macos|linux|windows` 与 `arm64|aarch64|x64|x86_64|amd64` 尾部匹配当前宿主机的条目，
②同一插件里不带平台后缀的通用条目（如 `1.20.0-252`）一并丢弃——否则会把通用包
当成"最新"装进平台相关插件目录。

arch 别名：`arm64` ≡ `aarch64`；`x64` ≡ `x86_64` ≡ `amd64`。

## 声明兼容 ≠ 运行可用

市场只看 `since`/`until`，而 DevEco 是华为定制分支。声明兼容的插件仍可能因为：

- 调用了 IntelliJ 平台内部 API，该 API 在华为分支被改动或移除；
- 声明依赖的模块（`com.intellij.modules.*`）在 DevEco 中不存在或版本不同；
- 原生二进制与 IDE 的 JBR 版本不匹配（DevEco 26 用 JBR 25）。

所以**装完必须重启并做一次日志复核**（`post-check`），把
`PluginException` / `NoClassDefFoundError` / `Failed to load plugin`
这类运行期失败抓出来。声明层通过只是必要条件。

## 内置插件不在处理范围

内置插件随 IDE 一起分发，由华为维护，不升级、不替换：

- macOS：`<安装目录>/Contents/plugins`（即 `/Applications/DevEco-Studio.app/Contents/plugins`）
- Windows：`<安装目录>\plugins`

只处理用户插件目录：

| 平台 | 用户插件目录 |
|---|---|
| macOS | `~/Library/Application Support/Huawei/<dataDirectoryName>/plugins` |
| Windows | `%APPDATA%\Huawei\<dataDirectoryName>\plugins`（其次 `%LOCALAPPDATA%\Huawei\...`） |

## 同 id 双副本：谁遮蔽谁

用户插件目录里可能出现一个与 IDE 自带插件**相同 xmlId** 的目录。它不是"自编译
插件"，而是旧版安装残留；直接按市场查询会得到 404，再被误判成"非市场插件"。

判定分两步，缺一不可：

1. **这个 id 是不是自带？** 读 `<配置目录>/bundled_plugins.txt`，每行
   `xmlId|category`。这份文件由 IDE 按当前安装生成，比按目录名猜测可靠得多。
   实测 DevEco 26.0.0.851：
   - `com.huawei.deveco.intelligent-assistant`（CodeGenie）在列；
   - `com.huawei.cangjie-support-plugin`、`com.intellij.plugins.vscodekeymap` 不在列。
2. **自带的那份是否兼容当前 build？** 到 `<安装目录>/plugins/<目录>/lib/*.jar`
   （macOS 为 `<App>/Contents/plugins/<目录>/lib/*.jar`）里找
   `META-INF/plugin.xml`，用同一套 `since`/`until` 规则重新判定。

结果语义：

| 本地副本 | id 自带 | 自带版本兼容 | 状态 |
|---|---|---|---|
| 不兼容 | 是 | 是 | `stale-copy`：用户目录残留，实际由自带版本提供 |
| 不兼容 | 是 | 否 | `no-compatible`：自带版本也不兼容，需等 IDE 升级 |
| 不兼容 | 是 | 读不到 | `stale-copy`，但注明版本信息缺失 |
| 兼容 | 是 | 任意 | `ok`：通常加载的是自带版本，无需处理 |
| 不兼容 | 否 | — | 正常进入市场/状态判定 |

**为什么残留副本可能零影响**：同 id 时 IDE 只会保留一份。实测 CodeGenie：
自带目录是 `26.0.0.851`（`223.0 ~ 261.*`），用户目录残留是 `6.1.1.300`（`~243.*`）；
启动日志里它出现在 `Loaded bundled plugins` 而不是 `Loaded custom plugins`，
即实际加载的是自带版本。用户副本声明"不兼容 261"完全不影响运行。

因此 `stale-copy` **不进入安装队列、不自动删除**，只建议用户移到备份；
删不删由用户决定。把这种副本按"不兼容插件"升级或删除，都是错的。

## 声明层 vs 运行层

`plugins/` 目录只说明"声明了什么"，`idea.log` 里的
`Loaded custom plugins:` / `Loaded bundled plugins:` 才说明"实际加载了什么"。
两者要用同一份报告对照，不能只看目录数：

- 目录里有、日志里没加载：残留或遮蔽，`scan --loaded` 标为 `未加载`；
- 目录里有同 id、日志里由 bundled 提供：`自带同 id（残留副本）`；
- 日志里出现 `Migrate ... to ProjectActivity`：平台弃用告警，不改运行行为，
  不能当作加载失败，更不能据此回滚。

对应的日志文件：

| 平台 | idea.log |
|---|---|
| macOS | `~/Library/Logs/Huawei/<dataDirectoryName>/idea.log` |
| Windows | `%LOCALAPPDATA%\Huawei\<dataDirectoryName>\log\idea.log` |

Windows 多一层 `log\`。拼错不会抛异常，只会让 `post-check` 找不到日志并报告"无异常"，
属于最难发现的假阴性——路径统一由 `ide.log_file()` 负责，不要自己拼。

`disabled_plugins.txt` 里列出的 xmlId 是用户主动禁用的插件：默认**不升级**，
除非显式要求（`--include-disabled`）。升级也不改变其禁用状态。
