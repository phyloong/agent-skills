## 变更标题：修复 AArch64 上含 VArray 的 @C struct 的 C FFI HFA 判定与传参约定
- 变更类型：SDK变更
- 变更类型细分：SDK中编译工具变更
- 原因分类：实现缺陷bug
- 归属项目：
- 归属部件：工具链
- 归属子系统：互操作
- 变更归属责任领域：互操作
- 访问级别：公开接口
- 是否兼容变更：不兼容变更
- 版本隔离：不隔离
- 领域内版本号：1.3.0
- 变更影响：开发态&运行态
- 变更触发来源：研发内部测试bug
- 关联 PR：
  https://gitcode.com/Cangjie/cangjie_compiler/merge_requests/2673
  https://gitcode.com/Cangjie/cangjie_test/merge_requests/3048

### 变更原因及必要性

【变更原因】：aarch64 Linux/macOS arm64 上，含 VArray 成员的 @C struct 未被识别为同质浮点聚合（HFA），C FFI 按指针而非浮点寄存器传参，C 侧按 AAPCS64 读取到错误参数（仅含 VArray<Float64, $3> 的结构体时 sum 结果为 1.5，期望 7.5）；同时含零长度数组字段的结构体被跳过零长度字段并误判为 HFA，与 Clang C ABI 不一致；aarch64 Linux/macOS arm64 上通过 C FFI 按值传递或返回含浮点 VArray 的 @C struct 持续得到错误结果，且与 C 代码 ABI 不兼容；含零长度数组字段的结构体仍与 Clang 约定不一致，两端混用时出现寄存器约定不匹配。

【变更必要性】：2：1年内发布接口，极少量应用依赖，当前修改影响小

【该变更被检测为不兼容，请解释必须变更的理由，不变更会有什么影响？变更了对开发者带来的收益是什么？】：

#### 1. 不兼容点：aarch64 上含非零长度浮点数组的 `@C struct` 在 C FFI 中由指针或通用寄存器传递改为按 HFA 浮点寄存器传递和返回

**必须变更的理由**

AAPCS64 要求满足条件的同质浮点聚合按浮点寄存器传参和返回；旧版 `IsHomogeneousAggregate` 拒绝 `llvm::ArrayType` 成员，`GetMappingArgInfo` 将结构体映射为 `[2 x i64]` 或指针，与 C 编译器生成的调用约定不一致。以仅含 `VArray<Float64, $3>` 的结构体为例：

```cangjie
@C
public struct Vec3d {
    public var v: VArray<Float64, $3> = [1.5, 2.5, 3.5]
}

foreign func sum_vec3d(x: Vec3d): Float64
```

C 侧 `double sum_vec3d(struct Vec3d x)` 按 AAPCS64 从 `d0..d2` 读取参数，旧版仓颉侧却按指针传递，导致结果错误（期望 7.5）。受影响的代码生成入口为 `LinuxAarch64CJNativeCGCFFI::GetMappingArgInfo` 和 `MacAArch64CJNativeCGCFFI::GetStructReturnType`。

**不变更会有什么影响**

aarch64 Linux/macOS arm64 上通过 C FFI 按值传递或返回含浮点 VArray 的 `@C struct` 的仓颉代码持续得到错误结果，并与 C 代码 ABI 不兼容；开发者只能绕开 `@C struct` 手工拆参或另写适配层。仅含 `VArray<Float64, $2>` 的结构体在通用寄存器与浮点寄存器之间、仅含 `VArray<Float64, $3>` 的结构体在指针与浮点寄存器之间失配，新旧产物混用会读到错误的参数或返回值。

**变更了对开发者的收益**

含 VArray 的 `@C struct` 可直接与 C 代码按值互传，行为与 Clang/GCC 的 AAPCS64 约定一致，开发者无需手工包装或拆参；本次变化仅限 aarch64 的 HFA 分类路径，x86_64 及非 HFA 场景不受影响。

#### 2. 不兼容点：含零长度数组字段的 `@C struct` 在 aarch64 C FFI 中由 HFA 浮点寄存器退回 `[2 x i64]` 通用寄存器传递

**必须变更的理由**

零长度数组字段若继续被当作可忽略的零尺寸字段，会与数组递归规则（`count == 0` 不构成 HFA）冲突，并继续与 Clang C ABI 对该类结构体的非 HFA 处理不一致。例如含两个 `Float64` 字段、末尾另有 `VArray<Float64, $0>` 的 16 字节结构体，旧版跳过零长度字段按 2 成员 HFA 使用 `d0`、`d1`，新版在 `UnwrapNonZeroArrays` 发现零长度数组后拒绝 HFA，统一按非 HFA 传递，避免同一结构体在不同编译器或语言边界出现两套寄存器约定。

**不变更会有什么影响**

含零长度数组的 `@C struct` 仍会被误判为 HFA，与 C 侧按 Clang 生成的非 HFA 调用约定不一致，跨语言按值调用或回调时读到错误参数；旧产物与按新规则生成的产物混用时，既有按值调用和回调出现寄存器约定不匹配，依赖旧约定的预编译组件无法直接链接。

**变更了对开发者的收益**

含零长度数组的 `@C struct` 在仓颉与 C/Clang 之间使用同一套 ABI 约定，跨语言边界行为可预测；受影响组件按统一约定重建后即可消除混用风险。

### 适配指导

**受影响场景**

- aarch64 Linux、macOS arm64 上，通过 `foreign func` 与 C 函数按值传递或返回 `@C struct`，且结构体包含 `VArray<Float32, $N>` / `VArray<Float64, $N>`（含嵌套 `@C struct`，展开后同类型浮点成员 1–4 个）的场景。
- 结构体含零长度数组字段（如 `VArray<Float64, $0>`）并作为 C FFI 按值参数、返回值或回调参数的场景。
- 上述结构体的旧编译器预编译产物（`.o`/`.so`/静态库）与新编译器产物混合链接，或跨版本回调的场景。

**示例代码**

#### 含 VArray<Float64, $3> 的 @C struct 按值传给 C 函数（仓颉侧）

```cangjie
@C
public struct Vec3d {
    public var v: VArray<Float64, $3> = [1.5, 2.5, 3.5]
}

foreign func sum_vec3d(x: Vec3d): Float64

unsafe main(): Int64 {
    let s = sum_vec3d(Vec3d())
    println("sum=${s}") // 修复前输出 sum=1.5，修复后输出 sum=7.5
    0
}
```

结构体仅含一个 VArray<Float64, $3> 成员，满足 3 成员 HFA 条件；修复后按 [3 x double] 用 d0..d2 传递。

#### 对应的 C 函数声明（AAPCS64 HFA）

```c
struct Vec3d {
    double v[3];
};

double sum_vec3d(struct Vec3d x)
{
    return x.v[0] + x.v[1] + x.v[2];
}
```

C 侧按 AAPCS64 从 d0..d2 读取参数；修复前仓颉侧按指针传递，因此读到错误值。

#### 含零长度数组字段的 @C struct（仓颉侧）

```cangjie
@C
public struct ZeroArr {
    public var a: VArray<Float64, $1> = [1.0]
    public var z: VArray<Float64, $0> = []
    public var b: Float64 = 2.0
}

foreign func sum_zero_arr(s: ZeroArr, x: UInt64, y: UInt64): Float64
```

修复前零长度字段被跳过，ZeroArr 按 2 成员 HFA 使用 d0、d1；修复后按 [2 x i64] 使用 x0、x1，与 Clang C ABI 一致。

**变动前后行为对比**

| 场景 | 阶段 | 变更前 | 变更后 |
|---|---|---|---|
| `Vec3d { v: VArray<Float64, $3> }` 作为 `foreign func` 参数按值传给 C 函数 `sum_vec3d` | 编译&运行 | IR 为 `call double @sum_vec3d(%"record.default:Vec3d"* ...)`，按指针间接传递；C 侧按 HFA 从 `d0..d2` 读取，实测 `sum=1.5`（错误） | IR 为 `call double @sum_vec3d([3 x double] ...)`，按 HFA 用 `d0..d2` 传递；实测 `sum=7.5`（正确） |
| `Vec4f`（两个 `Pair`，各含 `VArray<Float32, $2>`）按值传参并返回 | 编译&运行 | 非 HFA：按指针传参并使用隐藏返回缓冲区 | 识别为 4 成员 `Float32` HFA：按 `[4 x float]` 用浮点寄存器传参和返回 |
| `ZeroArr { a: VArray<Float64, $1>; z: VArray<Float64, $0>; b: Float64 }` 按值传给 C 函数 | 编译&运行 | 零长度字段被跳过，误判为 2 成员 HFA，使用 `d0`、`d1` | `UnwrapNonZeroArrays` 拒绝 HFA，按 `[2 x i64]` 使用 `x0`、`x1`，与 Clang C ABI 一致 |

**适配建议**

- 统一用同一版本编译器重新编译跨 C FFI 边界的仓颉代码与 C/C++ 代码；不要把旧版本生成的 `.o`/`.so`/静态库与新版本产物混合链接，也不要跨版本传递或回调这些 `@C struct`。
- 无法重建的预编译组件若依赖旧调用约定，在边界加 ABI 适配层（例如显式传指针或拆成标量参数），或让组件与调用方使用同一编译器版本。
- 含零长度数组字段的结构体不再按 HFA 传递；若业务需要 HFA，去掉零长度数组字段或改为显式标量字段。
- x86_64 及其他非 aarch64 目标行为不变；`Vec5d`（5 个 `Float64`）、`Int3`（`VArray<Int64, $3>`）等非 HFA 结构体仍按指针传递，无需改动。

**验证方法**

- 在 aarch64 Linux 上运行 PR #3048 的 C 联动用例 `hfa_varray.cj` / `hfa_varray.c`，确认 `sum_vec3d` 返回 7.5、`round_trip_vec4f` 字段符合预期。
- 用 `cjc --target aarch64-linux-gnu --save-temps` 查看 IR：含 VArray 的 HFA 结构体应生成 `[3 x double]` / `[4 x float]` 按值签名，不再是指针或 `byval`。
- macOS arm64 复用同一分类器，需在 macOS arm64 上补做实际运行验证（PR 描述注明未做平台运行验证）。
