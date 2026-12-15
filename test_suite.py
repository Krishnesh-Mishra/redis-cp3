#!/usr/bin/env python3
"""redis-cp3 test suite driver.

Flow:
  1. repo root: `cp3 build`         -> .cp3/out/redis.cp3pak
  2. docker: fresh test-redis-cp3 container on port 16379 (waits for PING)
  3. tests/: `cp3 install <pak>`    -> .cp3/packages/redis
  4. tests/: `cp3 run index.cp3`    -> prints CASE lines
  5. verifies the expected CASE lines, tears the container down (try/finally)

Usage:  python test_suite.py
Exit:   0 = all checks pass, 1 = a check is missing/failed, 2 = setup error
"""
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.join(ROOT, "tests")
PAK = os.path.join(ROOT, ".cp3", "out", "redis.cp3pak")
CONTAINER = "test-redis-cp3"
IMAGE = "redis:7-alpine"
PORT = 16379


def log(msg: str) -> None:
    print("==", msg, flush=True)


def fail(msg: str, code: int = 2) -> None:
    print("ERROR:", msg, flush=True)
    sys.exit(code)


def run(cmd: str, cwd: str) -> subprocess.CompletedProcess:
    log(f"cd {cwd} && {cmd}")
    return subprocess.run(cmd, cwd=cwd, shell=True)


def docker_ok() -> bool:
    return subprocess.run(
        'docker info --format "{{.ServerVersion}}"',
        shell=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ).returncode == 0


def ensure_docker() -> None:
    if docker_ok():
        log("docker daemon OK")
        return
    if os.name == "nt":
        desktop = r"C:\Program Files\Docker\Docker\Docker Desktop.exe"
        if os.path.exists(desktop):
            log("docker daemon down, starting Docker Desktop")
            subprocess.Popen([desktop])
            deadline = time.time() + 120
            while time.time() < deadline:
                time.sleep(3)
                if docker_ok():
                    log("docker daemon OK")
                    return
    fail("docker daemon not reachable (is Docker Desktop running?)")


def wait_for_redis() -> None:
    deadline = time.time() + 60
    while time.time() < deadline:
        out = subprocess.run(
            f"docker exec {CONTAINER} redis-cli ping",
            shell=True,
            capture_output=True,
            text=True,
        )
        if out.stdout.strip() == "PONG":
            log("redis is ready")
            return
        time.sleep(1)
    fail("redis did not answer PING within 60s")


# --- expected CASE lines -----------------------------------------------------
# Matched against the concatenated stdout+stderr of `cp3 run index.cp3`.
EXPECTED = [
    "CASE flushdb-pre: OK",
    "CASE ping: hello",
    "CASE echo: roundtrip",
    "CASE set: OK",
    "CASE get: hello cp3",
    "CASE append: 15",
    "CASE get-after-append: hello cp3 world",
    "CASE strlen: 15",
    "CASE set-EX: ex-value",
    "CASE set-NX: created",
    "CASE set-NX-blocked: created",
    "CASE incrby:",
    "CASE incr-by-2:",
    "CASE decrby:",
    "CASE mget: called",
    "CASE getset:",
    "CASE getdel:",
    "CASE exists:",
    "CASE rename:",
    "CASE expire:",
    "CASE persist:",
    "CASE hset:",
    "CASE hget: mira",
    "CASE hmget: called",
    "CASE hlen:",
    "CASE hexists:",
    "CASE hkeys:",
    "CASE hgetall:",
    "CASE hdel:",
    "CASE lpush:",
    "CASE rpush:",
    "CASE llen:",
    "CASE lindex:",
    "CASE lrange:",
    "CASE lpop:",
    "CASE rpop:",
    "CASE sadd:",
    "CASE scard:",
    "CASE sismember:",
    "CASE smembers:",
    "CASE srem:",
    "CASE dbsize:",
    "CASE select: OK",
    "CASE sendCommand-side-effect: marker-1",
    "CASE pubsub-message: hello pubsub",
    "CASE pubsub-pattern: cp3:pubsub:*|cp3:pubsub:pattern|hello pattern",
    "CASE pool-offline-queue: pool-offline",
    "CASE pool-echo-1: pool-one",
    "CASE pool-echo-2: pool-two",
    "CASE pool-echo-3: pool-three",
    "CASE pool-echo-4: pool-four",
    "CASE pool-echo-5: pool-five",
    "CASE pool-quit: OK",
    "CASE main-ping-after-pool: still alive",
    "CASE event-ready: 1 1 true",
    "CASE event-singleflight-ping: singleflight",
    "CASE event-quit-end: 1 0",
    "CASE event-disconnect-end: 1 0",
    "CASE event-error: 2 2 2 true",
    "CASE event-autoconnect: auto-ok true",
    "CASE event-close: true 1 0 false",
    "CASE event-reconnect: pong 2 true",
    "CASE event-close-quit-end: 1 1",
    "CASE pooled-event-ready: 1 1 true pool-event-ok",
    "CASE pooled-event-end: 1",
    "CASE pool-zero-default: zero pool",
    "CASE flushdb: OK",
    "CASE flushall: OK",
    "CASE quit: ok",
    "ALL CASES DONE",
]


def main() -> int:
    ensure_docker()

    # stale container cleanup + fresh start
    subprocess.run(f"docker rm -f {CONTAINER}", shell=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # 1. build the pak from the repo root
    if run("cp3 build", ROOT).returncode != 0:
        fail("cp3 build failed")
    if not os.path.exists(PAK):
        fail(f"missing artifact {PAK}")

    # 2. start redis
    log(f"starting container {CONTAINER} on port {PORT}")
    if run(f"docker run -d --name {CONTAINER} -p {PORT}:6379 {IMAGE}", ROOT).returncode != 0:
        fail("docker run failed (port in use?)")

    try:
        wait_for_redis()

        # 3. install the pak into tests/
        stale = os.path.join(TESTS, ".cp3", "packages")
        if os.path.isdir(stale):
            shutil.rmtree(stale, ignore_errors=True)
        try:
            os.remove(os.path.join(TESTS, ".cp3", "lock.json"))
        except OSError:
            pass
        if run(f'cp3 install "{PAK}"', TESTS).returncode != 0:
            fail("cp3 install of redis.cp3pak failed")

        # 4. run the suite
        log("running tests/index.cp3")
        proc = subprocess.run(
            "cp3 run index.cp3",
            cwd=TESTS,
            shell=True,
            capture_output=True,
            text=True,
            timeout=180,
        )
        output = (proc.stdout or "") + "\n" + (proc.stderr or "")
        print(output, flush=True)

        missing = [line for line in EXPECTED if line not in output]
        for line in missing:
            print(f"FAIL: missing output line: {line}", flush=True)
        if missing:
            log(f"{len(missing)} check(s) missing")
            return 1

        log(f"all {len(EXPECTED)} checks passed")
        return 0
    finally:
        log(f"removing container {CONTAINER}")
        subprocess.run(f"docker rm -f {CONTAINER}", shell=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    sys.exit(main())



