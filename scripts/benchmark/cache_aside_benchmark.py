"""
GSS-29 - Independent Cache-Aside benchmark.

Reuse the original Phase 1 workload and gateway artifact.
Compare baseline and Redis Cache-Aside in one Kaggle session.
"""

import argparse
import importlib.util
import json
import os
import statistics
import subprocess
import threading
import time

from contextlib import contextmanager
from pathlib import Path

import psutil


LEVELS = [1, 10, 25, 50, 100]
REPETITIONS = 3
WARMUP = 30
DURATION = 60

REDIS_PORT = 16379

BASELINE_BACKEND_HASH = (
    "76e02feacbcacde12bd8be6ce1b0a4e468"
    "b9c4e316590af19aba393b7097901d"
)

BASELINE_GATEWAY_HASH = (
    "a0a08c09f02aafa10a59410d2b319b00c"
    "aa7adb35dea54c6ec789e139a9fccdf"
)

BASELINE_BENCHMARK_HASH = (
    "6992886d36aff9465e084fd2c350c5c9e"
    "5d9e918120dba388dd3c28f12e499f5"
)


def load_module(path):
    spec = importlib.util.spec_from_file_location(
        "gss_baseline", path
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_json(path, data):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(data, indent=2),
        encoding="utf-8",
    )
    temporary.replace(path)


def read_json(path):
    return json.loads(
        path.read_text(encoding="utf-8-sig")
    )


def redis_cli(*args):
    return subprocess.check_output(
        [
            "redis-cli",
            "-h", "127.0.0.1",
            "-p", str(REDIS_PORT),
            "--raw",
            *args,
        ],
        text=True,
        timeout=5,
    ).strip()


def redis_info():
    result = {}

    for line in redis_cli("INFO").splitlines():
        if ":" in line and not line.startswith("#"):
            key, value = line.split(":", 1)
            result[key] = value.strip()

    return result


@contextmanager
def cache_environment(enabled):
    settings = {
        "CACHE_ENABLED": str(enabled).lower(),
        "REDIS_HOST": "127.0.0.1",
        "REDIS_PORT": str(REDIS_PORT),
    }

    previous = {
        key: os.environ.get(key)
        for key in settings
    }

    os.environ.update(settings)

    try:
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


@contextmanager
def redis_instance(bm, output, label, enabled):

    if not enabled:
        yield None
        return

    if not bm.port_available(REDIS_PORT):
        raise RuntimeError("Benchmark Redis port occupied")

    with (output / f"{label}_redis.log").open("w") as log:

        process = subprocess.Popen(
            [
                "redis-server",
                "--bind", "127.0.0.1",
                "--port", str(REDIS_PORT),
                "--protected-mode", "yes",
                "--daemonize", "no",
                "--maxmemory", "64mb",
                "--maxmemory-policy", "allkeys-lru",
                "--save", "",
                "--appendonly", "no",
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
        )

        try:
            deadline = time.monotonic() + 20

            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError("Redis startup failed")

                try:
                    if redis_cli("PING") == "PONG":
                        break
                except subprocess.SubprocessError:
                    pass

                time.sleep(0.5)
            else:
                raise RuntimeError("Redis readiness timeout")

            if int(redis_cli("DBSIZE")) != 0:
                raise RuntimeError("Redis must start empty")

            yield process

        finally:
            bm.stop_process(process)


def process_cpu(process):
    times = process.cpu_times()
    return times.user + times.system


def rss_sampler(process, stop, values):
    while not stop.is_set():
        try:
            values.append(
                process.memory_info().rss / 1024**2
            )
        except psutil.Error:
            return

        stop.wait(1)


def measure(
    bm, users, vus, repetition, processes,
    redis_process, output, label
):

    print(f"[WARMUP] {label}", flush=True)

    warm_rows, _, _ = bm.run_load(
        users,
        vus,
        WARMUP,
        processes,
        warmup=True,
    )

    if not warm_rows or not all(
        row[3] for row in warm_rows
    ):
        raise RuntimeError(
            f"Warm-up validation failed: {label}"
        )

    redis_before = None
    redis_metrics = None
    worker = None
    stop = threading.Event()
    rss_values = []

    if redis_process is not None:
        process = psutil.Process(redis_process.pid)
        redis_before = redis_info()
        cpu_before = process_cpu(process)
        cpu_started = time.monotonic()

        worker = threading.Thread(
            target=rss_sampler,
            args=(process, stop, rss_values),
            daemon=True,
        )

        worker.start()

    print(f"[MEASURE] {label}", flush=True)

    try:
        rows, elapsed, samples = bm.run_load(
            users,
            vus,
            DURATION,
            processes,
            repetition=repetition,
        )

        if redis_process is not None:
            cpu_after = process_cpu(process)
            cpu_elapsed = time.monotonic() - cpu_started

    finally:
        stop.set()

        if worker is not None:
            worker.join(timeout=5)

    if redis_process is not None:
        redis_after = redis_info()

        def delta(key):
            return (
                int(redis_after[key])
                - int(redis_before[key])
            )

        hits = delta("keyspace_hits")
        misses = delta("keyspace_misses")
        lookups = hits + misses

        redis_metrics = {
            "hits": hits,
            "misses": misses,
            "lookups": lookups,
            "hit_ratio_percent": (
                hits / lookups * 100
                if lookups else None
            ),
            "evicted_keys": delta("evicted_keys"),
            "expired_keys": delta("expired_keys"),
            "keys_at_end": int(redis_cli("DBSIZE")),
            "average_cpu_percent": (
                (cpu_after - cpu_before)
                / cpu_elapsed * 100
            ),
            "average_rss_mb": (
                statistics.mean(rss_values)
                if rss_values else None
            ),
            "peak_sampled_rss_mb": (
                max(rss_values)
                if rss_values else None
            ),
            "used_memory_mb_at_end": (
                int(redis_after["used_memory"])
                / 1024**2
            ),
        }

        if hits <= 0:
            raise RuntimeError(
                f"No Redis cache hits observed: {label}"
            )

    result = bm.save_results(
        output, label, rows, elapsed, samples
    )

    result["redis"] = redis_metrics

    return result


def aggregate(results):
    metrics = [
        "successful_rps",
        "error_rate_percent",
        "mean_ms",
        "p95_ms",
        "p99_ms",
        "average_host_cpu_percent",
        "average_backend_cpu_percent",
        "average_gateway_cpu_percent",
        "average_backend_rss_mb",
        "average_gateway_rss_mb",
        "average_host_memory_used_mb",
    ]

    aggregated = []

    for vus in LEVELS:
        for version in ["baseline", "cache"]:

            runs = [
                row for row in results
                if row["vus"] == vus
                and row["version"] == version
            ]

            if not runs:
                continue

            row = {
                "version": version,
                "vus": vus,
                "runs": len(runs),
                "requests": sum(
                    run["requests"] for run in runs
                ),
                "errors": sum(
                    run["errors"] for run in runs
                ),
            }

            for metric in metrics:
                values = [
                    run[metric] for run in runs
                    if run.get(metric) is not None
                ]

                if values:
                    row[metric] = statistics.mean(values)

            if version == "cache":
                caches = [
                    run["redis"] for run in runs
                ]

                hits = sum(
                    cache["hits"] for cache in caches
                )

                misses = sum(
                    cache["misses"] for cache in caches
                )

                row["redis_hits"] = hits
                row["redis_misses"] = misses

                row["redis_hit_ratio_percent"] = (
                    hits / (hits + misses) * 100
                    if hits + misses else None
                )

                row["redis_average_cpu_percent"] = (
                    statistics.mean(
                        cache["average_cpu_percent"]
                        for cache in caches
                    )
                )

                rss = [
                    cache["average_rss_mb"]
                    for cache in caches
                    if cache["average_rss_mb"] is not None
                ]

                row["redis_average_rss_mb"] = (
                    statistics.mean(rss)
                    if rss else None
                )

                row["redis_evicted_keys"] = sum(
                    cache["evicted_keys"]
                    for cache in caches
                )

            aggregated.append(row)

    return aggregated


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--baseline", type=Path, required=True
    )
    parser.add_argument(
        "--cache", type=Path, required=True
    )
    parser.add_argument(
        "--output", type=Path, required=True
    )

    args = parser.parse_args()

    baseline = args.baseline.resolve()
    cache = args.cache.resolve()
    output = args.output.resolve()

    output.mkdir(parents=True, exist_ok=True)

    bm = load_module(baseline / "benchmark.py")

    baseline_manifest = read_json(
        baseline / "manifest.json"
    )

    cache_manifest = read_json(
        cache / "manifest.json"
    )

    baseline_backend = baseline / "backend.jar"
    gateway = baseline / "gateway.jar"
    cache_backend = cache / "backend.jar"

    for path, expected in [
        (baseline_backend, BASELINE_BACKEND_HASH),
        (gateway, BASELINE_GATEWAY_HASH),
        (
            baseline / "benchmark.py",
            BASELINE_BENCHMARK_HASH,
        ),
        (
            cache_backend,
            cache_manifest["backend_sha256"],
        ),
        (
            Path(__file__),
            cache_manifest["runner_sha256"],
        ),
    ]:
        if bm.sha256(path) != expected:
            raise RuntimeError(
                f"Artifact hash mismatch: {path}"
            )

    versions = {
        "baseline": baseline_backend,
        "cache": cache_backend,
    }

    # The same baseline gateway is used by both variants.
    cache_manifest["gateway_sha256"] = (
        BASELINE_GATEWAY_HASH
    )

    manifests = {
        "baseline": baseline_manifest,
        "cache": cache_manifest,
    }

    environment = {
        "levels": LEVELS,
        "repetitions": REPETITIONS,
        "warmup_seconds": WARMUP,
        "measurement_seconds": DURATION,
        "warmup_read_only": True,
        "shared_gateway": True,
        "gateway_source_commit":
            baseline_manifest["source_commit"],
        "redis_version": subprocess.check_output(
            ["redis-server", "--version"],
            text=True,
        ).strip(),
        "redis_maxmemory_mb": 64,
        "redis_eviction_policy": "allkeys-lru",
        "redis_persistence": False,
        "runner_sha256": bm.sha256(Path(__file__)),
        "versions": {},
    }

    for version, backend in versions.items():
        environment["versions"][version] = (
            bm.collect_environment(
                backend,
                gateway,
                manifests[version],
            )
        )

    evidence = {
        "task": "GSS-29",
        "pattern": "Cache-Aside",
        "completed": False,
        "environment": environment,
        "results": [],
        "aggregated": [],
    }

    result_path = output / "GSS-29.json"

    template = f"gss_bench_{bm.RUN_ID}_seed"

    bm.create_database(template)

    try:
        with cache_environment(False):

            with bm.application(
                baseline_backend,
                gateway,
                template,
                output,
                "seed",
            ):

                users, challenge_date = (
                    bm.seed_database()
                )

        expected_counts = {
            "users": 100,
            "study_groups": 20,
            "group_members": 100,
            "direct_messages": 500,
            "daily_challenges": 1,
        }

        counts = {
            table: int(
                bm.sql(
                    template,
                    f"SELECT COUNT(*) FROM {table};"
                )
            )
            for table in expected_counts
        }

        if counts != expected_counts:
            raise RuntimeError(
                f"Unexpected dataset: {counts}"
            )

        evidence["dataset"] = {
            "counts": counts,
            "challenge_date": str(challenge_date),
            "seed": bm.SEED,
        }

        write_json(result_path, evidence)

        for vus in LEVELS:
            for repetition in range(
                1, REPETITIONS + 1
            ):

                order = (
                    ["baseline", "cache"]
                    if repetition % 2
                    else ["cache", "baseline"]
                )

                for version in order:

                    enabled = version == "cache"

                    label = (
                        f"{version}_vu{vus}"
                        f"_rep{repetition}"
                    )

                    database = (
                        f"gss_bench_{bm.RUN_ID}_{label}"
                    )

                    bm.create_database(
                        database,
                        template=template,
                    )

                    try:

                        with cache_environment(enabled):

                            with redis_instance(
                                bm, output, label, enabled
                            ) as redis_process:

                                with bm.application(
                                    versions[version],
                                    gateway,
                                    database,
                                    output,
                                    label,
                                ) as processes:

                                    result = measure(
                                        bm,
                                        users,
                                        vus,
                                        repetition,
                                        processes,
                                        redis_process,
                                        output,
                                        label,
                                    )

                        result.update({
                            "version": version,
                            "vus": vus,
                            "repetition": repetition,
                            "label": label,
                        })

                        evidence["results"].append(
                            result
                        )

                        evidence["aggregated"] = (
                            aggregate(
                                evidence["results"]
                            )
                        )

                        write_json(
                            result_path, evidence
                        )

                        print(
                            "[RESULT]",
                            json.dumps({
                                "label": label,
                                "rps": result[
                                    "successful_rps"
                                ],
                                "p95_ms": result["p95_ms"],
                                "errors": result["errors"],
                                "redis_hit_ratio": (
                                    result["redis"][
                                        "hit_ratio_percent"
                                    ]
                                    if enabled else None
                                ),
                                "progress": (
                                    f"{len(evidence['results'])}"
                                    "/30"
                                ),
                            }),
                            flush=True,
                        )

                    finally:
                        bm.drop_database(database)

    finally:
        bm.drop_database(template)

    evidence["completed"] = (
        len(evidence["results"])
        == len(LEVELS) * REPETITIONS * 2
    )

    write_json(result_path, evidence)

    print(
        json.dumps(
            evidence["aggregated"],
            indent=2,
        ),
        flush=True,
    )

    print("GSS-29 EVALUATION COMPLETE", flush=True)


if __name__ == "__main__":
    main()
