# TypeScript 模式

各条规则的代码示例见下文，适用场景见 `references/typescript-practices.md`。通用规则按 `references/principles/type-system-discipline.md` 与 `references/principles/boundary-discipline.md`。

## 品牌类型

为基本类型加品牌以防混用。边界验证一次，内部信任类型。

```ts
type AgentId = string & { readonly __brand: "AgentId" };

function isAgentId(input: string): input is AgentId {
  return isUUID(input);
}

function parseAgentId(input: string): AgentId {
  if (!isAgentId(input)) throw new Error(`Invalid agent id: ${input}`);
  return input;
}

function focusAgent(id: AgentId): void {
  /* input is trusted */
}
```

沿用 `readonly __brand: 'X'` 约定。

## 可判别联合

所有变体共用同一判别字段，各自用唯一字面量，排除矛盾组合。

```ts
// Don't. Boolean + optionals lets contradictory states exist.
type DiffState = { loading: boolean; diff?: GitDiff; error?: string };

// Do. Only valid states exist.
type DiffState =
  | { kind: "loading" }
  | { kind: "ready"; diff: GitDiff }
  | { kind: "error"; error: string };
```

统一选用一个判别字段名，例如 `kind`、`type` 或 `tag`。

## 构造合法形状

用合法的组成部分构造类型，省去对宽类型的反复检查。

可变长元组表达非空。

```ts
type NonEmpty<T> = [T, ...T[]];

// Don't: T[] plus a length check every caller must repeat
function pickWinner(entries: string[]): string {
  if (entries.length === 0) throw new Error("no entries");
  return entries[Math.floor(Math.random() * entries.length)];
}

// Do: an empty value of the type can't exist
function pickWinner(entries: NonEmpty<string>): string {
  return entries[Math.floor(Math.random() * entries.length)];
}
```

接入普通 `T[]` 时用 guard 窄化一次，把非空事实带入类型。

```ts
const isNonEmpty = <T>(arr: T[]): arr is NonEmpty<T> => arr.length > 0;
```

成对元素表达偶数长度。

```ts
type Pairs<T> = [T, T][];
```

起点加时长表达时间范围。

```ts
// Don't: a comment holds the invariant
type TimeRange = { start: Date; end: Date }; // start <= end

// Do: a negative range can't be written; derive end when needed
type TimeRange = { start: Date; durationMs: number };
```

`durationMs` 用普通 number，仅在裸数值可能误传为时长时加品牌。表示法排除独立填写的终点，负时长仍需约束。先让非法状态无法构造，再按需提供 `pairs.flat()` 或 `rangeEnd()`。

## 最简全类型

每个操作都有定义时保留 `T[]`。

```ts
const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0); // [] is 0, fine
```

宽类型逼出 `!`、`arr[0] as T` 或「不可能」异常时，收紧用处的类型。

```ts
// Don't: partiality smuggled past the compiler
function newestSession(sessions: Session[]): Session {
  return sessions.at(0)!;
}

// Do: strengthen the input; the assertion disappears
function newestSession(sessions: NonEmpty<Session>): Session {
  return sessions[0];
}
```

也可将结果放宽为 `Session | undefined`，让签名覆盖所有输入。

## 用 `unknown` 替代 `any`

外部数据用 `unknown`，窄化后再用。

```ts
// Don't
function handle(input: any) {
  return input.foo.bar;
}

// Do
function handle(input: unknown) {
  if (typeof input === "object" && input !== null && "foo" in input) {
    // narrowed; compiler verifies access
  }
}
```

外部来源包括 RPC、`JSON.parse`、`postMessage`、IPC、文件、环境变量及数据库结果。

## 优先使用 schema

先找项目的运行时 schema 库及已有 schema，再考虑手写逐字段 guard。用同一 schema 验证并推导类型，避免多份形状走散。

```ts
import { z } from "zod";

const UserSchema = z.object({
  id: z.string().uuid(),
  role: z.enum(["admin", "member"]),
});

type User = z.infer<typeof UserSchema>;

function parseUser(input: unknown): User {
  return UserSchema.parse(input);
}
```

失败是预期分支时用 `safeParse`。其他库用它的等价推导方法。单个 guard 不引入新 schema 依赖。

## `as` 的约束

只有类型系统已证实断言时才可转换。

```ts
import { z } from "zod";

// Don't
const user = data as User;

// Don't
function isUser(data: unknown): data is User {
  return typeof data === "object" && data !== null && "id" in data;
}

// Do
const userSchema = z.object({ id: z.string(), name: z.string() });
type User = z.infer<typeof userSchema>;

function parseUser(data: unknown): User {
  return userSchema.parse(data);
}
```

类型先行时，为 validator 标注所证明的类型。下例去掉 `name`，赋值就无法通过编译。

```ts
type User = { id: string; name: string };

const userSchema: z.ZodType<User> = z.object({ id: z.string(), name: z.string() });
```

去掉已有 `as` 前先找无法推导的原因，并按实际原因处理。

- 缺判别字段就补上，用可判别联合。
- 来源类型过宽，例如 `Record<string, unknown>`，先窄化。
- 边界缺类型就用掌握实际形状的 schema 解析，仅在确实没有时加 schema。
- 确实无法直接表达时，用品牌或 `satisfies`。

## 窄化顺序

按优先顺序使用。

1. **可判别联合的 switch / if。** 编译器自动窄化。
2. **`in`。** `"key" in obj` 仅留下含 `key` 的变体。
3. **`typeof` / `instanceof`。** 处理基本类型和 class 实例。
4. **自定义 guard。** 前三种不够时用。
5. **`as`。** 验证后才用。

```ts
function area(s: Shape): number {
  if ("radius" in s) return Math.PI * s.radius ** 2; // narrowed to circle
  return s.width * s.height; // narrowed to rect
}
```

## 类型 guard

guard 必须真的验证其主张。虚假的 guard 会隐藏与错误断言一样的问题。

```ts
function isCircle(s: Shape): s is Shape & { kind: "circle" } {
  return s.kind === "circle";
}
```

能按判别字段窄化时优先采用。

## 穷尽检查

在 default 分支把判别值赋给 `never` 类型的局部变量。

```ts
// Value-returning switch
function area(s: Shape): number {
  switch (s.kind) {
    case "circle":
      return Math.PI * s.radius ** 2;
    case "rect":
      return s.width * s.height;
    default: {
      const _exhaustive: never = s;
      return _exhaustive;
    }
  }
}

// Void switch
function handle(s: Shape): void {
  switch (s.kind) {
    case "circle":
      drawCircle(s);
      break;
    case "rect":
      drawRect(s);
      break;
    default: {
      const _exhaustive: never = s;
      void _exhaustive;
    }
  }
}
```

返回值的 switch 用返回式，语句式 switch 用 void 形式。

## 用 `satisfies` 替代 `as`

`satisfies` 验值且保留字面量类型。

```ts
// Don't. Widens, loses literal types.
const config = { theme: "dark", cols: 3 } as Config;

// Do. Validates AND preserves literal types.
const config = { theme: "dark", cols: 3 } satisfies Config;
// config.theme is "dark" (literal), not string
```

## 边界验证

数据进入时验证一次，内部信任类型。按 `references/principles/boundary-discipline.md`。

- **线格式（proto、JSON-RPC）。** 有此解析选项时用 `ignoreUnknownFields` 保持前向兼容。
- **持久化 JSON。** 用带版本的数据块，解析时捕获异常。
- 深层调用链不重复验证。

## 从 schema 推导类型

`.proto`、OpenAPI、GraphQL schema 或数据库迁移已定义形状时，从生成类型推导。

```ts
// Don't. Duplicate shape, drifts when the schema changes.
type CheckSummary = {
  totalCount: number;
  checks: { name: string; status: string }[];
};
function renderChecks(s: CheckSummary) {
  /* ... */
}

// Do. Derive from the generated schema type.
import type { ChecksMessage } from "<generated module>";
function renderChecks(s: Pick<ChecksMessage, "totalCount" | "checks">) {
  /* ... */
}
```

新写接口前先看 `Pick`、`Omit`、`Parameters`、`ReturnType`、`Awaited`、`typeof`。

## 对象参数

```ts
// Don't. Swap two args, still compiles.
openFile(uri, {
  startLineNumber: 10,
  startColumn: 1,
  endLineNumber: 10,
  endColumn: 1,
});

// Do. Order-independent, self-documenting.
openFile({
  uri,
  selection: {
    startLineNumber: 10,
    startColumn: 1,
    endLineNumber: 10,
    endColumn: 1,
  },
});
```

逐帧渲染、tokenizer、parser 等分配成本显著的热路径可保留位置参数。
