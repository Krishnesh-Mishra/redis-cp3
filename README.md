# redis-cp3

A Redis client library written in CP3 — node-redis-style API (`createClient()`, `await redis.get/set/…`), RESP2 over raw TCP, TypeScript-flavored syntax.

> **Status: pre-release / compiler-blocked.**
> `cp3 build` (package build) works on CP3 v0.2.6 and produces a `.cp3pak` source package.
> `cp3 install <pak>` itself installs. But consumer applications on **v0.2.6 cannot compile against this package today** — the consumer TU emits `namespace 'cp3_mod_index'` for imported pak class-types instead of the package namespace (`no member named 'RedisClient' / 'SetOptions' in namespace 'cp3_mod_index'`). That's a v0.2.6 codegen bug, reproduced deterministically via `python test_suite.py`. Nothing about this repo can override it.
>
> Track: `CP3-COMPILER-ISSUES.md` ("Status after v0.2.6") and this file, until a fix lands in CP3.

## What this is

- RESP2 client, one request in flight at a time, FIFO reply dispatch
- `std/network` raw TCP transport, IPv4 only
- `Frame`-tree replies internally; typed commands unwrap them for you (`get`, `mget`, `hgetall`, …)
- `sendCommand(args: string[])` escape hatch returning raw `Promise<Frame>`
- Offline queue while `connect()` is in flight (after AUTH/SELECT if configured)
- Requires **CP3 ≥ v0.2.6** (pak format v2 — older paks are not installable)

## Repository layout

```
src/
  main.cp3           entry — createClient factory + package exports
  client.cp3         RedisClient (connect/AUTH/SELECT lifecycle, events, commands)
  types/options.cp3  CreateClientOptions, SetOptions
  lib/frame.cp3      Frame class tree, RESP parser/encoder
  lib/reply.cp3      Frame -> CP3 values (get/hmget/… unwraps)
  que/fifo.cp3       pending-command FIFO (head pointer + sentinel)
  connection/url.cp3 redis:// URL normalization
  utils/*.cp3        small shared helpers
tests/
  index.cp3          full API smoke suite (imports the installed pak)
test_suite.py        build → install pak → Docker redis:7-alpine → run → assert
CP3-COMPILER-ISSUES.md  running log of compiler issues found while building this
```

## Intended usage (works once the v0.2.6 consumer-namespace bug is fixed)

```ts
import { createClient, SetOptions } from "redis";

const redis = createClient("redis://127.0.0.1:6379");

await redis.connect();

await redis.set("user:1", "mira", new SetOptions());
const name = await redis.get("user:1");

await redis.quit();
```

Options passed positionally to `createClient` follow the URL:

```ts
const redis = createClient("redis://default:password@db.example.com:6380/2");
// url, host?, port?, username?, password?, database?, connectTimeout?
```

Set flags for `set`:

```ts
const options = new SetOptions();
options.EX = 60;      // expire after N seconds
options.NX = true;    // only set if absent
await redis.set("lock", "1", options);
```
> Note: member-property writes on pak-class instances inside *consumer TUs* are currently rejected by CP3 (`no C++ write form`), so flagged-SET in consumer TU goes through `redis.sendCommand(["SET", key, value, "EX", "60"])` until the consumer-member fix lands. See `CP3-COMPILER-ISSUES.md`.

## API surface

Strings: `set`, `get`, `getset`, `getdel`, `mget`, `append`, `strlen`, `incr`, `decr`, `incrby`, `decrby`  
Keys: `del`, `unlink`, `exists`, `type`, `rename`, `expire`, `pexpire`, `persist`, `ttl`, `pttl`, `keys`, `randomkey`  
Hashes: `hset`, `hget`, `hmget`, `hgetall` (returns `Map<string, string>`), `hdel`, `hexists`, `hlen`, `hkeys`, `hvals`, `hincrby`  
Lists: `lpush`, `rpush`, `lpop`, `rpop`, `llen`, `lindex`, `lset`, `lrem`, `ltrim`, `lrange`  
Sets: `sadd`, `srem`, `smembers`, `sismember`, `scard`, `spop`  
Server: `ping`, `echo`, `select`, `dbsize`, `flushdb`, `flushall`  
Raw: `sendCommand(["COMMAND", "arg"])`, `Promise<Frame>`  
Connection: `connect()`, `disconnect()`, `quit()`, events `connect`/`ready`/`error`/`end`

## Running the suite

Requires Docker. One shot:

```sh
python test_suite.py
```

Builds, installs the pak, starts a throwaway `redis:7-alpine` container on `127.0.0.1:16379`, runs `tests/index.cp3` against it, prints and verifies `CASE …` output, and always tears the container down.

## Limitations of the library itself

- RESP2 only, no RESP3, no TLS (`rediss://`), no pub/sub, IPv4 only
- One command in flight at a time (no pipelining yet)
- Values are UTF-8 bytes, same as CP3 strings — do not push binary through it
- Consumer TUs currently cannot: write member properties of the imported option classes, index package-returned ambient arrays, or annotate consumer functions with the pak's `RedisClient` (template definitions don't cross the pak). See issues doc.
- Requires **CP3 ≥ v0.2.6** (pak format v2 breaks v0.2.5 and earlier)
- Internal folder layout exists; multi-module packages are installable since v0.2.6, but the consumer-link for pak class types is not yet fixed.

## License

Apache-2.0. See `LICENSE`.
