# 穿刺探针模板集

最小正交探针模板，覆盖 ArkTS↔Cangjie 互操作穿刺常用验证维度。每文件聚焦一维，每条声明编号，便于失败时精确定位。

## 使用方法

1. 先用 §1 契约三件套跑通"hello world"基线（阶段 1）。
2. 复制所需维度模板到探针目录（如 `<module>/spike_decl/`，**不进 cjpm src-dir**）。
3. 跑工具/手写产物 → 逐文件 cjc 编译 → 记录 PASS/FAIL 到特性编号（F1/F2…）。
4. 边界模板（§9 inheritance）单独跑证伪，记录每种尝试的报错。
5. **避关键字**：类型/字段名避开 `Callback`、`spawn`、纯数字段、带连字符路径——这些会让工具/编译器本身崩溃。

---

## 1. 契约三件套最小样例（基线，先跑通这个）

三处契约对齐的 hello world，跑通了再写复杂探针。

**Cangjie 实现** `cangjie/index.cj`：
```cangjie
package ohos_app_cangjie_entry          // == cjpm.toml package.name == lib<name>.so

import ohos.ark_interop.JSModule
import ohos.ark_interop.JSContext
import ohos.ark_interop.JSCallInfo
import ohos.ark_interop.JSValue

func addOne(runtime: JSContext, callInfo: JSCallInfo): JSValue {
    let n = callInfo[0].toNumber()       // 取参
    return runtime.number(n + 1).toJSValue()  // 必须 return JSValue
}

let _ = JSModule.registerModule { runtime, exports =>
    exports["addOne"] = runtime.function(addOne).toJSValue()   // 导出名 "addOne"
}
```

**契约声明** `cangjie/types/libohos_app_cangjie_entry.so/Index.d.ts`：
```ts
export declare function addOne(n: number): number;   // 名字与 exports["addOne"] 对齐
```

**ArkTS 调用** `ets/spike_math/AddOne.ets`：
```ts
import { addOne } from 'libohos_app_cangjie_entry.so'   // .so 后缀

export function tryAddOne(): number {
    return addOne(41)   // 期望 42
}
```

**UI 触发** `ets/pages/Index.ets`：
```ts
import { tryAddOne } from '../spike_math/AddOne'

@Entry @Component
struct Index {
  @State result: number = 0
  build() {
    Button('addOne(41)').onClick(() => { this.result = tryAddOne() })
    Text(`result: ${this.result}`)
  }
}
```

三处对齐：包名 `ohos_app_cangjie_entry` ↔ 导出名 `addOne` ↔ 函数签名 `return JSValue`。跑通后改 `build-profile.json5` 的 `arkOptions.runtimeOnly.sources` 加 `./src/main/ets/spike_math/AddOne.ets`。

---

## 2. class_features.d.ts（class 各形态）

```ts
// F1: 实例属性
export class C1 { a: number; }
// F2: readonly 属性
export class C2 { readonly b: string; }
// F3: optional 属性
export class C3 { c?: boolean; }
// F4: 静态属性
export class C4 { static d: number; }
// F5: 实例方法
export class C5 { m(x: number): string; }
// F6: 带参构造器
export class C6 { constructor(n: number); }
// F7: extends 单继承
export class C7 extends C1 { e: string; }
// F8: implements 接口
export interface I8 { f: number; }
export class C8 implements I8 { f: number; }
```

## 3. interface_features.d.ts

```ts
// F1: 基础属性接口
export interface I1 { a: number; b: string; }
// F2: 方法接口
export interface I2 { m(x: number): string; }
// F3: 可选属性
export interface I3 { c?: boolean; }
// F4: readonly
export interface I4 { readonly d: number; }
// F5: 继承多接口
export interface I5 extends I1, I2 { e: string; }
// F6: 函数类型属性（边界，易错）
export interface I6 { cb: (x: number) => string; }
// F7: 索引签名（边界，常被丢弃）
export interface I7 { [key: string]: number; }
```

## 4. enum_features.d.ts

```ts
// F1: 数字 enum
export enum E1 { A, B, C }
// F2: 字符串 enum
export enum E2 { X = "x", Y = "y" }
// F3: 异构 enum
export enum E3 { A, B = "b" }
// F4: const enum
export declare const enum E4 { A = 1, B = 2 }
// F5: 位运算 enum
export enum E5 { Read = 1, Write = 2, Exec = 4 }
```

## 5. function_features.d.ts

```ts
// F1: 基础函数声明
export function f1(a: number): string;
// F2: 可选参数
export function f2(a: number, b?: string): void;
// F3: 默认参数
export function f3(a: number, b: string = "x"): void;
// F4: 剩余参数
export function f4(...args: number[]): number[];
// F5: 重载
export function f5(a: number): string;
export function f5(a: string): number;
// F6: 泛型函数
export function f6<T>(a: T): T;
```

## 6. typelevel_features.d.ts（类型层特性）

```ts
// F1: type alias 基础
export type T1 = { a: number; b: string };
// F2: 泛型 type alias（边界，易丢 <T>）
export type T2<T> = { value: T; };
// F3: Record
export type T3 = Record<string, number>;
// F4: 元组
export type T4 = [number, string, boolean];
// F5: 交叉类型（边界，常被丢弃）
export type T5 = { a: number } & { b: string };
// F6: 联合类型
export type T6 = string | number;
```

## 7. value_features.d.ts（值导出）

```ts
// F1: const 基础类型
export const V1: number = 42;
// F2: const 对象字面量
export const V2 = { a: 1, b: "x" };
// F3: const 字符串
export const V3: string = "hello";
// F4: const 位运算
export const V4: number = 1 | 2;
// F5: let
export let V5: boolean;
```

## 8. module_features.d.ts（模块导出形态）

```ts
// F1: export default
const D = { a: 1 };
export default D;
// F2: export { x as y } 别名
export class M2 { a: number; }
export { M2 as M2Alias };
// F3: re-export
export { V1 } from "./value_features";
// F4: 命名空间
export namespace N4 { export const x: number = 1; }
```

## 9. inheritance_features.d.ts（边界证伪专用）

> 不在常规矩阵里，单独跑证伪。验证"Cangjie 侧能否继承/子类化工具生成的 ArkTS class 包装器"。

```ts
// 被继承的基类（互操作生成的通常是不透明包装器）
export class Base {
  a: number;
  constructor(n: number);
  m(): string;
}
// F1: 子类化（尝试1：不显式 super）
export class Child1 extends Base { b: string; }
// F2: 子类化（尝试2：带参构造尝试拿 JSObject 传 super）
export class Child2 extends Base { b: string; constructor(n: number); }
// F3: 子类化非 open 类（尝试3）
export class Sealed { a: number; }
export class Child3 extends Sealed { b: string; }
```

证伪预期：三尝试均 cjc 报错（无零参 super / JSObject 无 asObject 来源 / 非 open 类不可继承）。记录每尝试报错首行 + 根因归类（语言限制 vs 契约限制 vs 工具 bug）。

---

## 归因记录模板

每探针编译后填一行到结果表：

| 探针文件 | 特性编号 | 支持状态 | 证据（报错首行 / PASS） | 归因（bug 编号 / 限制类型） |
|---|---|---|---|---|
| class_features | F1 | ✅ | PASS | - |
| enum_features | F3 | ❌ | `redefinition of 'A'` | B3 |
| inheritance_features | F1 | ❌ | `no zero-arg super` | 语言限制 |

支持状态分档：✅支持良好 / ⚠️部分支持（记缺陷）/ ❌不支持（记报错）/ 🚫静默丢弃（生成空类或 `JSValue/* FIXME */`）。
