"""
GSS-28 - Independent Health Endpoint Monitoring evaluation.

Scenarios:
    1. PostgreSQL outage and recovery.
    2. Backend unresponsive and recovery.
    3. Monitoring overhead under normal REST workload.

Run only in an isolated Kaggle benchmark environment.
"""

import argparse
import csv
import importlib.util
import json
import os
import signal
import statistics
import subprocess
import threading
import time

from contextlib import contextmanager
from pathlib import Path


VUS = 25
WARMUP_SECONDS = 30
MEASURE_SECONDS = 30
REPETITIONS = 3

PROBE_INTERVAL = 2
PROBE_TIMEOUT = 4

BASELINE_BACKEND_HASH = (
    "76e02feacbcacde12bd8be6ce1b0a4e468"
    "b9c4e316590af19aba393b7097901d"
)

BASELINE_GATEWAY_HASH = (
    "a0a08c09f02aafa10a59410d2b319b00c"
    "aa7adb35dea54c6ec789e139a9fccdf"
)


def load_module(name, path):

    spec = importlib.util.spec_from_file_location(
        name,
        path,
    )

    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    return module


def write_json(path, data):

    path.write_text(
        json.dumps(data, indent=2),
        encoding="utf-8",
    )


def cluster(action):

    subprocess.run(
        [
            "pg_ctlcluster",
            "--mode", "fast",
            "16", "main",
            action,
        ],
        check=True,
        timeout=60,
    )


def pg_is_ready():

    result = subprocess.run(
        [
            "pg_isready",
            "-h", "127.0.0.1",
            "-p", "5432",
        ],
        capture_output=True,
        timeout=10,
    )

    return result.returncode == 0


def ensure_postgres():

    if not pg_is_ready():
        cluster("start")

    deadline = time.monotonic() + 30

    while time.monotonic() < deadline:

        if pg_is_ready():
            return

        time.sleep(1)

    raise RuntimeError("PostgreSQL recovery failed")


@contextmanager
def fault_test_configuration():

    key = "SPRING_DATASOURCE_HIKARI_CONNECTION_TIMEOUT"

    previous = os.environ.get(key)

    # Apply the same bounded database wait to both
    # variants in fault tests only.
    os.environ[key] = "2000"

    try:
        yield

    finally:

        if previous is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = previous


def available(sample, mode):

    if mode == "health":
        return sample["system_ready"] is True

    return (
        sample["probes"]["legacy_gateway"]["state"]
        == "UP"
    )


def functional_up(sample):

    return (
        sample["probes"]["functional_profile"]["state"]
        == "UP"
    )


def collect_sample(
    monitor,
    mode,
    token,
    phase,
    action_completed,
):

    started = time.monotonic()

    result = monitor.sample(
        mode=mode,
        functional_token=token,
        timeout=PROBE_TIMEOUT,
    )

    completed = time.monotonic()

    result["phase"] = phase

    result["seconds_since_action"] = round(
        completed - action_completed,
        4,
    )

    result["probe_elapsed_seconds"] = round(
        completed - started,
        4,
    )

    result["reported_available"] = available(
        result,
        mode,
    )

    result["functional_available"] = functional_up(
        result
    )

    result["false_healthy"] = (
        result["reported_available"]
        and not result["functional_available"]
    )

    return result


def collect_phase(
    monitor,
    mode,
    token,
    phase,
    count,
    action_completed,
):

    rows = []

    for index in range(count):

        started = time.monotonic()

        row = collect_sample(
            monitor,
            mode,
            token,
            phase,
            action_completed,
        )

        rows.append(row)

        print(
            f"[{mode}] {phase} #{index + 1}: "
            f"monitor={row['reported_available']} "
            f"functional={row['functional_available']}",
            flush=True,
        )

        if index + 1 < count:

            time.sleep(
                max(
                    0,
                    PROBE_INTERVAL
                    - (time.monotonic() - started),
                )
            )

    return rows


def recovery_samples(
    monitor,
    mode,
    token,
    action_completed,
):

    rows = []
    consecutive = 0

    deadline = time.monotonic() + 60

    while time.monotonic() < deadline:

        started = time.monotonic()

        row = collect_sample(
            monitor,
            mode,
            token,
            "recovery",
            action_completed,
        )

        rows.append(row)

        if (
            row["reported_available"]
            and row["functional_available"]
        ):
            consecutive += 1
        else:
            consecutive = 0

        if consecutive >= 3:
            break

        time.sleep(
            max(
                0,
                PROBE_INTERVAL
                - (time.monotonic() - started),
            )
        )

    return rows, consecutive >= 3


def first_observation(rows, predicate):

    for row in rows:

        if predicate(row):

            return row["seconds_since_action"]

    return None


def summarize_fault(rows, recovered):

    healthy = [
        row for row in rows
        if row["phase"] == "healthy"
    ]

    outage = [
        row for row in rows
        if row["phase"] == "outage"
    ]

    recovery = [
        row for row in rows
        if row["phase"] == "recovery"
    ]

    false_healthy = sum(
        row["false_healthy"]
        for row in outage
    )

    functional_failures = sum(
        not row["functional_available"]
        for row in outage
    )

    backend_live = [
        row["probes"]["backend_liveness"]["state"]
        for row in outage
        if "backend_liveness" in row["probes"]
    ]

    backend_ready = [
        row["probes"]["backend_readiness"]["state"]
        for row in outage
        if "backend_readiness" in row["probes"]
    ]

    readiness_status_codes = [
        row["probes"]["backend_readiness"][
            "http_status"
        ]
        for row in outage
        if "backend_readiness" in row["probes"]
    ]

    return {

        "healthy_samples": len(healthy),

        "outage_samples": len(outage),

        "functional_failure_samples":
            functional_failures,

        "false_healthy_samples":
            false_healthy,

        "false_healthy_rate_percent": (
            round(
                false_healthy / functional_failures * 100,
                3,
            )
            if functional_failures
            else None
        ),

        "failure_detection_seconds":
            first_observation(
                outage,
                lambda row:
                    not row["reported_available"],
            ),

        "recovery_detection_seconds":
            first_observation(
                recovery,
                lambda row:
                    row["reported_available"]
                    and row["functional_available"],
            ),

        "backend_liveness_during_outage":
            backend_live,

        "backend_readiness_during_outage":
            backend_ready,

        "backend_readiness_http_status_codes":
            readiness_status_codes,

        "recovered": recovered,
    }


def fault_scenario(
    monitor,
    mode,
    token,
    scenario,
    backend_process,
):

    rows = collect_phase(
        monitor,
        mode,
        token,
        "healthy",
        3,
        time.monotonic(),
    )

    if not all(
        row["reported_available"]
        and row["functional_available"]
        for row in rows
    ):

        raise RuntimeError(
            f"{mode}: unhealthy before {scenario}"
        )

    try:

        if scenario == "postgres_failure":

            cluster("stop")

            if pg_is_ready():
                raise RuntimeError(
                    "PostgreSQL did not stop"
                )

        elif scenario == "backend_unresponsive":

            os.kill(
                backend_process.pid,
                signal.SIGSTOP,
            )

        else:

            raise ValueError(
                f"Unknown scenario: {scenario}"
            )

        rows.extend(
            collect_phase(
                monitor,
                mode,
                token,
                "outage",
                5,
                time.monotonic(),
            )
        )

    finally:

        if scenario == "postgres_failure":

            ensure_postgres()

        elif scenario == "backend_unresponsive":

            if backend_process.poll() is None:

                os.kill(
                    backend_process.pid,
                    signal.SIGCONT,
                )

    recovery, recovered = recovery_samples(
        monitor,
        mode,
        token,
        time.monotonic(),
    )

    rows.extend(recovery)

    summary = summarize_fault(
        rows,
        recovered,
    )

    return summary, rows


def background_monitor(
    monitor,
    mode,
    stop,
    samples,
    errors,
):

    try:

        while not stop.is_set():

            started = time.monotonic()

            sample = monitor.sample(
                mode=mode,
                timeout=PROBE_TIMEOUT,
            )

            samples.append(sample)

            stop.wait(
                max(
                    0,
                    PROBE_INTERVAL
                    - (time.monotonic() - started),
                )
            )

    except Exception as exception:

        errors.append(str(exception))
        stop.set()


def measure_overhead(
    bm,
    monitor,
    mode,
    users,
    processes,
    output,
    label,
    repetition,
):

    warm_rows, _, _ = bm.run_load(
        users,
        VUS,
        WARMUP_SECONDS,
        processes,
        warmup=True,
        repetition=repetition,
    )

    if not warm_rows or not all(
        row[3] for row in warm_rows
    ):

        raise RuntimeError(
            f"Warm-up failed: {label}"
        )

    stop = threading.Event()

    monitor_samples = []
    monitor_errors = []

    worker = threading.Thread(
        target=background_monitor,
        args=(
            monitor,
            mode,
            stop,
            monitor_samples,
            monitor_errors,
        ),
        daemon=True,
    )

    worker.start()

    try:

        rows, elapsed, resources = bm.run_load(
            users,
            VUS,
            MEASURE_SECONDS,
            processes,
            repetition=repetition,
        )

    finally:

        stop.set()
        worker.join(timeout=15)

    if worker.is_alive() or monitor_errors:

        raise RuntimeError(
            f"Monitoring failed: {monitor_errors}"
        )

    result = bm.save_results(
        output,
        label,
        rows,
        elapsed,
        resources,
    )

    result["version"] = mode
    result["vus"] = VUS
    result["repetition"] = repetition
    result["monitor_samples"] = len(
        monitor_samples
    )

    write_json(
        output / f"{label}_monitor.json",
        monitor_samples,
    )

    return result


def aggregate_overhead(results):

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
    ]

    aggregated = {}

    for mode in ["baseline", "health"]:

        runs = [
            result for result in results
            if result["version"] == mode
        ]

        aggregated[mode] = {
            "runs": len(runs)
        }

        for metric in metrics:

            values = [
                run[metric]
                for run in runs
                if metric in run
            ]

            if values:

                aggregated[mode][metric] = round(
                    statistics.mean(values),
                    4,
                )

    return aggregated


def write_overhead_csv(path, results):

    fields = [
        "version",
        "repetition",
        "vus",
        "requests",
        "successful",
        "errors",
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
        "monitor_samples",
    ]

    with path.open(
        "w",
        newline="",
        encoding="utf-8",
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=fields,
            extrasaction="ignore",
        )

        writer.writeheader()
        writer.writerows(results)


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--baseline",
        type=Path,
        required=True,
    )

    parser.add_argument(
        "--health",
        type=Path,
        required=True,
    )

    parser.add_argument(
        "--output",
        type=Path,
        required=True,
    )

    args = parser.parse_args()

    baseline = args.baseline
    health = args.health
    output = args.output

    output.mkdir(
        parents=True,
        exist_ok=True,
    )

    bm = load_module(
        "gss_baseline_benchmark",
        baseline / "benchmark.py",
    )

    monitor = load_module(
        "gss_health_monitor",
        health / "health_monitor.py",
    )

    baseline_manifest = json.loads(
        (baseline / "manifest.json").read_text(
            encoding="utf-8-sig"
        )
    )

    health_manifest = json.loads(
        (health / "manifest.json").read_text(
            encoding="utf-8-sig"
        )
    )

    if bm.sha256(
        baseline / "backend.jar"
    ) != BASELINE_BACKEND_HASH:

        raise RuntimeError(
            "Unexpected Phase 1 backend artifact"
        )

    if bm.sha256(
        baseline / "gateway.jar"
    ) != BASELINE_GATEWAY_HASH:

        raise RuntimeError(
            "Unexpected Phase 1 gateway artifact"
        )

    if bm.sha256(
        health / "health_monitor.py"
    ) != health_manifest["monitor_sha256"]:

        raise RuntimeError(
            "Health monitor hash mismatch"
        )

    if bm.sha256(
        Path(__file__)
    ) != health_manifest["runner_sha256"]:

        raise RuntimeError(
            "Benchmark runner hash mismatch"
        )

    versions = {
        "baseline": {
            "backend": baseline / "backend.jar",
            "gateway": baseline / "gateway.jar",
            "manifest": baseline_manifest,
        },
        "health": {
            "backend": health / "backend.jar",
            "gateway": health / "gateway.jar",
            "manifest": health_manifest,
        },
    }

    ensure_postgres()

    environment = {
        "versions": {},
        "vus": VUS,
        "warmup_seconds": WARMUP_SECONDS,
        "measure_seconds": MEASURE_SECONDS,
        "repetitions": REPETITIONS,
        "probe_interval_seconds": PROBE_INTERVAL,
        "probe_timeout_seconds": PROBE_TIMEOUT,
        "fault_only_hikari_timeout_ms": 2000,
        "runner_sha256": bm.sha256(
            Path(__file__)
        ),
        "monitor_sha256": bm.sha256(
            health / "health_monitor.py"
        ),
        "fault_timing_reference":
            "first completed probe after action completed",
    }

    for mode, version in versions.items():

        environment["versions"][mode] = (
            bm.collect_environment(
                version["backend"],
                version["gateway"],
                version["manifest"],
            )
        )

    write_json(
        output / "environment.json",
        environment,
    )

    template = (
        f"gss_bench_{bm.RUN_ID}_seed"
    )

    fault_results = []
    overhead_results = []

    bm.create_database(template)

    try:

        print(
            "\n=== SEED DATABASE ===",
            flush=True,
        )

        with bm.application(
            versions["baseline"]["backend"],
            versions["baseline"]["gateway"],
            template,
            output,
            "seed",
        ):

            users, challenge_date = (
                bm.seed_database()
            )

        write_json(
            output / "dataset.json",
            {
                "users": len(users),
                "challenge_date": str(
                    challenge_date
                ),
                "seed": bm.SEED,
            },
        )

        print(
            "\n=== FAULT EXPERIMENTS ===",
            flush=True,
        )

        for mode, version in versions.items():

            database = (
                f"gss_bench_{bm.RUN_ID}"
                f"_{mode}_fault"
            )

            bm.create_database(
                database,
                template=template,
            )

            try:

                with fault_test_configuration():

                    with bm.application(
                        version["backend"],
                        version["gateway"],
                        database,
                        output,
                        f"{mode}_fault",
                    ) as processes:

                        token = users[0]["token"]

                        for repetition in range(
                            1,
                            REPETITIONS + 1,
                        ):

                            for scenario in [
                                "postgres_failure",
                                "backend_unresponsive",
                            ]:

                                label = (
                                    f"{mode}_"
                                    f"{scenario}_"
                                    f"r{repetition}"
                                )

                                summary, rows = (
                                    fault_scenario(
                                        monitor,
                                        mode,
                                        token,
                                        scenario,
                                        processes[0],
                                    )
                                )

                                summary["version"] = mode

                                summary["scenario"] = (
                                    scenario
                                )

                                summary["repetition"] = (
                                    repetition
                                )

                                fault_results.append(
                                    summary
                                )

                                write_json(
                                    output
                                    / f"{label}.json",
                                    rows,
                                )

                                write_json(
                                    output
                                    / "fault_results.json",
                                    fault_results,
                                )

                                if not summary[
                                    "recovered"
                                ]:

                                    raise RuntimeError(
                                        "System did not "
                                        f"recover: {label}"
                                    )

            finally:

                ensure_postgres()
                bm.drop_database(database)

        print(
            "\n=== MONITORING OVERHEAD ===",
            flush=True,
        )

        for repetition in range(
            1,
            REPETITIONS + 1,
        ):

            order = (
                ["baseline", "health"]
                if repetition % 2
                else ["health", "baseline"]
            )

            for mode in order:

                version = versions[mode]

                label = (
                    f"{mode}_overhead_"
                    f"r{repetition}"
                )

                database = (
                    f"gss_bench_{bm.RUN_ID}_"
                    f"{label}"
                )

                bm.create_database(
                    database,
                    template=template,
                )

                try:

                    with bm.application(
                        version["backend"],
                        version["gateway"],
                        database,
                        output,
                        label,
                    ) as processes:

                        result = measure_overhead(
                            bm,
                            monitor,
                            mode,
                            users,
                            processes,
                            output,
                            label,
                            repetition,
                        )

                        overhead_results.append(
                            result
                        )

                        write_json(
                            output
                            / "overhead_results.json",
                            overhead_results,
                        )

                        write_overhead_csv(
                            output
                            / "overhead_summary.csv",
                            overhead_results,
                        )

                finally:

                    bm.drop_database(database)

    finally:

        ensure_postgres()
        bm.drop_database(template)

    summary = {
        "fault_results": fault_results,
        "overhead": aggregate_overhead(
            overhead_results
        ),
    }

    write_json(
        output / "summary.json",
        summary,
    )

    print(
        json.dumps(summary, indent=2),
        flush=True,
    )

    print(
        "\nGSS-28 EVALUATION COMPLETE",
        flush=True,
    )


if __name__ == "__main__":
    main()
