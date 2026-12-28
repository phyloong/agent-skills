# 字段取值规则

每条字段都应能追溯到 issue 描述、PR 描述/diff、兼容性结论或仓库路径；把依据写进 `analysis.field_rationale`。证据不足时给最可能值，并把备选与确认问题写进 `analysis.open_questions`，不要静默猜测。

## 通用规则

1. **兼容性结论来自候选评论原文**：`is_compatible`、`incompatibility_response` 与不兼容点来自所选候选结论评论的原文（由模型读取判定，默认取 `latest_candidate`），不得从 PR 标题推断或编造；在 `source.compatibility_conclusion` 记录所选评论与 `verdict`，并在 `analysis.evidence_quotes` 放原文逐字摘录（至少 verdict 行 1 条 + 每个不兼容点各 1 条，兼容/误报分支每个澄清点算 1 条，互不重复；无编号或单行候选也至少要 1 条 `points` 与 2 条互不相同的原文连续摘录，见 [compatibility-conclusion.md](compatibility-conclusion.md)）。
2. **PR 族而非单个 PR**：同一 issue 下的修复 PR、测试 PR 都读；`analysis.pr_roles` 标明每个 PR 是修复、测试还是配套改动。变更行为总结以修复 PR 的 diff 为准，测试 PR 只用于确认覆盖范围。
3. **默认值**：`domain_version` = `1.3.0`；`version_isolation` = `不隔离`；`project` 难以区分时 `null`。默认值只适用于有明确默认的字段；边界类型（如 `change_type` 在 `语言规则变更` 与 `SDK变更` 之间）不可静默定值，必须写进 `analysis.open_questions`。
4. **一条不兼容点一条回应**：`incompatibility_response.points` 的 `index` 必须从 1 连续递增并覆盖模型从所选结论原文提取的每一条，不得合并或漏条。

## 枚举字段

### 变更类型 `change_type`

判据是**语言规范本身是否修订**，不是变化发生在哪个代码路径。

| 取值 | 适用信号 |
|---|---|
| `语言规则变更` | 语言规范、语言规则本身被修订（语法、语义、类型系统规则调整等）；不能因变化发生在编译器代码路径就归此类 |
| `API变更` | 公开 API（stdlib / public API / system API）的签名、语义或二进制接口变化 |
| `SDK变更` | SDK 组成/打包/工具接口/构建产物形态变化；以及 cjc/cjpm/cjlint 等编译工具的代码生成、诊断、ABI 行为变化（即使破坏兼容性，只要语言规范本身未变就算 SDK变更） |
| `UX规格变更` | 交互、视觉、动效等 UX 规格变化 |
| `IDE界面变更` | IDE 界面布局、操作入口变化 |
| `ROM变更` | 系统 ROM 镜像相关变化 |
| `三方库变更` | 三方库版本或行为变化 |

**判定顺序（先问规范是否修订）**：

1. 语言规范是否修订？是 → `语言规则变更`。
2. 规范没变，改的是 cjc/cjpm/cjlint 实现或行为 → `SDK变更` + `SDK中编译工具变更`；其中：
   - `cjpm.toml` 字段 → `SDK变更` + `应用配置文件字段（cjpm.toml）`
   - 构建链 → `SDK变更` + `SDK构建环境变更`
   - 通用工具 → `SDK变更` + `SDK中通用工具`
3. 公开 API 契约变化 → `API变更`。

可选 `analysis.change_type_basis` 取 `规范修订` / `实现缺陷修正` / `其他`，用于记录核心判定依据。当 `change_type` 需在 `语言规则变更` 与 `SDK变更` 之间权衡时，必须在 `analysis.open_questions` 同时写出**当前取值、判定依据（语言规范是否修订）、备选值**，不得静默定值。

**`工具链行为变更` 的边界**：只适用于语言规则修订后由工具链实施的情形（规范修订后编译期诊断/代码生成同步变化），不作为编译器 bug 修复的默认归属；规范未变时编译器/构建工具的实现或行为变化（含缺陷修复）取 `SDK变更` + `SDK中编译工具变更`。

### 原因分类 `reason_category`

| 取值 | 适用信号 |
|---|---|
| `实现缺陷bug` | issue 为 `[Bug]`、PR 为 `fix(...)`，实现与既定规则/ABI 不符 |
| `方案设计问题` | 原设计本身有缺陷，需要调整方案 |
| `隐私安全问题` | 安全/隐私漏洞、CVE、安全评审结论 |
| `UX规格变化` | UX 规格主动调整 |
| `语言规则变化` | 语言规则主动演进（非缺陷修复） |
| `API规范问题` | API 命名/签名/规范不合规 |
| `上游开源社区触发变更` | 上游社区版本升级或规则变化触发 |

### 归属项目 `project`

`OH` / `HO` / `2D` 之一或 `null`。只有 issue/PR 标签、描述或仓库归属能明确指向时才填；模板允许“难以区分可不选”，不要为了填满而猜。

### 归属部件 `component`

| 取值 | 适用信号 |
|---|---|
| `工具链` | 编译器（cjc）、运行时、cjpm/cjfmt/cjlint 等工具链组件 |
| `SDK` | 语言 SDK、标准库/扩展库交付物、API 头文件与接口层 |
| `文档` | 仅文档变更 |
| `ArkUI框架` | ArkUI 框架代码 |

### 归属子系统 `subsystem` 与变更归属责任领域 `responsible_domain`

两者枚举相同，通常取同一值；若 issue/PR 标签已明确责任领域，以标签为准。按仓库 + 改动路径判断：

| 仓库 / 路径信号 | 取值 |
|---|---|
| `cangjie_compiler` 的 `frontend`、`src/Frontend`、parser/sema/AST | `编译前端` |
| `cangjie_compiler` 的 `src/CodeGen`、LLVM 后端、代码生成（非 C FFI 专项） | `编译后端` |
| `cangjie_compiler` 的 C FFI / `@C` / `foreign` / interop 路径（如 `CJNativeCGCFFI`） | `互操作` |
| `cangjie_runtime` | `运行时` |
| `cangjie_stdx` | `stdx` |
| 标准库（std） | `标准库` |
| public API / system API 声明与接口层 | `publicAPI&systemAPI` |
| `cangjie_tools`、cjpm、cjfmt、cjlint | `tools` |
| cjc 驱动/参数解析 | `driver` |
| ArkUI 相关仓库/路径 | `ArkUI开发框架` |

路径同时命中两类时（例如 `src/CodeGen/CJNative/CJNativeCGCFFI.cpp` 既是 CodeGen 又是 C FFI），按**变更语义**选主值（C FFI 调用约定 → `互操作`），把另一个写进 `open_questions`。

### 访问级别 `access_level`

- `公开接口`：公开语言特性、公开 API、`@C struct` / `foreign func` 等开发者可见能力。
- `系统接口`：system API / 系统能力接口。
- `其他`：内部工具、文档、非接口类改动。

### 是否兼容变更 `is_compatible`

枚举：`兼容变更` / `不兼容变更` / `废弃变更`，通常取 `不兼容变更`。由所选候选结论评论的 `verdict` 决定：

- `verdict = incompatible` → `不兼容变更`（确属废弃类变更时可取 `废弃变更`），二选一走 `breaking_justification`；
- `verdict = compatible`（含正向“误报”）→ `兼容变更`，二选一走 `compatible_clarification`。

不要写布尔值（`true` / `false`），也不要只写“是/否”。

### 变更影响 `change_impact`

- `开发态`：只影响编译期（诊断、类型检查、源码兼容性、生成代码形态）。
- `运行态`：只影响运行期行为（ABI、运行时库、性能/结果）。
- `开发态&运行态`：两者都受影响。生成代码/调用约定变化且运行结果受影响时选此项。

### 变更触发来源 `trigger_source`

| 取值 | 适用信号 |
|---|---|
| `三方应用需求` / `三方应用反馈bug` | 描述来自三方应用需求或缺陷反馈 |
| `自研应用需求` / `自研应用反馈bug` | 描述来自自研应用 |
| `研发内部规划需求` | 内部需求/规划、feature 类 PR |
| `研发内部测试bug` | 内部测试/审计发现（如“数组审计组实测发现”） |
| `安全隐私禁忌需求` / `安全隐私禁忌bug` | 安全/隐私合规要求或漏洞 |
| `开源软件版本升级` | 上游开源组件升级 |
| `产品线诉求` | 产品线提出 |

issue 作者是内部测试/审计团队且为 bug 报告时取 `研发内部测试bug`；无法判断报告方时在 `open_questions` 请用户确认。

## 文本字段

### 关联 PR `related_prs`

必填字符串数组，列出证据中 `pr_family[].url` 的全部关联 PR（修复、测试、配套及跨仓库 PR），去重保序。每项只放一个 PR 链接，不得为空白、带首尾空白或包含换行。申请表按「关联 PR」字段多行渲染，每行一个 PR 链接。

### 变更标题 `title`

一句话概括“哪个平台/组件 + 什么规则 + 怎么变”。不要照抄 PR 的 Conventional Commits 前缀（`fix(codegen):` 等），不要换行；建议 ≤ 60 个字符（schema 上限 80）。

### 变更类型细分 `change_type_detail`

取值由 `change_type` 决定，必须从对应列表中选 1 项（schema 的 `x-form.options_by_change_type` 与 `allOf` 条件共同约束，`validate` 会核对配对）：

| `change_type` | `change_type_detail` 可选值 |
|---|---|
| `API变更` | 接口原型变更、接口行为变更、废弃变更、删除变更、历史注释变更、元服务标签变更、新增 API 未进行版本隔离 |
| `SDK变更` | SDK中通用工具、SDK中编译工具变更、SDK构建环境变更、应用配置文件字段（cjpm.toml） |
| `UX规格变更` | 视觉布局变更、交互行为变更、人因动效声振变更 |
| `语言规则变更` | 工具链行为变更、语法（cj/ArkUI）规则变更、代码规范变更、时序变更、语言builtin接口变更 |
| `IDE界面变更` | 工程管理变更、编译构建（含流水线）变更、调测和调试变更、调优变更、日志变更、模拟器相关变更、命令行工具变更 |
| `ROM变更` | `NA` |
| `三方库变更` | `NA` |

值必须与列表**逐字一致**（含 `SDK中通用工具` 的无空格写法、`新增 API 未进行版本隔离` 的空格、全角括号）。`ROM变更` 与 `三方库变更` 固定填 `NA`。

`工具链行为变更` vs `SDK中编译工具变更`：前者仅用于语言规范修订后由工具链实施（编译期诊断/代码生成随规范同步变化）；后者用于语言规范未变时编译器/构建工具的实现或行为变化，含缺陷修复。例如 AArch64 C FFI 的 HFA 分类修复是 cjc 编译器实现/ABI 行为变化，语言规范未修订，取 `SDK变更` + `SDK中编译工具变更`。

### 变更原因及必要性 `reason_necessity`

必填对象，**只从问题出发**描述，不写问题发现活动，也不写修复动作；四个子字段都必填，且 `problem` / `impact_if_unchanged` / `necessity_rationale` 不得为空白字符串：

- `problem`：问题是什么——具体现象、触发条件、错误机制；**禁止**写“XX 审计组/测试发现并提交 issue #n”“在 XX 实测发现”等发现活动描述（触发来源已在 `trigger_source` 体现）；**禁止**写修复方案、改动动作或待办事项（“修复了……”“修改某函数”“需改为……”）；
- `impact_if_unchanged`：不修复有什么影响——错误结果、与标准/其他语言或 ABI 的不兼容、受影响的平台与场景、混用后的后果；
- `necessity_level`：`0`–`4` 选 1，含义见下表；
- `necessity_rationale`：为什么选该必要性等级（阶段/影响范围/证据），仅作填表依据，不渲染到申请表。

| 取值 | 含义 |
|---|---|
| `0` | 安全隐私类、合规类、或严重舆情 |
| `1` | 影响头部App |
| `2` | 1年内发布接口，极少量应用依赖，当前修改影响小 |
| `3` | 1年以上发布接口，但暂无舆情反馈 |
| `4` | 多个应用依赖，但暂无舆情反馈 |

证据不足时的暂定规则：安全/隐私/合规问题取 `0`；处于 alpha/新发布阶段、场景细分且无外部反馈取 `2`；接口发布超过 1 年且无舆情取 `3`；已知多应用依赖取 `4`。无论取哪个值，都在 `open_questions` 说明依据并请用户确认。

渲染为 `【变更原因】：problem；impact_if_unchanged。`（两段各自去掉首尾空白与末尾 `。；;.`，用「；」连接后补句号）与 `【变更必要性】：<level>：<说明>`（只保留选中项）；`necessity_rationale` 不渲染。

### 二选一 `incompatibility_response`

每个 `point` 分两层组织：`incompatibility_point` 必须是**一行**（一句话概括不兼容点，不含换行，细节不堆在这里），`response` 按部分拆开逐节说明。申请表按“不兼容点一行 + 各部分小节”渲染。

- `is_compatible` 为 `不兼容变更` 或 `废弃变更` → `mode = breaking_justification`，每条写全三个部分：
  - `why_must_change`：**必须变更的理由**——规则/ABI/正确性依据、旧行为与新行为的机制差异，可附最简示例场景代码（如结构体/调用片段与对应 C 侧声明）；
  - `impact_if_unchanged`：**不变更会有什么影响**——错误结果、不可互操作、寄存器/ABI 约定失配、混用后果；
  - `developer_benefit`：**变更了对开发者的收益**——正确性、与 Clang/GCC 等约定一致、少写包装。
- `is_compatible = 兼容变更`（结论为兼容/误报）→ `mode = compatible_clarification`，每条同样以一行 `incompatibility_point` 开头，`clarification` 作为一个部分逐点说明为何是误报（可带能直接证明兼容的示例/依据）。即使候选正文无编号或只有一行，也至少写 1 条 `points`（`index=1`，对应原检测点或整段结论）并逐条澄清。

三个（或澄清）部分各自成段、按上述顺序书写；每个字段都要指向具体机制/入口/平台，避免“为了正确性”“提升体验”这类空话。

二选一内容必须逐条说明不兼容原因（误报分支逐条澄清），存在任一条未澄清时，申请内容不符合完整度要求，无法提交。

## 待确认项的写法

`analysis.open_questions` 每项一条，包含：字段名 + 当前取值 + 不确定原因 + 备选值。例：

- `归属子系统`：按 C FFI 取「互操作」；若按代码目录 CodeGen 归属，应改为「编译后端」。
- `变更必要性`：暂选 2；若接口发布已超过 1 年且无舆情，请改为 3 或 4。
- `变更类型`：当需在 `语言规则变更` 与 `SDK变更` 之间权衡时，必须同时写出当前取值、判定依据（语言规范是否修订）与备选值。