# redis-cp3

**Redis from CP3, with a familiar client API.** `redis-cp3` speaks RESP2 over TCP and provides typed helpers for everyday Redis commands, plus `sendCommand()` when you need a command outside the helper set.

## Get started

### Requirements

- CP3 **v0.4.0 or newer** (native types; format-3 packages)
- A Redis-compatible server reachable over IPv4 TCP

### Install

Download `redis.cp3pak` from the [v0.2.0 release](https://github.com/Krishnesh-Mishra/redis-cp3/releases/tag/v0.2.0), then install it with CP3:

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
| Connection | `connect`, `disconnect`, `quit`, `on`, `once`, `off` |
| Pub/Sub | `subscribe`, `unsubscribe`, `psubscribe`, `punsubscribe`, `onMessage`, `onPatternMessage` |

`hgetall()` returns a `Map<string, string>`. `sendCommand(["COMMAND", "arg"])` sends a raw command and returns a `Promise<Frame>`. Redis integer replies and integer command arguments use `i64` (RESP integers are signed 64-bit, and millisecond timestamps exceed `i32`); ports, timeouts, database indexes, and `concurrency` use `i32`; flags use `bool`.

## Connection behavior

The client supports `redis://[username[:password]@]host[:port][/database]`. It authenticates and selects the requested database when connecting. The default TCP connection timeout is 10 seconds. Commands submitted while `connect()` is in progress wait until the connection is ready.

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
