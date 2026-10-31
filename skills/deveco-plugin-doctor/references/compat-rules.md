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

对应的日志文件：

| 平台 | idea.log |
|---|---|
| macOS | `~/Library/Logs/Huawei/<dataDirectoryName>/idea.log` |
| Windows | `%LOCALAPPDATA%\Huawei\<dataDirectoryName>\log\idea.log` |

Windows 多一层 `log\`。拼错不会抛异常，只会让 `post-check` 找不到日志并报告"无异常"，
属于最难发现的假阴性——路径统一由 `ide.log_file()` 负责，不要自己拼。

`disabled_plugins.txt` 里列出的 xmlId 是用户主动禁用的插件：默认**不升级**，
除非显式要求（`--include-disabled`）。升级也不改变其禁用状态。
