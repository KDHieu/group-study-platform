import argparse
import csv
import gzip
import importlib.util
import json
import os
import socket
import statistics
import subprocess
import threading
import time

from contextlib import contextmanager
from pathlib import Path


BASELINE_COMMIT = (
    "852aa6e05965787a4a9bf0bd926771f13ee85231"
)

PHASE2_COMMIT = (
    "0f0ba29922e3b34ff2c22fdb521b1661712948d9"
)

BASELINE_HASHES = {
    "backend.jar":
        "76e02feacbcacde12bd8be6ce1b0a4e468b9c4e316590af19aba393b7097901d",

    "gateway.jar":
        "a0a08c09f02aafa10a59410d2b319b00caa7adb35dea54c6ec789e139a9fccdf",

    "benchmark.py":
        "6992886d36aff9465e084fd2c350c5c9e5d9e918120dba388dd3c28f12e499f5",
}

LEVELS = (1, 10, 100)

REPETITIONS = 3

WARMUP_SECONDS = 10

MEASUREMENT_SECONDS = 20

VERSIONS = ("baseline", "phase2")


def load_module(path):

    spec = importlib.util.spec_from_file_location(
        "frozen_benchmark",
        path,
    )

    module = importlib.util.module_from_spec(spec)

    spec.loader.exec_module(module)

    return module


def read_json(path):

    return json.loads(
        path.read_text(encoding="utf-8-sig")
    )


def save_json(path, data):

    temporary = path.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(data, indent=2),
        encoding="utf-8",
    )

    temporary.replace(path)


def redis_command(port, *arguments):

    return subprocess.check_output(
        [
            "redis-cli",
            "-h", "127.0.0.1",
            "-p", str(port),
            *arguments,
        ],
        text=True,
        stderr=subprocess.STDOUT,
    ).strip()


@contextmanager
def redis_services(output):

    processes = []

    logs = []

    ports = {}

    try:

        for name, memory, policy in (
            ("cache", "64mb", "allkeys-lru"),

            ("rate_limit", "32mb", "noeviction"),
        ):

            with socket.socket() as sock:

                sock.bind(("127.0.0.1", 0))

                port = sock.getsockname()[1]

            log = open(
                output / f"redis_{name}.log",
                "w",
            )

            logs.append(log)

            process = subprocess.Popen(
                [
                    "redis-server",
                    "--bind", "127.0.0.1",
                    "--port", str(port),
                    "--save", "",
                    "--appendonly", "no",
                    "--maxmemory", memory,
                    "--maxmemory-policy", policy,
                    "--daemonize", "no",
                ],
                stdout=log,
                stderr=subprocess.STDOUT,
            )

            processes.append(process)

            deadline = time.monotonic() + 15

            while time.monotonic() < deadline:

                if process.poll() is not None:

                    raise RuntimeError(
                        f"Redis {name} startup failed"
                    )

                try:

                    if redis_command(port, "PING") == "PONG":
                        break

                except subprocess.CalledProcessError:
                    pass

                time.sleep(0.2)

            else:

                raise RuntimeError(
                    f"Redis {name} readiness timeout"
                )

            ports[name] = port

        print(
            "[REDIS READY]",
            ports,
            flush=True,
        )

        yield ports

    finally:

        for process in processes:

            if process.poll() is None:

                process.terminate()

                try:

                    process.wait(timeout=5)

                except subprocess.TimeoutExpired:

                    process.kill()

                    process.wait()

        for log in logs:
            log.close()


@contextmanager
def application_environment(
    bm,
    version,
    ports,
):

    enabled = version == "phase2"

    settings = {

        "JWT_SECRET": bm.JWT_SECRET,

        "CACHE_ENABLED": str(enabled).lower(),

        "REDIS_HOST": "127.0.0.1",

        "REDIS_PORT": str(ports["cache"]),

        "RATE_LIMIT_REDIS_HOST": "127.0.0.1",

        "RATE_LIMIT_REDIS_PORT":
            str(ports["rate_limit"]),

        "THROTTLING_ENABLED":
            str(enabled).lower(),

        "THROTTLING_GLOBAL_RATE": "300",

        "THROTTLING_GLOBAL_BURST": "100",

        "THROTTLING_USER_RATE": "10",

        "THROTTLING_USER_BURST": "20",

        "THROTTLING_ANONYMOUS_RATE": "5",

        "THROTTLING_ANONYMOUS_BURST": "10",

        "THROTTLING_LOGIN_RATE": "2",

        "THROTTLING_LOGIN_BURST": "5",

        "THROTTLING_REGISTER_RATE": "1",

        "THROTTLING_REGISTER_BURST": "3",

        "THROTTLING_REDIS_TIMEOUT_MS": "500",

        "APP_RESILIENCE_CIRCUIT_BREAKER_ENABLED":
            str(enabled).lower(),

        "APP_BULKHEAD_ENABLED":
            str(enabled).lower(),

        "MINIO_ENDPOINT":
            "http://127.0.0.1:9000",

        "MINIO_PUBLIC_ENDPOINT":
            "http://127.0.0.1:9000",

        "MINIO_ACCESS_KEY": "minioadmin",

        "MINIO_SECRET_KEY": "minioadmin",

        "MINIO_BUCKET":
            f"gss-integrated-{bm.RUN_ID}",

        "LIVEKIT_INTERNAL_URL":
            "http://127.0.0.1:7880",

        "LIVEKIT_PUBLIC_URL":
            "ws://127.0.0.1:7880",

        "LIVEKIT_API_KEY": "devkey",

        "LIVEKIT_API_SECRET": "secret",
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


def capture_load(
    bm,
    version,
    users,
    vus,
    duration,
    processes,
    warmup,
    repetition,
):

    original_session = bm.new_session

    lock = threading.Lock()

    observed = {
        "http_429": 0,
        "valid_retry_after": 0,
    }

    def response_hook(response, *args, **kwargs):

        if response.status_code != 429:
            return

        retry_after = response.headers.get(
            "Retry-After",
            "",
        )

        valid = (
            retry_after.isdigit()
            and int(retry_after) > 0
        )

        with lock:

            observed["http_429"] += 1

            if valid:

                observed["valid_retry_after"] += 1

    def instrumented_session():

        session = original_session()

        session.hooks["response"].append(
            response_hook
        )

        return session

    bm.new_session = instrumented_session

    try:

        rows, elapsed, samples = bm.run_load(
            users,
            vus,
            duration,
            processes,
            warmup=warmup,
            repetition=repetition,
        )

    finally:

        bm.new_session = original_session

    http_429 = sum(
        row[1] == 429 for row in rows
    )

    if http_429 != observed["http_429"]:

        raise RuntimeError(
            "HTTP 429 observation mismatch"
        )

    rejected = (

        observed["valid_retry_after"]

        if version == "phase2"

        else 0
    )

    summary = bm.summarize(
        rows,
        elapsed,
    )

    unexpected = (
        summary["errors"] - rejected
    )

    summary.update({

        "attempted_rps":
            summary["throughput_rps"],

        "throttled_requests":
            rejected,

        "http_429":
            http_429,

        "http_429_valid_retry_after":
            observed["valid_retry_after"],

        "unexpected_errors":
            unexpected,

        "unexpected_error_rate_percent":
            round(
                unexpected * 100 / len(rows),
                6,
            ) if rows else 100,

        "throttled_rps":
            round(rejected / elapsed, 6),
    })

    return rows, elapsed, samples, summary


def resource_summary(samples):

    if not samples:

        return {}

    return {

        key: {

            "mean": statistics.mean(
                sample[key] for sample in samples
            ),

            "peak": max(
                sample[key] for sample in samples
            ),
        }

        for key in samples[0]
    }


def aggregate(bm, results, all_rows):

    aggregated = []

    for version in VERSIONS:

        for vus in LEVELS:

            selected = [
                result
                for result in results
                if result["version"] == version
                and result["vus"] == vus
            ]

            if not selected:
                continue

            rows = all_rows[(version, vus)]

            elapsed = sum(
                result["summary"]["duration_seconds"]
                for result in selected
            )

            summary = bm.summarize(
                rows,
                elapsed,
            )

            rejected = sum(
                result["summary"]["throttled_requests"]
                for result in selected
            )

            unexpected = summary["errors"] - rejected

            summary.update({

                "attempted_rps":
                    summary["throughput_rps"],

                "throttled_requests":
                    rejected,

                "throttled_rps":
                    round(rejected / elapsed, 6),

                "unexpected_errors":
                    unexpected,

                "unexpected_error_rate_percent":
                    round(
                        unexpected * 100 / len(rows),
                        6,
                    ) if rows else 100,
            })

            samples = [
                sample
                for result in selected
                for sample in result["resource_samples"]
            ]

            aggregated.append({

                "version": version,

                "vus": vus,

                "repetitions": len(selected),

                "summary": summary,

                "operations": {

                    operation: bm.summarize(
                        [
                            row for row in rows
                            if row[0] == operation
                        ],
                        elapsed,
                    )

                    for operation in bm.WEIGHTS
                },

                "resource_summary":
                    resource_summary(samples),
            })

    return aggregated


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--baseline",
        required=True,
        type=Path,
    )

    parser.add_argument(
        "--phase2",
        required=True,
        type=Path,
    )

    parser.add_argument(
        "--output",
        required=True,
        type=Path,
    )

    args = parser.parse_args()

    baseline = args.baseline.resolve()

    phase2 = args.phase2.resolve()

    output = args.output.resolve()

    output.mkdir(
        parents=True,
        exist_ok=True,
    )

    result_path = output / "integrated_results.json"

    raw_path = output / "integrated_requests.csv.gz"

    if result_path.exists() or raw_path.exists():

        raise RuntimeError("Output already exists")

    bm = load_module(
        baseline / "benchmark.py"
    )

    artifacts = {
        "baseline": baseline,
        "phase2": phase2,
    }

    manifests = {
        version: read_json(
            artifacts[version] / "manifest.json"
        )
        for version in VERSIONS
    }

    assert (
        manifests["baseline"]["source_commit"]
        == BASELINE_COMMIT
    )

    assert (
        manifests["phase2"]["source_commit"]
        == PHASE2_COMMIT
    )

    for name, expected in BASELINE_HASHES.items():

        assert (
            bm.sha256(baseline / name) == expected
        ), name

    assert (

        bm.sha256(Path(__file__))

        == manifests["phase2"]["runner_sha256"]
    )

    environment = {

        "pilot": False,

        "levels": LEVELS,

        "repetitions": REPETITIONS,

        "warmup_seconds": WARMUP_SECONDS,

        "measurement_seconds":
            MEASUREMENT_SECONDS,

        "warmup_read_only": True,

        "runner_commit":
            manifests["phase2"]["runner_commit"],

        "runner_sha256":
            bm.sha256(Path(__file__)),

        "redis_version":
            subprocess.check_output(
                ["redis-server", "--version"],
                text=True,
            ).strip(),

        "rate_limits": {

            "global_rate": 300,

            "global_burst": 100,

            "user_rate": 10,

            "user_burst": 20,
        },

        "measurement_scope":

            "Original Phase 1 business workload. "
            "No injected dependency outage or direct media transfer.",

        "versions": {},
    }

    for version in VERSIONS:

        folder = artifacts[version]

        environment["versions"][version] = (
            bm.collect_environment(
                folder / "backend.jar",
                folder / "gateway.jar",
                manifests[version],
            )
        )

    print(
        "[PASS] Artifact hashes verified",
        flush=True,
    )

    expected_runs = (
        len(VERSIONS)
        * len(LEVELS)
        * REPETITIONS
    )

    evidence = {

        "task": "Phase 2 Integrated Benchmark",

        "completed": False,

        "expected_runs": expected_runs,

        "environment": environment,

        "results": [],

        "aggregated": [],
    }

    all_rows = {}

    save_json(result_path, evidence)

    template = (
        f"gss_bench_{bm.RUN_ID}_seed"
    )

    with redis_services(output) as ports:

        bm.create_database(template)

        try:

            # Seed only once using the frozen baseline.
            # Both versions receive clones of the same DB.
            with application_environment(
                bm,
                "baseline",
                ports,
            ):

                with bm.application(
                    baseline / "backend.jar",
                    baseline / "gateway.jar",
                    template,
                    output,
                    "seed",
                ):

                    users, challenge_date = (
                        bm.seed_database()
                    )

            counts = {}

            expected_counts = {

                "users": 100,

                "study_groups": 20,

                "group_members": 100,

                "direct_messages": 500,

                "daily_challenges": 1,
            }

            for table in expected_counts:

                counts[table] = int(
                    bm.sql(
                        template,
                        f"SELECT COUNT(*) FROM {table};",
                    )
                )

            assert counts == expected_counts, counts

            environment["dataset_counts"] = counts

            environment["challenge_date"] = (
                challenge_date
            )

            save_json(result_path, evidence)

            with gzip.open(
                raw_path,
                "wt",
                encoding="utf-8",
                newline="",
            ) as raw_file:

                writer = csv.writer(raw_file)

                writer.writerow([
                    "version",
                    "vus",
                    "repetition",
                    "operation",
                    "status",
                    "latency_ms",
                    "valid",
                ])

                for repetition in range(
                    1,
                    REPETITIONS + 1,
                ):

                    order = (

                        VERSIONS

                        if repetition % 2 == 1

                        else tuple(reversed(VERSIONS))
                    )

                    for vus in LEVELS:

                        for version in order:

                            label = (
                                f"{version}_"
                                f"vu{vus}_"
                                f"rep{repetition}"
                            )

                            database = (
                                f"gss_bench_{bm.RUN_ID}_"
                                f"{label}"
                            )

                            folder = artifacts[version]

                            bm.create_database(
                                database,
                                template,
                            )

                            try:

                                # Only the two Redis processes
                                # started by this runner are flushed.
                                for port in ports.values():

                                    redis_command(
                                        port,
                                        "FLUSHALL",
                                    )

                                with application_environment(
                                    bm,
                                    version,
                                    ports,
                                ):

                                    with bm.application(
                                        folder / "backend.jar",
                                        folder / "gateway.jar",
                                        database,
                                        output,
                                        label,
                                    ) as processes:

                                        print(
                                            "[WARMUP]",
                                            label,
                                            flush=True,
                                        )

                                        _, _, _, warmup = (
                                            capture_load(
                                                bm,
                                                version,
                                                users,
                                                vus,
                                                WARMUP_SECONDS,
                                                processes,
                                                True,
                                                repetition,
                                            )
                                        )

                                        print(
                                            "[MEASURE]",
                                            label,
                                            flush=True,
                                        )

                                        rows, elapsed, samples, summary = (
                                            capture_load(
                                                bm,
                                                version,
                                                users,
                                                vus,
                                                MEASUREMENT_SECONDS,
                                                processes,
                                                False,
                                                repetition,
                                            )
                                        )

                                result = {

                                    "label": label,

                                    "version": version,

                                    "vus": vus,

                                    "repetition": repetition,

                                    "warmup": warmup,

                                    "summary": summary,

                                    "operations": {

                                        operation: bm.summarize(
                                            [
                                                row
                                                for row in rows
                                                if row[0] == operation
                                            ],
                                            elapsed,
                                        )

                                        for operation in bm.WEIGHTS
                                    },

                                    "resource_samples": samples,

                                    "resource_summary":
                                        resource_summary(samples),
                                }

                                writer.writerows(
                                    (
                                        version,
                                        vus,
                                        repetition,
                                        *row,
                                    )
                                    for row in rows
                                )

                                raw_file.flush()

                                all_rows.setdefault(
                                    (version, vus),
                                    [],
                                ).extend(rows)

                                evidence["results"].append(
                                    result
                                )

                                evidence["aggregated"] = aggregate(
                                    bm,
                                    evidence["results"],
                                    all_rows,
                                )

                                save_json(
                                    result_path,
                                    evidence,
                                )

                                print(
                                    "[RESULT]",
                                    label,
                                    json.dumps(summary),
                                    "Progress:",
                                    f"{len(evidence['results'])}"
                                    f"/{expected_runs}",
                                    flush=True,
                                )

                            finally:

                                bm.drop_database(database)

        finally:

            bm.drop_database(template)

    evidence["completed"] = (
        len(evidence["results"]) == expected_runs
    )

    evidence["unexpected_errors"] = sum(
        result["summary"]["unexpected_errors"]
        for result in evidence["results"]
    )

    evidence["raw_sha256"] = bm.sha256(
        raw_path
    )

    save_json(result_path, evidence)

    print(
        "[COMPLETE]",
        len(evidence["results"]),
        "/",
        expected_runs,
        flush=True,
    )

    print(
        "[UNEXPECTED ERRORS]",
        evidence["unexpected_errors"],
        flush=True,
    )

    print("[OUTPUT]", result_path, flush=True)

    print("[RAW]", raw_path, flush=True)


if __name__ == "__main__":

    main()
