"""
GSS-30 - Independent Throttling evaluation.

Open-loop workload with fixed offered request rates.
Uses the same Phase 1 backend in both variants.

Scenarios:
    normal_load
    user_burst
    noisy_neighbor
    global_overload
    recovery
"""

import argparse
import asyncio
import importlib.util
import json
import math
import os
import statistics
import subprocess
import time

from collections import Counter
from contextlib import contextmanager
from pathlib import Path

import aiohttp
import psutil


REPETITIONS = 3

REDIS_PORT = 16380

MAX_IN_FLIGHT = 512

REQUEST_TIMEOUT = 5

MAX_DISPATCH_DELAY = 0.25

PROFILE_PATH = "/api/users/me/profile"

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

POLICIES = {
    "global_rate": 300,
    "global_burst": 100,
    "user_rate": 10,
    "user_burst": 20,
    "anonymous_rate": 5,
    "anonymous_burst": 10,
    "login_rate": 2,
    "login_burst": 5,
    "register_rate": 1,
    "register_burst": 3,
    "redis_timeout_ms": 500,
}


def load_module(path):
    spec = importlib.util.spec_from_file_location(
        "gss_baseline",
        path,
    )

    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    return module


def read_json(path):
    return json.loads(
        path.read_text(encoding="utf-8-sig")
    )


def write_json(path, data):
    temporary = path.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(data, indent=2),
        encoding="utf-8",
    )

    temporary.replace(path)


@contextmanager
def throttling_environment(bm, enabled):

    settings = {
        "JWT_SECRET": bm.JWT_SECRET,
        "THROTTLING_ENABLED": str(enabled).lower(),
        "RATE_LIMIT_REDIS_HOST": "127.0.0.1",
        "RATE_LIMIT_REDIS_PORT": str(REDIS_PORT),
    }

    for key, value in POLICIES.items():

        settings[
            "THROTTLING_" + key.upper()
        ] = str(value)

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
        stderr=subprocess.DEVNULL,
    ).strip()


@contextmanager
def redis_instance(bm, output, label, enabled):

    if not enabled:
        yield None
        return

    if not bm.port_available(REDIS_PORT):

        raise RuntimeError(
            "Rate limiter Redis port already occupied"
        )

    with (
        output / f"{label}_redis.log"
    ).open("w") as log:

        process = subprocess.Popen(
            [
                "redis-server",
                "--bind", "127.0.0.1",
                "--port", str(REDIS_PORT),
                "--protected-mode", "yes",
                "--daemonize", "no",
                "--maxmemory", "32mb",
                "--maxmemory-policy", "noeviction",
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

                    raise RuntimeError(
                        "Redis startup failed"
                    )

                try:

                    if redis_cli("PING") == "PONG":
                        break

                except subprocess.SubprocessError:
                    pass

                time.sleep(0.5)

            else:

                raise RuntimeError(
                    "Redis readiness timeout"
                )

            yield process

        finally:

            bm.stop_process(process)


def redis_stats():

    values = {}

    for line in redis_cli("INFO").splitlines():

        if ":" in line and not line.startswith("#"):

            key, value = line.split(":", 1)

            values[key] = value.strip()

    return values


def percentile(values, fraction):

    if not values:
        return None

    ordered = sorted(values)

    position = (
        len(ordered) - 1
    ) * fraction

    lower = math.floor(position)
    upper = math.ceil(position)

    if lower == upper:
        return ordered[lower]

    weight = position - lower

    return (
        ordered[lower] * (1 - weight)
        + ordered[upper] * weight
    )


def describe(values):

    if not values:
        return {
            "mean": None,
            "min": None,
            "max": None,
            "std": None,
            "p95": None,
            "p99": None,
        }

    return {
        "mean": statistics.mean(values),
        "min": min(values),
        "max": max(values),
        "std": (
            statistics.stdev(values)
            if len(values) > 1
            else 0.0
        ),
        "p95": percentile(values, 0.95),
        "p99": percentile(values, 0.99),
    }


def scenario_definitions(users):

    normal = users[:20]

    noisy = users[20:24]

    return [
        {
            "name": "normal_load",
            "duration": 20,
            "groups": [
                ("normal", normal, 3)
            ],
        },
        {
            "name": "user_burst",
            "duration": 10,
            "groups": [
                ("burst", users[:1], 100)
            ],
        },
        {
            "name": "noisy_neighbor",
            "duration": 25,
            "groups": [
                ("normal", normal, 3),
                ("noisy", noisy, 200),
            ],
        },
        {
            "name": "global_overload",
            "duration": 25,
            "groups": [
                ("global", users[:100], 9)
            ],
        },
        {
            "name": "recovery",
            "duration": 15,
            "groups": [
                ("normal", normal, 3)
            ],
        },
    ]


def make_schedule(groups, duration):

    events = []

    for group_name, users, rate in groups:

        group_rate = len(users) * rate

        count = int(
            group_rate * duration
        )

        for index in range(count):

            offset = index / group_rate

            user = users[index % len(users)]

            events.append(
                (offset, group_name, user)
            )

    events.sort(key=lambda event: event[0])

    return events


def dropped_row(group, user, reason):

    return {
        "group": group,
        "user_id": str(user["id"]),
        "status": 0,
        "outcome": reason,
        "latency_ms": None,
        "dispatch_delay_ms": None,
        "completion_seconds": None,
        "retry_after": None,
    }


async def send_request(
    session,
    base_url,
    user,
    group,
    scheduled_at,
    phase_started,
):

    started = time.monotonic()

    dispatch_delay = (
        started - scheduled_at
    )

    if dispatch_delay > MAX_DISPATCH_DELAY:

        return dropped_row(
            group,
            user,
            "dispatch_late",
        )

    row = {
        "group": group,
        "user_id": str(user["id"]),
        "status": 0,
        "outcome": "client_error",
        "latency_ms": None,
        "dispatch_delay_ms":
            dispatch_delay * 1000,
        "completion_seconds": None,
        "retry_after": None,
    }

    try:

        async with session.get(
            base_url + PROFILE_PATH,
            headers={
                "Authorization":
                    f"Bearer {user['token']}",
                "Accept": "application/json",
            },
            allow_redirects=False,
        ) as response:

            row["status"] = response.status

            row["retry_after"] = (
                response.headers.get("Retry-After")
            )

            body = await response.read()

            if response.status == 200:

                try:

                    payload = json.loads(body)

                    valid = (
                        str(payload.get("id"))
                        == str(user["id"])
                    )

                except (
                    ValueError,
                    TypeError,
                    AttributeError,
                ):

                    valid = False

                row["outcome"] = (
                    "success"
                    if valid
                    else "invalid_response"
                )

            elif response.status == 429:

                row["outcome"] = "throttled"

            elif response.status >= 500:

                row["outcome"] = "server_error"

            else:

                row["outcome"] = "unexpected_status"

    except asyncio.TimeoutError:

        row["outcome"] = "timeout"

    except aiohttp.ClientError:

        row["outcome"] = "connection_error"

    finally:

        completed = time.monotonic()

        row["latency_ms"] = (
            completed - started
        ) * 1000

        row["completion_seconds"] = (
            completed - phase_started
        )

    return row


def make_resource_processes(
    processes,
    redis_process,
):

    result = {
        "backend": psutil.Process(
            processes[0].pid
        ),
        "gateway": psutil.Process(
            processes[1].pid
        ),
        "load_generator": psutil.Process(
            os.getpid()
        ),
    }

    if redis_process is not None:

        result["redis"] = psutil.Process(
            redis_process.pid
        )

    return result


async def resource_sampler(
    processes,
    stop,
    samples,
):

    for process in processes.values():
        process.cpu_percent(None)

    psutil.cpu_percent(None)

    while not stop.is_set():

        try:

            await asyncio.wait_for(
                stop.wait(),
                timeout=1,
            )

            break

        except asyncio.TimeoutError:
            pass

        sample = {
            "host_cpu_percent":
                psutil.cpu_percent(None),

            "host_memory_used_mb":
                psutil.virtual_memory().used / 1024**2,
        }

        for name, process in processes.items():

            try:

                sample[f"{name}_cpu_percent"] = (
                    process.cpu_percent(None)
                )

                sample[f"{name}_rss_mb"] = (
                    process.memory_info().rss / 1024**2
                )

            except psutil.Error:

                continue

        samples.append(sample)


def summarize_resources(samples):

    result = {}

    keys = {
        key
        for sample in samples
        for key in sample
    }

    for key in sorted(keys):

        values = [
            sample[key]
            for sample in samples
            if key in sample
        ]

        result[key] = describe(values)

    return result


def summarize_rows(rows, duration):

    outcomes = Counter(
        row["outcome"]
        for row in rows
    )

    statuses = Counter(
        str(row["status"])
        for row in rows
    )

    success = [
        row for row in rows
        if row["outcome"] == "success"
    ]

    rejected = [
        row for row in rows
        if row["outcome"] == "throttled"
    ]

    drops = (
        outcomes["dispatch_late"]
        + outcomes["client_capacity_drop"]
    )

    sent = len(rows) - drops

    unexpected = (
        sent
        - len(success)
        - len(rejected)
    )

    success_in_window = sum(
        row["completion_seconds"] <= duration
        for row in success
    )

    valid_retry_after = 0

    for row in rejected:

        value = row.get("retry_after")

        if (
            value
            and value.isdigit()
            and int(value) >= 1
        ):

            valid_retry_after += 1

    latencies = [
        row["latency_ms"]
        for row in success
    ]

    rejected_latencies = [
        row["latency_ms"]
        for row in rejected
    ]

    dispatch_delays = [
        row["dispatch_delay_ms"]
        for row in rows
        if row["dispatch_delay_ms"] is not None
    ]

    return {
        "offered_requests": len(rows),
        "sent_requests": sent,
        "client_dropped_requests": drops,

        "successful_requests": len(success),
        "throttled_requests": len(rejected),
        "unexpected_errors": unexpected,

        "offered_rps":
            len(rows) / duration,

        "client_dispatch_rps":
            sent / duration,

        "successful_rps":
            success_in_window / duration,

        "cohort_successful_rps":
            len(success) / duration,

        "success_rate_percent": (
            len(success) / len(rows) * 100
            if rows else None
        ),

        "throttled_rate_percent": (
            len(rejected) / sent * 100
            if sent else None
        ),

        "unexpected_error_rate_percent": (
            unexpected / sent * 100
            if sent else None
        ),

        "client_drop_rate_percent": (
            drops / len(rows) * 100
            if rows else None
        ),

        "success_latency_ms":
            describe(latencies),

        "throttled_latency_ms":
            describe(rejected_latencies),

        "dispatch_delay_ms":
            describe(dispatch_delays),

        "valid_retry_after_count":
            valid_retry_after,

        "outcomes": dict(outcomes),

        "status_distribution": dict(statuses),
    }


async def run_open_loop(
    base_url,
    scenario,
    processes,
    redis_process,
):

    duration = scenario["duration"]

    schedule = make_schedule(
        scenario["groups"],
        duration,
    )

    rows = []

    pending = set()

    resource_samples = []

    stop = asyncio.Event()

    resource_processes = (
        make_resource_processes(
            processes,
            redis_process,
        )
    )

    sampler = asyncio.create_task(
        resource_sampler(
            resource_processes,
            stop,
            resource_samples,
        )
    )

    timeout = aiohttp.ClientTimeout(
        total=REQUEST_TIMEOUT
    )

    connector = aiohttp.TCPConnector(
        limit=MAX_IN_FLIGHT,
        limit_per_host=MAX_IN_FLIGHT,
    )

    def completed(task):

        pending.discard(task)

        rows.append(task.result())

    try:

        async with aiohttp.ClientSession(
            timeout=timeout,
            connector=connector,
            trust_env=False,
        ) as session:

            phase_started = (
                time.monotonic() + 0.1
            )

            for offset, group, user in schedule:

                scheduled_at = (
                    phase_started + offset
                )

                delay = (
                    scheduled_at
                    - time.monotonic()
                )

                if delay > 0:

                    await asyncio.sleep(delay)

                if (
                    time.monotonic() - scheduled_at
                    > MAX_DISPATCH_DELAY
                ):

                    rows.append(
                        dropped_row(
                            group,
                            user,
                            "dispatch_late",
                        )
                    )

                    continue

                if len(pending) >= MAX_IN_FLIGHT:

                    rows.append(
                        dropped_row(
                            group,
                            user,
                            "client_capacity_drop",
                        )
                    )

                    continue

                task = asyncio.create_task(
                    send_request(
                        session,
                        base_url,
                        user,
                        group,
                        scheduled_at,
                        phase_started,
                    )
                )

                pending.add(task)

                task.add_done_callback(
                    completed
                )

            remaining = (
                phase_started
                + duration
                - time.monotonic()
            )

            if remaining > 0:

                await asyncio.sleep(remaining)

            stop.set()

            # Drain already dispatched requests.
            # No further requests are generated.
            if pending:

                await asyncio.gather(
                    *list(pending)
                )

            await asyncio.sleep(0)

            drain_seconds = max(
                0,
                time.monotonic()
                - phase_started
                - duration,
            )

    finally:

        stop.set()

        await sampler

    if len(rows) != len(schedule):

        raise RuntimeError(
            "Request accounting mismatch: "
            f"{len(rows)} vs {len(schedule)}"
        )

    groups = {}

    for group_name, _, _ in scenario["groups"]:

        group_rows = [
            row for row in rows
            if row["group"] == group_name
        ]

        groups[group_name] = summarize_rows(
            group_rows,
            duration,
        )

    result = {
        "scenario": scenario["name"],
        "duration_seconds": duration,
        "drain_seconds": drain_seconds,
        "total": summarize_rows(
            rows,
            duration,
        ),
        "groups": groups,
        "resources": summarize_resources(
            resource_samples
        ),
    }

    return result, rows, resource_samples


def aggregate(results):

    aggregated = []

    for scenario in [
        "normal_load",
        "user_burst",
        "noisy_neighbor",
        "global_overload",
        "recovery",
    ]:

        for version in [
            "baseline",
            "throttling",
        ]:

            runs = [
                row
                for row in results
                if row["scenario"] == scenario
                and row["version"] == version
            ]

            if not runs:
                continue

            row = {
                "version": version,
                "scenario": scenario,
                "runs": len(runs),
                "groups": {},
            }

            def aggregate_group(entries):

                metrics = [
                    "offered_rps",
                    "client_dispatch_rps",
                    "successful_rps",
                    "cohort_successful_rps",
                    "success_rate_percent",
                    "throttled_rate_percent",
                    "unexpected_error_rate_percent",
                    "client_drop_rate_percent",
                ]

                summary = {}

                for metric in metrics:

                    values = [
                        entry[metric]
                        for entry in entries
                        if entry[metric] is not None
                    ]

                    summary[metric] = (
                        describe(values)
                    )

                for metric in [
                    "offered_requests",
                    "sent_requests",
                    "successful_requests",
                    "throttled_requests",
                    "unexpected_errors",
                    "client_dropped_requests",
                    "valid_retry_after_count",
                ]:

                    summary[metric] = sum(
                        entry[metric]
                        for entry in entries
                    )

                summary["success_latency_ms"] = {}

                for metric in [
                    "mean", "p95", "p99"
                ]:

                    values = [
                        entry["success_latency_ms"][metric]
                        for entry in entries
                        if entry["success_latency_ms"][metric]
                        is not None
                    ]

                    summary[
                        "success_latency_ms"
                    ][metric] = describe(values)

                return summary

            row["total"] = aggregate_group(
                [
                    run["total"]
                    for run in runs
                ]
            )

            group_names = set()

            for run in runs:

                group_names.update(
                    run["groups"].keys()
                )

            for name in sorted(group_names):

                row["groups"][name] = (
                    aggregate_group(
                        [
                            run["groups"][name]
                            for run in runs
                            if name in run["groups"]
                        ]
                    )
                )

            resource_names = set()

            for run in runs:

                resource_names.update(
                    run["resources"].keys()
                )

            row["resources"] = {}

            for metric in sorted(resource_names):

                values = [
                    run["resources"][metric]["mean"]
                    for run in runs
                    if metric in run["resources"]
                    and run["resources"][metric]["mean"]
                    is not None
                ]

                row["resources"][metric] = (
                    describe(values)
                )

            aggregated.append(row)

    return aggregated


def run_scenario(
    bm,
    scenario,
    processes,
    redis_process,
    output,
    label,
):

    before = (
        redis_stats()
        if redis_process is not None
        else None
    )

    result, rows, resources = asyncio.run(
        run_open_loop(
            bm.BASE_URL,
            scenario,
            processes,
            redis_process,
        )
    )

    if before is not None:

        after = redis_stats()

        result["redis"] = {
            "commands_processed": (
                int(after["total_commands_processed"])
                - int(before["total_commands_processed"])
            ),

            "evicted_keys": (
                int(after["evicted_keys"])
                - int(before["evicted_keys"])
            ),

            "expired_keys": (
                int(after["expired_keys"])
                - int(before["expired_keys"])
            ),

            "used_memory_mb_at_end": (
                int(after["used_memory"])
                / 1024**2
            ),
        }

    else:

        result["redis"] = None

    # Raw evidence remains in Kaggle.
    # Only the final summary JSON is uploaded to GitHub.
    with (
        output / f"{label}_requests.jsonl"
    ).open("w", encoding="utf-8") as file:

        for row in rows:

            file.write(
                json.dumps(row) + "\n"
            )

    write_json(
        output / f"{label}_resources.json",
        resources,
    )

    return result


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--baseline",
        type=Path,
        required=True,
    )

    parser.add_argument(
        "--throttling",
        type=Path,
        required=True,
    )

    parser.add_argument(
        "--output",
        type=Path,
        required=True,
    )

    args = parser.parse_args()

    baseline = args.baseline.resolve()

    throttling = args.throttling.resolve()

    output = args.output.resolve()

    output.mkdir(
        parents=True,
        exist_ok=True,
    )

    bm = load_module(
        baseline / "benchmark.py"
    )

    baseline_manifest = read_json(
        baseline / "manifest.json"
    )

    throttling_manifest = read_json(
        throttling / "manifest.json"
    )

    backend = baseline / "backend.jar"

    baseline_gateway = baseline / "gateway.jar"

    throttling_gateway = (
        throttling / "gateway.jar"
    )

    for path, expected in [
        (
            backend,
            BASELINE_BACKEND_HASH,
        ),
        (
            baseline_gateway,
            BASELINE_GATEWAY_HASH,
        ),
        (
            baseline / "benchmark.py",
            BASELINE_BENCHMARK_HASH,
        ),
        (
            throttling_gateway,
            throttling_manifest["gateway_sha256"],
        ),
        (
            Path(__file__),
            throttling_manifest["runner_sha256"],
        ),
    ]:

        if bm.sha256(path) != expected:

            raise RuntimeError(
                f"Artifact hash mismatch: {path}"
            )

    throttling_manifest["backend_sha256"] = (
        BASELINE_BACKEND_HASH
    )

    gateways = {
        "baseline": baseline_gateway,
        "throttling": throttling_gateway,
    }

    manifests = {
        "baseline": baseline_manifest,
        "throttling": throttling_manifest,
    }

    environment = {
        "repetitions": REPETITIONS,
        "shared_backend": True,
        "backend_source_commit":
            baseline_manifest["source_commit"],

        "workload_model": "open_loop",

        "endpoint": PROFILE_PATH,

        "warmup_seconds": 20,

        "max_in_flight": MAX_IN_FLIGHT,

        "request_timeout_seconds":
            REQUEST_TIMEOUT,

        "max_dispatch_delay_seconds":
            MAX_DISPATCH_DELAY,

        "policies": POLICIES,

        "redis_version": subprocess.check_output(
            ["redis-server", "--version"],
            text=True,
        ).strip(),

        "redis_maxmemory_mb": 32,

        "redis_eviction_policy": "noeviction",

        "redis_persistence": False,

        "aiohttp_version": aiohttp.__version__,

        "runner_sha256": bm.sha256(
            Path(__file__)
        ),

        "throughput_definition":
            "valid successful completions "
            "within scheduled measurement window",

        "recovery_definition":
            "normal load immediately after "
            "overload request drain and evidence recording",

        "versions": {},
    }

    for version, gateway in gateways.items():

        environment["versions"][version] = (
            bm.collect_environment(
                backend,
                gateway,
                manifests[version],
            )
        )

        # Original engine reports the Phase 1 workload
        # weights. This experiment uses profile GET only.
        environment["versions"][version]["workload"] = {
            "profile": 100
        }

    evidence = {
        "task": "GSS-30",
        "pattern": "Throttling",
        "completed": False,
        "environment": environment,
        "results": [],
        "aggregated": [],
    }

    result_path = output / "GSS-30.json"

    template = (
        f"gss_bench_{bm.RUN_ID}_seed"
    )

    bm.create_database(template)

    try:

        with throttling_environment(
            bm,
            False,
        ):

            with bm.application(
                backend,
                baseline_gateway,
                template,
                output,
                "seed",
            ):

                users, challenge_date = (
                    bm.seed_database()
                )

        if len(users) != 100:

            raise RuntimeError(
                "Expected 100 benchmark users"
            )

        scenarios = scenario_definitions(
            users
        )

        evidence["dataset"] = {
            "users": len(users),
            "challenge_date": str(challenge_date),
            "seed": bm.SEED,
        }

        evidence["scenarios"] = [
            {
                "name": scenario["name"],
                "duration_seconds":
                    scenario["duration"],

                "groups": [
                    {
                        "name": name,
                        "users": len(group_users),
                        "rps_per_user": rate,
                    }

                    for name, group_users, rate
                    in scenario["groups"]
                ],
            }

            for scenario in scenarios
        ]

        write_json(
            result_path,
            evidence,
        )

        for repetition in range(
            1,
            REPETITIONS + 1,
        ):

            order = (
                ["baseline", "throttling"]
                if repetition % 2
                else ["throttling", "baseline"]
            )

            for version in order:

                enabled = (
                    version == "throttling"
                )

                label = (
                    f"{version}_rep{repetition}"
                )

                database = (
                    f"gss_bench_{bm.RUN_ID}_{label}"
                )

                bm.create_database(
                    database,
                    template=template,
                )

                try:

                    with throttling_environment(
                        bm,
                        enabled,
                    ):

                        with redis_instance(
                            bm,
                            output,
                            label,
                            enabled,
                        ) as redis_process:

                            with bm.application(
                                backend,
                                gateways[version],
                                database,
                                output,
                                label,
                            ) as processes:

                                print(
                                    f"[WARMUP] {label}",
                                    flush=True,
                                )

                                warmup = {
                                    "name": "warmup",
                                    "duration": 20,
                                    "groups": [
                                        (
                                            "normal",
                                            users[:20],
                                            3,
                                        )
                                    ],
                                }

                                warm, _, _ = asyncio.run(
                                    run_open_loop(
                                        bm.BASE_URL,
                                        warmup,
                                        processes,
                                        redis_process,
                                    )
                                )

                                if (
                                    warm["total"]
                                    ["success_rate_percent"]
                                    < 99
                                ):

                                    raise RuntimeError(
                                        "Warm-up validation failed"
                                    )

                                time.sleep(3)

                                for scenario in scenarios:

                                    name = scenario["name"]

                                    run_label = (
                                        f"{label}_{name}"
                                    )

                                    print(
                                        f"[MEASURE] {run_label}",
                                        flush=True,
                                    )

                                    result = run_scenario(
                                        bm,
                                        scenario,
                                        processes,
                                        redis_process,
                                        output,
                                        run_label,
                                    )

                                    result.update({
                                        "version": version,

                                        "repetition":
                                            repetition,

                                        "label": run_label,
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
                                        result_path,
                                        evidence,
                                    )

                                    print(
                                        "[RESULT]",
                                        json.dumps({
                                            "label": run_label,

                                            "offered_rps":
                                                result["total"]
                                                ["offered_rps"],

                                            "success_rps":
                                                result["total"]
                                                ["successful_rps"],

                                            "http_429":
                                                result["total"]
                                                ["throttled_requests"],

                                            "unexpected_errors":
                                                result["total"]
                                                ["unexpected_errors"],

                                            "client_drops":
                                                result["total"]
                                                ["client_dropped_requests"],

                                            "progress":
                                                f"{len(evidence['results'])}/30",
                                        }),
                                        flush=True,
                                    )

                                    # Refill buckets between
                                    # independent scenarios.
                                    # Recovery follows overload
                                    # without additional sleep.
                                    if name not in (
                                        "global_overload",
                                        "recovery",
                                    ):

                                        time.sleep(3)

                finally:

                    bm.drop_database(database)

    finally:

        bm.drop_database(template)

    evidence["completed"] = (
        len(evidence["results"]) == 30
    )

    write_json(
        result_path,
        evidence,
    )

    print(
        "GSS-30 EVALUATION COMPLETE",
        flush=True,
    )


if __name__ == "__main__":
    main()
