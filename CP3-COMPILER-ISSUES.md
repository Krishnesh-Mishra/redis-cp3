# Historical CP3 compiler issues found while implementing redis-cp3 (v0.2.1 -> v0.2.6)

> **Historical snapshot:** This log records compiler behavior observed through CP3 v0.2.6, with the latest status below verified on 2026-11-18. It is retained as implementation history and is not the current compatibility or release status of redis-cp3. The issues described here have since been corrected; use the README for current usage and requirements.

Environment: Windows 11 x64; `cp3c 0.2.1` (2026-11-10) at time of original filing, upgraded to `0.2.2`, `0.2.4`, `0.2.5`, `0.2.6`; Clang 23.1.4. Current, rerunnable repro lives in `tests/` (`python test_suite.py`); older scratch repros were removed.

Statuses: **[B]** looks like a bug · **[D]** by design / documented choice · **[?]** unknown, needs an author decision.

## How to read this file - verification status

- Sections **A-F** are v0.2.1-era historical reports. Most items were NOT independently re-verified on v0.2.6; treat them as historical. Where v0.2.4/v0.2.6 behavior was re-verified, a marker was added inline with a date.
- Sections from **"Status after v0.2.4"** onward were re-verified with mechanical repro packages (verbatim outputs inline).
- Section **"Status after v0.2.6"** is the current state of the pak route and the remaining consumer-side blockers.
- If release notes and this file conflict, the re-verified sections win; historical sections may describe already-fixed behavior.

---

## A. Importing / exporting types and classes (the big one)

### A1. `export interface` breaks the interface's name everywhere - [B]
```ts
export interface Opts { url?: string; }
class C { constructor(o: Opts) { ... } }   // CP3302: cannot find type name 'Opts'
```
The exported interface is unresolvable even in the same file. Workaround: keep the interface non-exported and add a bottom `export { Opts };` (that form worked on v0.2.1).

### A2. `export type` union aliases never register - [B]
```ts
export type Resp = string | number | null | Resp[];   // self-recursive or not
function use(v: Resp): void { ... }                    // CP3302: cannot find type name 'Resp'
```
The declaration itself never registers, so every use site reports CP3302. Union aliases without array members and without `export` work fine in the same file. Workaround: file-local aliases only.

### A3. Exported class self-references break - [B]
```ts
export class RedisClient {
  on(): RedisClient { return this; }   // CP3302: cannot find type name 'RedisClient'
}
```
[v0.2.4 verified 2026-11-15 - see 'Status after v0.2.4'] Cross-module self-reference annotations of ANY kind fail with CP3302 (field, parameter, generic spelling, alias before/after the class, recursive interface); same-file self-reference works; inline `export class` is required for member access across modules.

### A4. Imported class/interface names cannot be used as type annotations - [B/?]
```ts
import { Queue } from "std/collections";
import { TextEncoder } from "std/text";
import { TcpSocket } from "std/network";
class C { q: Queue<Cmd>; sock: TcpSocket; enc: TextEncoder; }   // all CP3302
```
[v0.2.4 verified 2026-11-15 - see 'Status after v0.2.4'] Same-package annotation references to imported classes/interfaces resolve (e.g. `frame: Frame` parameters lower correctly). What remains: the CP3302 self-reference family and the codegen member-access family (CP3204/CP3401 against imported class instances), documented with verbatim repros in the Status section below.

### A5. Function-typed interface members cannot resolve aliases (same file!) - [B]
```ts
type Tree = string | number | null | Tree[];
interface H { f: (v: Tree) => void; }   // CP3302: cannot find type name 'Tree'
```

### A6. Generic `Array<T>` spelling unsupported - [B/D]
`Array<string | null>` produced CP3302 "cannot find type name 'Array'" on v0.2.1. Must use `T[]`. [v0.2.4 verified 2026-11-15: `Array<T>` also fails for self-referential fields across module boundaries with CP3302 - r3302_spellings.cp3:9:1]

### A7. Nested/import following did not happen for type identity in `check` [v0.2.4 corrected 2026-11-15: check DOES walk the import graph and reports the CP3302 family - test/repro/src/r3302_user.cp3 exits 1 with CP3302 at the self-reference declaration in the imported module] - [B]
`cp3 check src/main.cp3` used to report **zero** errors for a program whose package build then failed with dozens of CP3302/CP3401 in *imported* files.

---

## B. Codegen (no C++ representation) - what `cp3 build` adds

### B1. `object` values are unrepresentable - [B]
`sock: object | undefined;` -> CP3401 "field 'sock' has a type with no C++ representation". Member calls on `object` are rejected at codegen; check was permissive.

### B2. Instantiated std generic classes lost member typing at codegen - [B]
```ts
const q = new Queue<Cmd>();
q.enqueue(x);   // check: fine; codegen: CP3414 "property 'enqueue' does not exist on type 'unknown'"
```

### B3. Function-typed fields *with* closures capture native handles - [verified OK, for contrast]
Works at codegen. This is the escape hatch redis-cp3 uses for the TCP socket.

### B4. Async functions don't auto-flatten - [B/D]
```ts
async connect(): Promise<RedisClient> {
  const parts = Promise.withResolvers<RedisClient>();
  parts.resolve(this);
  return parts.promise;   // CP3401: cannot assign 'Promise<RedisClient>' to 'RedisClient'
}
```
Fix: `return await parts.promise;`.

### B5. `Promise.withResolvers` resolver's return type is odd - [B/undocumented]
Resolver returns `undefined | null | undefined`, so assigning `{ resolve: parts.resolve }` to a member typed `(v: Frame) => undefined` fails CP3401; you must wrap:
```ts
resolve: (value: Frame): undefined => { parts.resolve(value); return undefined; },
```

### B6. Class-member function types of exported interfaces are limited to *concrete* values - [D?]
Everything crossing a function boundary needs a C++ spelling: ambient unions as `Promise<...>` value / parameter / return -> CP3401. Design consequence: heterogeneous RESP values must be modeled as class trees (`Frame`), which is what redis-cp3 does.

---

## C. Flow analysis / narrowing

### C1. `=== undefined` guards don't narrow - [B]
`x !== undefined` narrows, including in `else` blocks; `=== undefined` + break form failed CP3411/CP3401 at v0.2.1. ([v0.2.4: TypeScript-grade narrowing landed; see release notes])

### C2. `typeof x !== "object"` does not narrow - [B]
Negated forms narrow nothing. `typeof chunk === "string"` on the inferred TCP data chunk fails entirely ("typeof of this value has no static answer").

### C3. `if (x === undefined) break` also fails at arithmetic/call sites at check - [B]
`?.`/`??` are the reliable forms.

### C4. Property narrowing does not exist

### C5. `else`-branch narrowing inconsistent - [B]

---

## D. Casts, literals, return types

### D1. Cast rules reject identical/structural types - [B]
Only `object`-rooted casts are accepted (`object -> string[]` works).

### D2. `[]` empty literal assigns only to string[]-like targets - [B]
`unknown[] -> string[]` CP3401 even for `return [];` with annotation.

### D3. `void` return annotations rejected - [D?]
CP3420 "the 'void' type is removed; annotate the return as 'undefined' instead".

### D4. `parseInt` returns `number | null | undefined`; `.slice()` returns `string | null | undefined` - [D? undocumented]

### D5. `Map.size`/`Queue`-adjacent widths - [D]
`size`/`length` are `usize`-ish (u64); mixing with number literals -> CP3411 "cannot mix signed i32 with unsigned u64". Docs do document this one.

### D6. `isEmpty`-style property/method ambiguity is not diagnosed - [B]
`q.isEmpty` as a property is accepted as a boolean even if `isEmpty` is a method (functions are truthy).

---

## E. Diagnostics quality

### E1. Check used to miss type errors that only exist across modules / at codegen [v0.2.4 corrected 2026-11-15: check DOES report the CP3302 family; it STILL silently passes the CP3204/CP3401 member-access family - every r3401_*.cp3 exits 0 on check yet fails at build. Gate CI on `cp3 build`] - [B]
```
cp3 check src/main.cp3 was green while cp3 build reported 30+ errors across the same graph.
```

### E2. Error positions slightly off - [minor]

### E3. `package.json` rejected if it has a UTF-8 BOM - [B]

### E4. Compile diagnostics pipe to stderr along with normal output - [minor/?]

### E5. Exported-symbol export gate for packages - [docs gap]
packages with no exports reach the failure only at pack time.

---

## F. Confirmed working well (so they don't get "fixed" by accident)

- `export { a, b } from "./m.cp3"` - re-export syntax works - [v0.2.4 verified 2026-11-15: both forms PACK; but consumers cannot use multi-module packages through the pak: the stub keeps the intra-package import (CP3601). See pak findings in 'Status after v0.2.4']
- Expression-position inference across modules - members of imported classes typed fine **if you never name the type** - [v0.2.4 verified 2026-11-15: holds ONLY with `export class` ON the declaration; with a trailing export list even annotation-free members fail CP3401]
- Bottom `export { X }` of non-exported classes/interfaces.
- Class trees as return values (e.g. `Frame`).
- `x !== undefined` narrowing; `?.`/`??`; `if (x === undefined) return/break/continue` for direct reads of locally-declared unions.
- `typeof` narrowing on primitive-member unions.
- `instanceof` narrowing with **local** classes.
- Closures capturing TCP sockets stored in function-typed fields.
- `Promise.withResolvers<T>()` (once resolver return-type mismatch is wrapped).
- std `Map`/`Queue` as **locals** with method chains.
- `export default run;` with `type: "package"` producing a valid `.cp3pak`.

---

## Post-report crash (v0.2.1, install path) - fixed

v0.2.1 hard-crashed (`0xC0000005`, access violation) on `cp3 install <source-dir>`, leaving a partial package.

Fixed on v0.2.4: every `test_suite.py` run since 2026-11-13 packs the `.cp3pak` and installs it into the test app successfully.

## Post-report: v0.2.1 Windows MSI shipped no typed-arrays runtime headers - fixed

Codegen emitted `#include "cp3/typed_array.hpp"` whenever a program used any `T[]`; the MSI lacked the header.

Fixed in v0.2.2. All builds in this repo since use typed arrays without issue.

---

## Post-report: cross-module imported classes lose narrowing entirely (v0.2.2)

Minimal repro (was test/narrowcheck/):

```ts
// local.cp3
export class Frame { next: number; constructor() { this.next = 5; } }
export function parse(): Frame | undefined { return new Frame(); }

// index.cp3
import { Frame, parse } from "./local.cp3";

export class T {
  viaBreak(): number {
    for (;;) { const frame = parse(); if (frame === undefined) break; return frame.next; }
    return -1;
  }
}
```



## Status after v0.2.4 (verified 2026-11-15)

Every claim in this section was reproduced mechanically on 2026-11-15.

`test/repro/*.cp3` (failure cases) and `test/verify/` (positive cases) were scratch packages, since removed from the repo. Verbatim outputs recorded here; they held on v0.2.4.

### End-to-end state (v0.2.4)

- `cp3 check src/main.cp3` clean; `cp3 build` produced a `.cp3pak`.
- `cp3 install .cp3/out/redis-cp3.cp3pak`: no crash.
- The consumer app compiled once its TU referenced at least one symbol from the TCP client and server modules (`connectTcp` / `createTcpServer`), because `selectNativePackages` did not select the TCP backend TUs from pak-side references alone (only consumer-TU markers were scanned).
- The test app ran the full command list: connect, PING, SET, GET, TTL, APPEND, INCRBY, RPUSH, SADD, SISMEMBER, HGET, DEL, GET, QUIT.

### What works cross-module on v0.2.4

- `export class` ON the declaration: consumers can construct the imported class, read number/string properties, call methods, and call function-typed fields.
- Cross-module annotation references to imported class types resolve.
- `cp3 check` walks the import graph: r3302_user exits 1 with CP3302 at the self-reference declaration inside the imported module.

### What failed - reproduced (v0.2.4, verbatim)

CP3302 family - reported by BOTH check and build:

    r3302_user.cp3 importing r3302_selfref.cp3:
    r3302_selfref.cp3:2:1: error: CP3302: cannot find type name 'Frame'

    r3302_spell_user.cp3 importing r3302_spellings.cp3:
    r3302_spellings.cp3:2:1: error: CP3302: cannot find type name 'PlainNode'
    r3302_spellings.cp3:4:1: error: CP3302: cannot find type name 'GenericNode'
    r3302_spellings.cp3:6:1: error: CP3302: cannot find type name 'GenericList'
    r3302_spellings.cp3:9:1: error: CP3302: cannot find type name 'ArrNode'
    r3302_spellings.cp3:12:1: error: CP3302: cannot find type name 'RecursiveIFace'

Codegen family - reported by `cp3 build` ONLY (`cp3 check` exits 0):

    r3204_assign.cp3:3:1:    CP3204: invalid assignment target: this target has no C++ write form
    r3401_length.cp3:4:13:   CP3401: property access 'url' has no C++ representation
    r3401_funcfield.cp3:3:1: CP3401: type mismatch: 'reject' is not a method of this value
    r3401_forof.cp3:5:3:     CP3401: type mismatch: for-of needs an array or a string
    r3401_ternary.cp3:5:13:  CP3401: ternary branches have no common C++ type

### pak route findings (v0.2.4)

A multi-module package could not be consumed through the pak on v0.2.4: the generated `index.cp3` stub kept intra-package imports that were never shipped -> consumers failed `CP3601: cannot find module './widget.cp3'`, regardless of the export form. `cp3 install <dir>` produced the same stub. Conclusion: only single-file packages were consumable through the pak.

### Renaming/move note

redis-cp3 was renamed to `redis` in v0.1.0 of this repo (2026-11-17) per the maintainer's call (import specifier `redis`), repository stays `redis-cp3`.

---

## Status after v0.2.6 (verified 2026-11-18)

### What changed

- **.cp3pak is now a source package** (formatVersion 2). `cp3 build` packs the entry's relative-import closure as plain `.cp3` sources at package-relative paths + `cp3pak.json` (formatVersion: 2). No signature stub, no compiled members, no binary cache.
- **Multi-module .cp3pak packages are installable again** (the old stub kept never-shipped relative imports -> CP3601/CP3302 in consumers). Verified: installing `redis.cp3pak` works; the consumer TU compiles the package sources like ordinary modules.
- **Old packages no longer install.** v0.2.5 pak files are incompatible; all packages must be rebuilt.
- Format note: packages escaping the package root or carrying formatVersion != 2 are rejected with no files extracted.

### The blocker that remains: consumer TUs mis-emit imported pak class-types

When a **consumer** (the application) uses the installed `redis` pak, the consumer's generated C++ references package class-types under the consumer's own namespace, which does not exist:


    index.cpp:8:52:  error: no member named 'RedisClient' in namespace 'cp3_mod_index'
    index.cpp:13:265: error: no member named 'SetOptions'  in namespace 'cp3_mod_index'
    index.cpp:38:257: error: no member named 'SetOptions'  in namespace 'cp3_mod_index'
    index.cpp:39:257: error: no member named 'SetOptions'  in namespace 'cp3_mod_index'


Generated consumer code builds `::cp3::runtime::Ref<::cp3_mod_index::RedisClient>` etc., while the package sources compile into `cp3_mod_src_client::RedisClient` / `cp3_mod__cp3_packages_redis_src_main::createClient`. The mismatch is deterministic (reproduced via `python test_suite.py`, and manually via `cd tests; cp3 build`).

Practical consequence: v0.2.6 makes pak consumers unable to *construct* references to any class-based pak API whose classes live in declared module files. The plain `redis-cp3` layout is fine for the package build (`cp3 build` packs), and `cp3 install` extracts, but a consumer application cannot currently compile against it.

### Related one-liners (also observed)

- `console.log` of a `(string|null)[]` crashes consumer C++ lowering: `arrayElementText` has no `std::optional<std::string>` overload (typed-arrays `array_extras.hpp:89`).
- Ambient `(string|null)[]` elements are not indexable from consumer code: `CP3405: value of type '$ambient' is not indexable`.
- Passing a zero-argument lambda where the ABI expects a `cp3::runtime::Listener` value fails: `no viable conversion from '(lambda)' to 'cp3::runtime::Listener'`.
- Consumer functions annotated with the pak's `RedisClient` (e.g. `case(redis: RedisClient)`) become *explicit template instantiations* whose definitions never leave the package: linker `undefined symbol: connectionCases<std::shared_ptr<...RedisClient>>`.

### CI guidance

- Gate on `cp3 build`, not `cp3 check`: the member-access family passes check silently.
- The consumer (tests/) gate is the real end-to-end check; it currently fails at codegen for the consumer-namespace reason above.

### Not yet verified / unknowns

- Whether consumer consumers can **call** methods on `Ref<client::RedisClient>` globals baked by CP3 into the consumer namespace, or whether the mis-namespace emission affects every annotation of pak-class values (it does, based on the error footprint).
- Whether v0.2.7 targets this (the CP3601/CP3302 consumer fix shipped in v0.2.6, so consumer-side member typing is the obvious next wave).
- TCP-marker requirement in consumer TUs: still unverified on v0.2.6 (the consumer TU does not get far enough to link TCPs since the namespace bug blocks it).
