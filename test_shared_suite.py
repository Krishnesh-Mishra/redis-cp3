#!/usr/bin/env python3
"""redis-cp3 SHARED-client test suite driver.

Mirrors test_suite.py, but for the shared:{true} harness under tests/shared/:
  1. repo root: `cp3 build`         -> .cp3/out/redis.cp3pak
  2. docker: fresh test-redis-cp3-shared container on port 16380 (own
     container only; the suite's container handling is unchanged)
  3. tests/shared/: `cp3 install <pak>` -> .cp3/packages/redis
  4. tests/shared/: `cp3 run index.cp3` -> prints CASE lines; the program
     spawns 20 file-form Workers and measures server-side connection counts
     (INFO clients delta) while every worker holds a shared wrapper
  5. verifies the expected CASE lines, tears the container down (try/finally)

Requires a CP3 compiler/runtime with SharedResource support (std/concurrency)
for the package build in step 1.

Usage:  python test_shared_suite.py
Exit:   0 = all checks pass, 1 = a check is missing/failed, 2 = setup error
"""
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.join(ROOT, "tests", "shared")
PAK = os.path.join(ROOT, ".cp3", "out", "redis.cp3pak")
CONTAINER = "test-redis-cp3-shared"
IMAGE = "redis:7-alpine"
PORT = 16380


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
    "CASE shared-local-ready: 1 true a-ok",
    "CASE shared-subscribe-rejected: true",
    "CASE shared-psubscribe-rejected: true",
    "CASE shared-second-wrapper: b-ok",
    "CASE shared-quit-releases-one: 1 false b-still-ok",
    "CASE shared-released-wrapper-rejects: true",
    "CASE shared-local-end-both: 1 1",
    "CASE shared-key-db0-fold-connections: 2",
    "CASE shared-key-all-released: 0",
    "CASE shared-key-db1-separate-connections: 4",
    "CASE shared-key-db1-released: 0",
    "CASE shared-dead-rejected: true 1 false",
    "CASE shared-dead-retry-same-wrapper: pong 1 true",
    "CASE shared-dead-fresh-rejected: true",
    "CASE shared-workers-start: 20 0",
    "CASE shared-workers-counter: 500",
    "CASE shared-workers-connections: 4",
    "CASE shared-worker-release-one: 1",
    "CASE shared-workers-others-ok: 3",
    "CASE shared-workers-still-four: 4",
    "CASE shared-workers-all-released: 0",
    "CASE shared-false-separate-pools: 6",
    "CASE shared-false-all-released: 0",
    "ALL SHARED CASES DONE",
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

        # 3. install the pak into tests/shared/
        stale = os.path.join(TESTS, ".cp3", "packages")
        if os.path.isdir(stale):
            shutil.rmtree(stale, ignore_errors=True)
        try:
            os.remove(os.path.join(TESTS, ".cp3", "lock.json"))
        except OSError:
            pass
        if run(f'cp3 install "{PAK}"', TESTS).returncode != 0:
            fail("cp3 install of redis.cp3pak failed")

        # 4. run the shared suite
        log("running tests/shared/index.cp3")
        proc = subprocess.run(
            "cp3 run index.cp3",
            cwd=TESTS,
            shell=True,
            capture_output=True,
            text=True,
            timeout=300,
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
