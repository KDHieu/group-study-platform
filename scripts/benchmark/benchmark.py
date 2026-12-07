import argparse
import csv
import hashlib
import json
import math
import os
import platform
import random
import socket
import statistics
import subprocess
import threading
import time
import uuid

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import psutil
import requests


BASE_URL = "http://127.0.0.1:8080"
PASSWORD = "BenchmarkUser123!"
JWT_SECRET = "gss-benchmark-only-fixed-secret-2026"
USER_COUNT = 100
GROUP_COUNT = 20
SEED = 314159

WEIGHTS = {
    "group_discovery": 20,
    "user_search": 15,
    "my_groups": 10,
    "friends": 10,
    "message_history": 15,
    "send_message": 10,
    "daily_challenge": 10,
    "profile": 10,
}

PG_ENV = {
    **os.environ,
    "PGHOST": "127.0.0.1",
    "PGPORT": "5432",
    "PGUSER": "postgres",
    "PGPASSWORD": "postgres",
}

RUN_ID = uuid.uuid4().hex[:10]


def command(args):
    return subprocess.check_output(
        args,
        env=PG_ENV,
        text=True,
        stderr=subprocess.STDOUT,
    ).strip()


def sql(database, statement):
    return command([
        "psql", "-X", "-v", "ON_ERROR_STOP=1",
        "-d", database, "-tAc", statement,
    ])


def create_database(name, template=None):
    args = ["createdb", name]

    if template:
        args.extend(["--template", template])

    command(args)


def drop_database(name):
    if not name.startswith(f"gss_bench_{RUN_ID}_"):
        raise RuntimeError("Unsafe database name")

    command(["dropdb", "--if-exists", "--force", name])


def sha256(path):
    digest = hashlib.sha256()

    with open(path, "rb") as file:
        for chunk in iter(lambda: file.read(1048576), b""):
            digest.update(chunk)

    return digest.hexdigest()


def new_session():
    session = requests.Session()
    session.trust_env = False
    return session


def api(session, method, path, expected=200,
        token=None, payload=None, params=None):

    headers = {}

    if token:
        headers["Authorization"] = f"Bearer {token}"

    response = session.request(
        method,
        BASE_URL + path,
        headers=headers,
        json=payload,
        params=params,
        timeout=15,
    )

    if response.status_code != expected:
        raise RuntimeError(
            f"{method} {path}: "
            f"expected {expected}, got {response.status_code}"
        )

    return response.json() if response.content else None


def port_available(port):
    with socket.socket() as sock:
        return sock.connect_ex(("127.0.0.1", port)) != 0


def stop_process(process):
    if process and process.poll() is None:
        process.terminate()

        try:
            process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


@contextmanager
def application(backend, gateway, database, output, label):

    if not port_available(8080) or not port_available(8081):
        raise RuntimeError("Port 8080 or 8081 is already occupied")

    common = {
        **os.environ,
        "TZ": "Asia/Ho_Chi_Minh",
        "LOGGING_LEVEL_ROOT": "WARN",
        "LOGGING_LEVEL_COM_GROUPLEARNING_BACKEND": "WARN",
    }

    backend_env = {
        **common,
        "DB_URL": (
            "jdbc:postgresql://127.0.0.1:5432/" + database
        ),
        "DB_USERNAME": "postgres",
        "DB_PASSWORD": "postgres",
        "SERVER_PORT": "8081",
        "SERVER_ADDRESS": "127.0.0.1",
        "SPRING_PROFILES_ACTIVE": "local",
        "SPRING_JPA_SHOW_SQL": "false",
        "JWT_SECRET": JWT_SECRET,
        "JWT_ACCESS_TOKEN_EXPIRATION_SECONDS": "28800",
    }

    gateway_env = {
        **common,
        "SERVER_PORT": "8080",
        "SERVER_ADDRESS": "127.0.0.1",
        "BACKEND_URL": "http://127.0.0.1:8081",
        "BACKEND_WS_URL": "ws://127.0.0.1:8081",
    }

    backend_log = open(
        output / f"{label}_backend.log", "w"
    )
    gateway_log = open(
        output / f"{label}_gateway.log", "w"
    )

    backend_process = None
    gateway_process = None

    try:
        backend_process = subprocess.Popen(
            [
                "java",
                "-Xms256m",
                "-Xmx512m",
                "-XX:ActiveProcessorCount=2",
                "-Duser.timezone=Asia/Ho_Chi_Minh",
                "-jar", str(backend),
            ],
            env=backend_env,
            stdout=backend_log,
            stderr=subprocess.STDOUT,
        )

        gateway_process = subprocess.Popen(
            [
                "java",
                "-Xms128m",
                "-Xmx256m",
                "-XX:ActiveProcessorCount=2",
                "-Duser.timezone=Asia/Ho_Chi_Minh",
                "-jar", str(gateway),
            ],
            env=gateway_env,
            stdout=gateway_log,
            stderr=subprocess.STDOUT,
        )

        deadline = time.monotonic() + 120

        with new_session() as session:
            while time.monotonic() < deadline:

                if backend_process.poll() is not None:
                    raise RuntimeError("Backend startup failed")

                if gateway_process.poll() is not None:
                    raise RuntimeError("Gateway startup failed")

                try:
                    response = session.get(
                        BASE_URL + "/api/auth/me",
                        timeout=2,
                    )

                    if response.status_code == 401:
                        break

                except requests.RequestException:
                    pass

                time.sleep(1)

            else:
                raise RuntimeError("Application readiness timeout")

        print(f"[READY] {label}", flush=True)

        yield backend_process, gateway_process

    finally:
        stop_process(gateway_process)
        stop_process(backend_process)
        backend_log.close()
        gateway_log.close()


def seed_database():

    users = []
    groups = []

    with new_session() as session:

        print("[SEED] Creating 100 users", flush=True)

        for index in range(USER_COUNT):
            username = f"bench_user_{index:03d}"
            email = f"{username}@example.com"

            user = api(
                session, "POST", "/api/auth/register",
                expected=201,
                payload={
                    "username": username,
                    "email": email,
                    "password": PASSWORD,
                },
            )

            login = api(
                session, "POST", "/api/auth/login",
                payload={
                    "email": email,
                    "password": PASSWORD,
                },
            )

            users.append({
                "id": user["id"],
                "username": username,
                "token": login["accessToken"],
            })

        print("[SEED] Creating 20 groups", flush=True)

        for index in range(GROUP_COUNT):

            group = api(
                session, "POST", "/api/groups",
                expected=201,
                token=users[index]["token"],
                payload={
                    "name": f"Bench Group {index:02d}",
                    "description": "Fixed benchmark dataset",
                    "visibility": "PUBLIC",
                },
            )

            groups.append(group["id"])

        for index in range(GROUP_COUNT, USER_COUNT):

            api(
                session, "POST",
                f"/api/groups/{groups[index % GROUP_COUNT]}/join",
                expected=204,
                token=users[index]["token"],
            )

        print("[SEED] Creating 50 friendships", flush=True)

        for index in range(0, USER_COUNT, 2):

            sender = users[index]
            receiver = users[index + 1]

            friend_request = api(
                session, "POST",
                f"/api/friends/requests/{receiver['id']}",
                expected=201,
                token=sender["token"],
            )

            api(
                session, "POST",
                f"/api/friends/requests/{friend_request['id']}/accept",
                token=receiver["token"],
            )

        print("[SEED] Creating 500 direct messages", flush=True)

        for index in range(0, USER_COUNT, 2):

            for message_index in range(10):

                sender = users[index + message_index % 2]
                receiver = users[index + (message_index + 1) % 2]

                api(
                    session, "POST",
                    f"/api/messages/{receiver['id']}",
                    expected=201,
                    token=sender["token"],
                    payload={
                        "content": (
                            f"Seed message {index}-{message_index}"
                        ),
                    },
                )

        challenge = api(
            session, "GET", "/api/challenges/today",
            token=users[0]["token"],
        )

    print("[SEED] Completed", flush=True)

    return users, challenge["challengeDate"]


def workload(session, operation, user, peer, sequence):

    method = "GET"
    expected = 200
    payload = None
    params = None

    if operation == "group_discovery":
        path = "/api/groups"
        params = {"search": "Bench Group", "page": 0, "size": 10}

    elif operation == "user_search":
        path = "/api/users/search"
        params = {"query": "bench_user_0", "page": 0, "size": 10}

    elif operation == "my_groups":
        path = "/api/groups/mine"

    elif operation == "friends":
        path = "/api/friends"

    elif operation == "message_history":
        path = f"/api/messages/{peer['id']}"
        params = {"page": 0, "size": 30}

    elif operation == "send_message":
        method = "POST"
        expected = 201
        path = f"/api/messages/{peer['id']}"
        payload = {"content": f"Benchmark message {sequence}"}

    elif operation == "daily_challenge":
        path = "/api/challenges/today"

    else:
        path = "/api/users/me/profile"

    started = time.perf_counter()

    status = 0
    valid = False

    try:
        response = session.request(
            method,
            BASE_URL + path,
            headers={
                "Authorization": f"Bearer {user['token']}"
            },
            params=params,
            json=payload,
            timeout=15,
        )

        status = response.status_code

        if status == expected:
            body = response.json()

            if operation == "profile":
                valid = body["id"] == user["id"]

            elif operation == "send_message":
                valid = (
                    body["senderId"] == user["id"]
                    and body["receiverId"] == peer["id"]
                    and body["content"] == payload["content"]
                )

            elif operation == "daily_challenge":
                valid = (
                    bool(body["id"])
                    and len(body["options"]) == 4
                )

            elif operation == "friends":
                valid = isinstance(body, list) and any(
                    item["friend"]["id"] == peer["id"]
                    for item in body
                )

            else:
                valid = (
                    isinstance(body, dict)
                    and isinstance(body.get("content"), list)
                    and len(body["content"]) > 0
                )

    except (
        requests.RequestException,
        ValueError,
        TypeError,
        KeyError,
    ):
        valid = False

    latency_ms = (
        time.perf_counter() - started
    ) * 1000

    return operation, status, latency_ms, valid


def resource_sampler(processes, stop, samples):

    backend = psutil.Process(processes[0].pid)
    gateway = psutil.Process(processes[1].pid)

    backend.cpu_percent(None)
    gateway.cpu_percent(None)
    psutil.cpu_percent(None)

    while not stop.wait(1):

        try:
            samples.append({
                "host_cpu_percent": psutil.cpu_percent(None),
                "backend_cpu_percent": backend.cpu_percent(None),
                "gateway_cpu_percent": gateway.cpu_percent(None),
                "backend_rss_mb": (
                    backend.memory_info().rss / 1048576
                ),
                "gateway_rss_mb": (
                    gateway.memory_info().rss / 1048576
                ),
                "host_memory_used_mb": (
                    psutil.virtual_memory().used / 1048576
                ),
            })

        except psutil.Error:
            break


def run_load(users, vus, duration, processes,
             warmup=False, repetition=1):

    operations = []

    for name, weight in WEIGHTS.items():

        if warmup and name == "send_message":
            continue

        operations.extend([name] * weight)

    clock = {}

    def release():
        clock["start"] = time.perf_counter()

    barrier = threading.Barrier(vus + 1, action=release)

    def worker(index):

        rng = random.Random(SEED + index)
        schedule = operations.copy()
        rng.shuffle(schedule)

        user = users[index]
        peer = users[index ^ 1]

        rows = []
        sequence = 0

        with new_session() as session:

            barrier.wait()

            deadline = clock["start"] + duration

            while time.perf_counter() < deadline:

                operation = schedule[
                    sequence % len(schedule)
                ]

                result = workload(
                    session,
                    operation,
                    user,
                    peer,
                    f"{repetition}-{index}-{sequence}",
                )

                rows.append(result)

                sequence += 1

        return rows

    stop = threading.Event()
    samples = []

    monitor = threading.Thread(
        target=resource_sampler,
        args=(processes, stop, samples),
        daemon=True,
    )

    if not warmup:
        monitor.start()

    try:
        with ThreadPoolExecutor(max_workers=vus) as executor:

            futures = [
                executor.submit(worker, index)
                for index in range(vus)
            ]

            barrier.wait()

            rows = []

            for future in futures:
                rows.extend(future.result())

        elapsed = time.perf_counter() - clock["start"]

    finally:
        stop.set()

        if monitor.is_alive():
            monitor.join()

    return rows, elapsed, samples


def percentile(values, percentile_value):

    if not values:
        return None

    ordered = sorted(values)

    index = max(
        0,
        math.ceil(
            len(ordered) * percentile_value / 100
        ) - 1,
    )

    return ordered[index]


def summarize(rows, elapsed):

    successful = [
        row[2] for row in rows if row[3]
    ]

    errors = len(rows) - len(successful)

    return {
        "requests": len(rows),
        "successful": len(successful),
        "errors": errors,
        "duration_seconds": round(elapsed, 3),
        "throughput_rps": (
            round(len(rows) / elapsed, 3)
        ),
        "successful_rps": (
            round(len(successful) / elapsed, 3)
        ),
        "error_rate_percent": (
            round(errors * 100 / len(rows), 4)
            if rows else 100
        ),
        "mean_ms": (
            round(statistics.mean(successful), 3)
            if successful else None
        ),
        "p95_ms": percentile(successful, 95),
        "p99_ms": percentile(successful, 99),
        "status_distribution": dict(
            Counter(row[1] for row in rows)
        ),
    }


def save_results(output, label, rows, elapsed, samples):

    with open(
        output / f"{label}_requests.csv",
        "w",
        newline="",
    ) as file:

        writer = csv.writer(file)
        writer.writerow([
            "operation", "status", "latency_ms", "valid"
        ])
        writer.writerows(rows)

    with open(
        output / f"{label}_resources.json", "w"
    ) as file:

        json.dump(samples, file, indent=2)

    result = summarize(rows, elapsed)

    result["operations"] = {
        operation: summarize(
            [
                row for row in rows
                if row[0] == operation
            ],
            elapsed,
        )
        for operation in WEIGHTS
    }

    if samples:
        for key in samples[0]:

            values = [sample[key] for sample in samples]

            result[f"average_{key}"] = statistics.mean(values)
            result[f"peak_{key}"] = max(values)

    return result


def collect_environment(backend, gateway, manifest):

    java_version = subprocess.run(
        ["java", "-version"],
        capture_output=True,
        text=True,
        check=True,
    )

    postgres_version = sql("postgres", "SELECT version();")

    if "PostgreSQL 16." not in postgres_version:
        raise RuntimeError(
            "Benchmark requires PostgreSQL 16"
        )

    cpu = Path("/proc/cpuinfo").read_text()

    cpu_model = next(
        (
            line.split(":", 1)[1].strip()
            for line in cpu.splitlines()
            if line.startswith("model name")
        ),
        "unknown",
    )

    cgroup = {}

    for name in [
        "cpu.max",
        "memory.max",
        "cpuset.cpus.effective",
    ]:

        path = Path("/sys/fs/cgroup") / name

        if path.exists():
            cgroup[name] = path.read_text().strip()

    actual_hashes = {
        "backend_sha256": sha256(backend),
        "gateway_sha256": sha256(gateway),
    }

    for key, value in actual_hashes.items():
        if manifest.get(key) != value:
            raise RuntimeError(f"Artifact hash mismatch: {key}")

    return {
        "run_id": RUN_ID,
        "source_commit": manifest["source_commit"],
        **actual_hashes,
        "benchmark_sha256": sha256(Path(__file__)),
        "cpu_model": cpu_model,
        "logical_cpus": os.cpu_count(),
        "cpu_affinity": sorted(os.sched_getaffinity(0)),
        "ram_bytes": psutil.virtual_memory().total,
        "platform": platform.platform(),
        "cgroup": cgroup,
        "java": java_version.stderr.strip(),
        "postgres": postgres_version,
        "postgres_settings": sql(
            "postgres",
            """
            SELECT name || '=' || setting || COALESCE(unit, '')
            FROM pg_settings
            WHERE name IN (
                'shared_buffers', 'max_connections',
                'work_mem', 'effective_cache_size',
                'synchronous_commit'
            )
            ORDER BY name;
            """,
        ),
        "requests_version": requests.__version__,
        "psutil_version": psutil.__version__,
        "workload": WEIGHTS,
        "seed": SEED,
        "backend_heap": "256m-512m",
        "gateway_heap": "128m-256m",
        "jvm_active_processors": 2,
        "sql_logging": False,
    }


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument("--backend", required=True, type=Path)
    parser.add_argument("--gateway", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--pilot", action="store_true")

    args = parser.parse_args()

    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)

    manifest = json.loads(
        args.manifest.read_text(encoding="utf-8-sig")
    )

    backend = args.backend.resolve()
    gateway = args.gateway.resolve()

    environment = collect_environment(
        backend, gateway, manifest
    )

    levels = [1, 10] if args.pilot else [1, 10, 25, 50, 100]
    repetitions = 1 if args.pilot else 3
    warmup = 5 if args.pilot else 30
    duration = 10 if args.pilot else 60

    environment.update({
        "pilot": args.pilot,
        "levels": levels,
        "repetitions": repetitions,
        "warmup_seconds": warmup,
        "measurement_seconds": duration,
        "warmup_read_only": True,
    })

    template = f"gss_bench_{RUN_ID}_seed"

    create_database(template)

    results = []

    try:
        with application(
            backend, gateway, template, output, "seed"
        ):

            users, challenge_date = seed_database()

        counts = {}

        for table in [
            "users", "study_groups", "group_members",
            "direct_messages", "daily_challenges",
        ]:

            counts[table] = int(
                sql(template, f"SELECT COUNT(*) FROM {table};")
            )

        expected_counts = {
            "users": 100,
            "study_groups": 20,
            "group_members": 100,
            "direct_messages": 500,
            "daily_challenges": 1,
        }

        if counts != expected_counts:
            raise RuntimeError(f"Unexpected seed counts: {counts}")

        environment["dataset_counts"] = counts
        environment["challenge_date"] = challenge_date

        (output / "environment.json").write_text(
            json.dumps(environment, indent=2)
        )

        print("[ENVIRONMENT]", json.dumps(environment, indent=2))

        for vus in levels:

            for repetition in range(1, repetitions + 1):

                label = f"vu{vus}_rep{repetition}"
                database = f"gss_bench_{RUN_ID}_{label}"

                create_database(database, template)

                try:
                    with application(
                        backend, gateway, database,
                        output, label,
                    ) as processes:

                        print(f"[WARMUP] {label}", flush=True)

                        warm_rows, _, _ = run_load(
                            users,
                            vus,
                            warmup,
                            processes,
                            warmup=True,
                        )

                        if not warm_rows or not all(
                            row[3] for row in warm_rows
                        ):
                            raise RuntimeError(
                                f"Warm-up validation failed: {label}"
                            )

                        print(f"[MEASURE] {label}", flush=True)

                        rows, elapsed, samples = run_load(
                            users,
                            vus,
                            duration,
                            processes,
                            repetition=repetition,
                        )

                        result = save_results(
                            output, label, rows, elapsed, samples
                        )

                    result.update({
                        "vus": vus,
                        "repetition": repetition,
                        "label": label,
                    })

                    results.append(result)

                    (output / "results.json").write_text(
                        json.dumps(results, indent=2)
                    )

                    print(
                        "[RESULT]",
                        json.dumps({
                            key: result[key]
                            for key in [
                                "label", "requests",
                                "throughput_rps",
                                "p95_ms", "p99_ms",
                                "error_rate_percent",
                            ]
                        }),
                        flush=True,
                    )

                finally:
                    drop_database(database)

    finally:
        drop_database(template)

    print("BENCHMARK COMPLETED")
    print("Results:", output)


if __name__ == "__main__":
    main()
