# redis-cp3

**Redis from CP3, with a familiar client API.** `redis-cp3` speaks RESP2 over TCP and provides typed helpers for everyday Redis commands, plus `sendCommand()` when you need a command outside the helper set.

## Get started

### Requirements

- CP3 **v0.4.1 or newer** (native types; format-3 packages)
- A Redis-compatible server reachable over IPv4 TCP

### Install

Download `redis.cp3pak` from the [v0.3.0 release](https://github.com/Krishnesh-Mishra/redis-cp3/releases/tag/v0.3.0), then install it with CP3:

```sh
cp3 install redis.cp3pak
```

To build the package from a checkout, run `cp3 build`. The package is written to `.cp3/out/redis.cp3pak`.

### Connect and run commands

```ts
import { createClient, SetOptions } from "redis";

const redis = createClient("redis://127.0.0.1:6379");
await redis.connect();

await redis.set("user:1", "Mira", new SetOptions());
const name = await redis.get("user:1");
console.log(name);

await redis.quit();
```

`createClient()` defaults to `redis://127.0.0.1:6379`. URLs can include credentials, a port, and a database number:

```ts
const redis = createClient("redis://default:password@db.example.com:6380/2");
```

For explicit connection settings, create `CreateClientOptions` and pass it to `createClientWithOptions()`:

```ts
import { CreateClientOptions, createClientWithOptions } from "redis";

const options = new CreateClientOptions();
options.url = "redis://db.example.com:6380/2";
options.password = "secret";
options.connectTimeout = 5000;
const redis = createClientWithOptions(options);
```

## Optional connection pool

Most applications can use the default single connection. If you have a workload that sends many independent commands concurrently, you can ask the client to use several TCP connections:

```ts
const redis = createClient("redis://127.0.0.1:6379", { concurrency: 8 });
await redis.connect();
```

The pool distributes commands across its connections in round-robin order. `concurrency` defaults to `1` and accepts a whole number from `0` to `255`; `0` uses one connection for now. A pool may help with some workloads on multithreaded Redis-compatible servers, such as Dragonfly or Valkey, but the benefit depends on the server, its configuration, and the workload. It does not guarantee faster commands.

Each connection keeps replies matched to its own commands. Across different connections, commands can be processed in a different order than they were issued. Use `await` when one operation must finish before the next begins.

## Shared clients: one pool for many workers

In a multithreaded CP3 program the default above is per-caller: 20 workers calling `createClient(url, { concurrency: 16 })` build 20 independent pool heads — up to 320 server connections. Pass `shared: true` instead and every worker gets a lightweight local wrapper over ONE underlying pool head, created exactly once on a dedicated owner thread (the CP3 `SharedResource` runtime). Commands issued on any wrapper are forwarded to the owner thread, where the pool's sockets live, and completions are delivered back on the caller's loop:

```ts
// in each worker (or on the main thread):
const redis = createClient("redis://127.0.0.1:6379", { concurrency: 16, shared: true });
await redis.connect();
await redis.set("key", "value", new SetOptions());
```

`shared` defaults to `false` (also when the option is omitted), which is exactly the per-caller behavior described above.

**Which wrappers share a head?** The sharing key is built from the merged, defaulted connection fields — host and port after URL normalization (defaults `127.0.0.1` / `6379`), username and password exactly as parsed from the URL/options (no percent-decoding is added), and the database index with "absent" folded to `0` (so `redis://host:6379` and `redis://host:6379/0` share). Two wrappers share iff those fields match. `concurrency` and `connectTimeout` are **not** in the key: the first shared caller to create the head wins for pool sizing and connect timeout, and later callers join that head as-is. The runtime hashes the key (with the package and type) with SHA-256 and retains only the digest.

**Wrapper semantics**

| Aspect | Shared wrapper behavior |
| --- | --- |
| Commands | Full `RedisClient` surface (`get`/`set`/`echo`/`sendCommand`/…) forwarded to the one head. A raw `sendCommand(["QUIT"])` is refused. |
| `quit()` / `disconnect()` / `release()` | Release ONLY this wrapper's reference. The shared pool keeps serving every other wrapper and is destroyed only when the last wrapper releases. |
| `connect()` failure | If the head cannot be created (e.g. dead port), the awaiting `connect()`/command rejects and the failed entry is evicted: the next `connect()`/command — on the same wrapper or a fresh one — retries creation from scratch. |
| Events | Worker-local: handlers registered on a wrapper fire on that wrapper's own loop/lifecycle only (`ready` when this wrapper acquired the head, `error` when its creation attempt failed, `end` when this wrapper released). Head lifecycle events are not fanned out, and `close` is never emitted locally; an unexpected head loss surfaces as a rejected command instead. |
| Pub/Sub | Not available: `subscribe()`/`psubscribe()` (and `onMessage`/`onPatternMessage` registration) throw a clear error, because subscription mode is per-connection state. Use a separate non-shared client for subscriptions. |
| `isReady()` | Reports this wrapper's local state (acquired and not released). |

Shared clients require a CP3 compiler/runtime with `SharedResource` support (`std/concurrency`). The end-to-end shared harness is `python test_shared_suite.py`.

## Connection lifecycle events

Clients (single or pooled) emit these events, node-redis style:

| Event | Fired when |
| --- | --- |
| `ready` | Connected and ready for commands. On a pooled client, when every pooled connection is usable. |
| `connect` | The TCP connection is up (single client: before AUTH/SELECT completes; pool: a pool connect attempt started). |
| `error` | A connection, handshake, protocol, or pooled-worker error. The handler receives the error message as a `string`. |
| `close` | The socket closed unexpectedly (server dropped/reset the connection, a protocol error, or a failed connect attempt). The client is no longer ready; see "Reconnecting" below. |
| `end` | The client was deliberately ended with `quit()` or `disconnect()`. |

Register handlers before `connect()`. The typed helpers take zero-argument handlers for the payload-less events and are the recommended form:

```ts
let cacheReady = false;
const redis = createClient("redis://127.0.0.1:6379", { concurrency: 4 });
redis.onReady((): undefined => {
  cacheReady = true;
  return undefined;
});
redis.onError((err: string): undefined => {
  cacheReady = false;
  console.log("redis error:", err);
  return undefined;
});
redis.onClose((): undefined => {
  cacheReady = false;
  return undefined;
});
redis.onEnd((): undefined => {
  cacheReady = false;
  return undefined;
});
await redis.connect();
```

The generic `on(event, handler)` / `once()` / `off()` form also works — its handler receives the event's first payload as a string (`"error"` carries the message; payload-less events carry no meaningful value, so declare the parameter and ignore it):

```ts
redis.on("error", (err: string): undefined => {
  console.log("redis error:", err);
  return undefined;
});
redis.on("ready", (arg: string): undefined => {
  // "ready" has no payload; ignore arg, or use onReady() above.
  return undefined;
});
```

> Do **not** pass a zero-argument handler to generic `on()` (e.g. `redis.on("ready", () => { ... })`): on CP3 0.4.0 every generic-`on()` listener must declare the one string parameter — a zero-argument arrow fails C++ compilation against the listener type (a pre-existing compiler codegen limitation with `Listener` boxing, not specific to this client). That is exactly what `onReady()` / `onClose()` / `onEnd()` / `onConnect()` are for. `onError((err: string) => ...)` is equivalent to `on("error", ...)`.

`isReady()` reports the same state synchronously: `redis.isReady()` is `true` only while ready for commands.

### Reconnecting and single-flight `connect()`

- `connect()` is single-flight: calling it while an attempt is in flight returns that same pending outcome (no second socket), and calling it while already ready resolves immediately. Concurrent callers and internal reconnects share one attempt.
- Commands issued while a connect is in flight wait for it. Commands issued on a fresh client, after a failed connect, or after an unexpected close (`close`) start a connection attempt themselves — after Redis comes back, the next command on the same client succeeds without recreating it. (Subscribing still requires an explicit `connect()` first.)
- If a pooled connection is lost unexpectedly, the pool emits `error` (forwarded from the worker) and `close`, discards its workers, and the next command/`connect()` re-establishes the whole pool.
- After a deliberate `quit()` / `disconnect()` (`end`), the instance is finished: commands reject and `connect()` throws. Create a new client to reconnect deliberately.

## SET options

Pass a `SetOptions` instance as the third argument to `set()`:

```ts
const setOptions = new SetOptions();
setOptions.EX = 60;      // expire after 60 seconds
setOptions.NX = true;    // only set if the key does not exist
const result = await redis.set("lock", "1", setOptions);
```

Supported flags are `EX`, `PX`, `EXAT`, `PXAT`, `KEEPTTL`, `NX`, `XX`, and `GET`. A conditional SET that does not apply returns `null`.

## Available commands

| Area | Commands |
| --- | --- |
| Strings | `set`, `get`, `getset`, `getdel`, `mget`, `append`, `strlen`, `incr`, `decr`, `incrby`, `decrby` |
| Keys | `del`, `unlink`, `exists`, `type`, `rename`, `expire`, `pexpire`, `persist`, `ttl`, `pttl`, `keys`, `randomkey` |
| Hashes | `hset`, `hget`, `hmget`, `hgetall`, `hdel`, `hexists`, `hlen`, `hkeys`, `hvals`, `hincrby` |
| Lists | `lpush`, `rpush`, `lpop`, `rpop`, `llen`, `lindex`, `lset`, `lrem`, `ltrim`, `lrange` |
| Sets | `sadd`, `srem`, `smembers`, `sismember`, `scard`, `spop` |
| Server | `ping`, `echo`, `publish`, `select`, `dbsize`, `flushdb`, `flushall` |
| Connection | `connect`, `disconnect`, `quit`, `on`, `once`, `off`, `onReady`, `onError`, `onClose`, `onEnd`, `onConnect`, `isReady` |
| Pub/Sub | `subscribe`, `unsubscribe`, `psubscribe`, `punsubscribe`, `onMessage`, `onPatternMessage` |

`hgetall()` returns a `Map<string, string>`. `sendCommand(["COMMAND", "arg"])` sends a raw command and returns a `Promise<Frame>`. Redis integer replies and integer command arguments use `i64` (RESP integers are signed 64-bit, and millisecond timestamps exceed `i32`); ports, timeouts, database indexes, and `concurrency` use `i32`; flags use `bool`.

## Connection behavior

The client supports `redis://[username[:password]@]host[:port][/database]`. It authenticates and selects the requested database when connecting. The default TCP connection timeout is 10 seconds. Commands submitted while `connect()` is in progress wait until the connection is ready, and commands submitted on a never-connected or unexpectedly-closed client start a (single-flight) connect attempt — see "Connection lifecycle events". A connect attempt to a dead port rejects with the connection error (e.g. `ECONNREFUSED`) and fires `error`; the same client can retry `connect()` afterwards.

## Pub/Sub

Use a dedicated client for subscriptions so its Pub/Sub connection stays separate from your normal command client. Register a callback, subscribe, and publish:

```ts
const subscriber = createClient("redis://127.0.0.1:6379");
await subscriber.connect();
subscriber.onMessage((channel: string, message: string): undefined => {
  console.log(channel, message);
  return undefined;
});

await subscriber.subscribe("news");
await redis.publish("news", "hello");
await subscriber.unsubscribe("news");
await subscriber.quit();
```

Pattern subscriptions use `psubscribe()` and `onPatternMessage((pattern, channel, message) => ...)`; remove them with `punsubscribe()`. Call `connect()` before subscribing. Keep the subscription client at the default concurrency of one; Pub/Sub is not available on a pooled client.

## Compatibility notes

- RESP2 is supported. RESP3 is not implemented. TLS (`rediss://`) is unavailable in the current CP3 runtime build: its TLS client API uses a fail-closed backend.
- TCP connections use IPv4.
- Values are handled as UTF-8 text; binary-safe values are not supported.
- `KEYS`, `FLUSHDB`, and `FLUSHALL` have their usual Redis operational effects.

## Run the end-to-end suite

The suite requires Python, Docker, and CP3. It builds and installs the package, starts a temporary `redis:7-alpine` container on port `16379`, runs the client checks, and removes the container when finished:

```sh
python test_suite.py
```

## License

Apache-2.0; see [LICENSE](LICENSE).
