# 适配指导写法

适配指导是写给**使用该语言/API 的开发者**看的，不是写给评审者或维护者的内部说明。模板要求包含：受影响的具体场景、示例代码、变动前后代码的编译/运行行为变化；简洁但全面。

## 结构

对应 `adaptation_guide` 的字段，渲染为固定小节：

| 小节 | JSON 字段 | 要求 |
|---|---|---|
| 受影响场景 | `affected_scenarios[]` | 平台/架构、触发构造、调用方式；至少一条 |
| 示例代码 | `examples[]` | `title` / `language` / `code`；至少一个可编译/可对照的示例，可加 `note` |
| 变动前后行为对比 | `behavior_changes[]` | `scenario` / `phase`（`编译`、`运行`、`编译&运行`）/ `before` / `after`；至少一条 |
| 适配建议 | `guidance[]` | 开发者要做什么：重建、隔离版本、边界适配、迁移写法；至少一条 |
| 验证方法 | `verification[]` | 可选；如何确认适配完成（运行用例、看 IR、目标平台验证） |

## 写法规则

1. **先写场景再写代码**：场景要具体到架构和构造，例如“aarch64 Linux 上通过 `foreign func` 按值传递含 `VArray<Float64, $N>` 的 `@C struct`”，不要写“所有使用 C FFI 的用户”。
2. **代码示例取自真实用例**：优先用 issue 复现片段或 PR 测试文件里的代码（如 `Vec3d`、`ZeroArr`、`hfa_varray.c`），不要编造不存在的 API 或语法。
3. **前后对比必须落到行为**：
   - 编译期：IR/签名/诊断/生成代码的变化（如 `call double @sum_vec3d([3 x double] ...)` vs 指针参数）；
   - 运行期：实际结果、寄存器约定、ABI 混用后果（如 `sum=1.5` → `sum=7.5`）。
   表格的“变更前/变更后”写事实，不写“可能有问题”这类模糊判断；未验证的平台明确标注。
4. **适配建议可执行**：写清“重编译所有跨边界产物”“不要新旧混链”“无法重建时在边界加 ABI 适配层”“去掉零长度数组字段”等动作；不要只写“注意兼容性”。
5. **不要重复二选一内容**：二选一解释“为什么必须变”，适配指导回答“开发者怎么改”。
6. **范围边界**：明确哪些目标/构造不受影响（如 x86_64、`Vec5d`/`Int3` 等非 HFA），避免开发者过度修改。
7. **简洁**：每条建议一句话；示例代码只保留触发变化所需的最小片段。

## 检查清单

- [ ] 是否包含至少一条受影响场景，且写明了平台/架构与触发构造？
- [ ] 是否包含至少一段示例代码（带语言标记）？
- [ ] 是否对每个变化场景写了“变更前/变更后”的编译或运行行为，且 `phase` 标注正确？
- [ ] 是否说明了旧产物/新产物混用的后果与重建要求？
- [ ] 是否给出可执行的适配步骤和验证方式？
- [ ] 是否区分了已实测与未验证的平台（如 macOS arm64 未运行验证）？
- [ ] 是否避免泄露内部实现细节堆砌，让开发者能直接照做？

## 本仓库实测案例（issue #1483 / PR #2673、#3048）

分类说明：该 HFA 案例在申请表中取 `SDK变更` + `SDK中编译工具变更`（语言规范未修订，属 cjc 编译器实现/ABI 行为变化），与 [field-rules.md](field-rules.md) 的判据及 [example.md](example.md) / [example-application.json](example-application.json) 一致。

- 受影响场景：aarch64 Linux / macOS arm64，含 `VArray<Float32/Float64, $N>` 的 `@C struct` 按值传参/返回；含零长度数组字段的结构体；旧产物与新产物混用。
- 示例：`Vec3d { v: VArray<Float64, $3> }` + C `sum_vec3d`；`ZeroArr { a: VArray<Float64, $1>; z: VArray<Float64, $0>; b: Float64 }`。
- 行为对比：`sum=1.5`（按指针传递）→ `sum=7.5`（`[3 x double]` HFA）；`ZeroArr` 从 `d0/d1`（误判 HFA）→ `x0/x1`（`[2 x i64]`，与 Clang 一致）。
- 完整成品见 [example.md](example.md)，对应 JSON 见 [example-application.json](example-application.json)。
