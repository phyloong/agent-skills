# 仓颉项目自动探索清单

Phase 0 按本清单扫描，产出 `<OUTPUT_PATH>/meta.json`（§9 schema）。只读操作，不修改被分析项目。可先运行 `scripts/scan_project.py` 生成草稿，再按本清单语义补充（脚本产物中 `scan_warnings` 字段列出截断/异常，须复核）。

## 0. 判断工程形态（决定后续探测路径）

| 形态 | 信号 | 源码位置 |
|---|---|---|
| 独立仓颉工程 | 根目录 `cjpm.toml` + `src/` | `src/`（或 `src-dir` 指定处） |
| 鸿蒙混编模块 | 模块根 `cjpm.toml` + `build-profile.json5` 含 `buildOption.cangjieOptions.path`；`oh-package.json5` 依赖含 `lib<name>.so` 的 `file:` 协议（指向 `src/main/cangjie/types/lib<name>`） | `<module>/src/main/cangjie/`（`src-dir` 指定） |

两种形态都按后续清单探测，混编形态额外记录：`compile-option`（通常带 `--dy-std`）、`[target.*-ohos]` 平台配置、ArkTS 侧桥接文件（`types/lib<name>` 下的 `.d.ts`、`Index.d.ts` 导出名）。

## 1. 定位项目根

- 含 `cjpm.toml` 的目录；多个 `cjpm.toml` 时优先最深/最完整的（工作区根的 cjpm.toml 是 `[workspace]` 表，成员模块才是 `[package]` 表）。
- 若无：含多个 `*.cj` 且有 `src/` 或 `package` 声明的目录。
- 排除目录：`target/`、`.git/`、`build/`、`node_modules/`、`oh_modules/`、`.hvigor/`。

## 2. 读取构建配置（cjpm.toml）

`[package]` 标准字段（存在才记录）：

- `cjc-version`：cjc 版本约束（仓颉版本的主证据）
- `name`、`version`、`description`
- `output-type`：`executable`（可执行）| `static`（静态库）| `dynamic`（动态库）
- `src-dir`：源码根（默认 `src`；混编模块通常 `src/main/cangjie`）
- `compile-option`、`link-option`：编译/链接选项
- `package-configuration`：按包配置

其他节：

- `[dependencies]`：依赖列表与版本，形态有版本号、path（本地）、git（tag/branch/commitId）；鸿蒙仓颉库常用 `[target.*.bin-dependencies]`（.cjo 二进制依赖，`path-option`/`package-option`）
- `[dev-dependencies]`、`[test-dependencies]`
- `[target.<三元组>]`（如 `x86_64-unknown-linux-gnu`、`aarch64-linux-ohos`）：按平台的编译配置
- `[workspace]`：members（多模块工程标志）
- `[profile.customized-option]`：自定义编译选项（如鸿蒙的 `debug`/`release`）
- `[ffi.c]`：C 互操作配置

## 3. 探测版本信息

| 来源 | 命令/位置 |
|---|---|
| git commit | `git rev-parse HEAD` |
| git tag | `git describe --tags --always` |
| git remote | `git remote -v` |
| cjpm.toml | `version` 字段 |
| CHANGELOG | 最新条目 |

各来源不一致时全部记录到 `meta.json` 的 `version_conflicts`，以 git HEAD 为准冻结。

## 4. 探测仓颉版本

- 主证据：`cjpm.toml` 的 `cjc-version` 约束。
- 若环境可用：`cjc --version`（不可用不臆造）。
- 备选推断：源码中有区分度的语法特性（属性宏 `@Foo[...]`、`spawn`、泛型 `type` 别名等），标 `[推断]`。`macro`/`interface` 等早期特性区分度低，不作依据。

## 5. 探测文档

- `README*`（根目录、docs/）
- `docs/`、`doc/`、`documentation/`
- `CHANGELOG*`、`RELEASE*`
- 源码中的 `/** */` 文档注释
- `examples/`、`samples/`、`demo/`
- license：`LICENSE`/`LICENSE-*`/`COPYING` 文件（cjpm.toml 没有 license 字段）

## 6. 探测源码结构

- 所有 `*.cj` 文件与所在目录（按 `src-dir` 推导的源码根聚合）。
- `package` 声明（包是最小编译单元；module = 一个 cjpm 工程 = 包的集合）。
- 可见性四档：`private` < `internal`（**顶层声明默认值**）< `protected` < `public`。**未加修饰符的顶层声明不是 public**——这是公开类型清单的判定基准。`package` 声明本身默认 `public`，`import` 默认 `private`。
- `import` 语句汇总 → 内部包（package）依赖关系。
- 顶层声明：`class`、`interface`、`struct`、`enum`、`extend`（扩展）、`type` 别名、`func`（顶层函数——库公开 API 的主体）、`let`/`var`/`const`（全局变量/常量）；executable 工程根包还有 `main` 入口。
- 宏：定义必须在 `macro package` 声明的包中，且该包 cjpm.toml 有 `compile-option = "--compile-macro"`——这是识别宏包的最可靠信号。源码中的 `@Xxx` 需区分宏调用（`@MacroName`）与注解（`@Test`、`@Bench`、`@C`、`@OverflowWrapping`、自定义 `@Annotation`）。
- 测试：`*_test.cj`（与被测文件同目录并列，cjpm test 约定）为主信号，辅以 `@Test`/`@Bench`/`@Configure` 标注和 `tests/` 目录。
- **`macros/` 与 `unittest/` 目录**：多见于 `std` 一类官方库——`macros/` 内是宏包（常带自己的 `cjpm.toml`、`[workspace]` 成员），`unittest/` 是测试支撑。切分考古员时按包切，不按目录名想当然。
- **`ohos.*` 平台包**：常见形态是独立 `cjpm.toml` 工程再作为依赖被引入，源码树内可能根本没有 `ohos.*` 的实现。源码里搜不到不等于不存在——记入 `scan_warnings`，交底层能力侦探从依赖/文档侧确认。

## 7. 探测公开入口

- 由 `[package].output-type` 判断：`executable`（入口为根包 `main` 函数）/ `static` / `dynamic`。
- `public` 修饰的顶层类型/函数/属性。
- **`public import` 重导出**：`public import a.b.f` 把别包符号纳入本库公开面——判定公开入口时必须纳入，只看 `public` 修饰会漏。
- 混编模块：`types/lib<name>/Index.d.ts` 的导出声明 == ArkTS 侧可见面。
- 示例代码中的 import 语句 → 实际使用入口。

## 8. 网络资料候选（仅记录，不深挖）

- 库的远程仓库（`git remote -v` 结果）。
- 官方仓颉文档站相关页面候选。
- 官方 release / tag 页面候选。
- 每条记录 URL + 访问日期 + 对应版本，供网络研究员使用。
- 网络不可用：记录环境限制，不编造候选。

## 9. meta.json 产出格式

```json
{
  "lib_name": "",
  "version": "",
  "commit": "",
  "tag": "",
  "cangjie_version": "",
  "repo_url": "",
  "license": "",
  "project_root": "",
  "project_form": "standalone|harmonyos-mixed",
  "source_roots": [],
  "source_files": [],
  "doc_paths": [],
  "test_paths": [],
  "example_paths": [],
  "deps": [],
  "build_system": "cjpm",
  "output_type": "",
  "src_dir": "",
  "cjpm_roots": [],
  "public_entry": "",
  "version_conflicts": [],
  "candidate_web_sources": [],
  "scan_warnings": [],
  "scanned_at": ""
}
```

字段语义：`source_roots` 为去重后的源码目录列表（按包/目录聚合），`source_files` 为 `.cj` 文件清单（供考古员切片）；`cjpm_roots` 为全部含 `cjpm.toml` 的目录（多 `cjpm.toml` 时供核对主根选择）；`src_dir` 为 `[package].src-dir` 原值（缺省空，实际源码根是 `<root>/src`）；`scanned_at` 为 ISO 8601 UTC。`scan_warnings` 记录扫描截断、解析异常（存在即须人工/语义复核）。

**脚本只负责机械扫描，不负责判定**：`project_form` 仅按 `build-profile.json5` + `src/main/cangjie` 两个信号初始判定，识别不准时由主 Agent 按 §0 的语义信号修正（如实测的鸿蒙工程把这些放在模块子目录、或 `cjpm.toml` 位于工作区根而真实模块在 members 中）。
