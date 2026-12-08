import argparse
import asyncio
import json
import os
import statistics
import socket
import threading
import time

from pathlib import Path

import aiohttp
from contextlib import contextmanager


BASELINE_COMMIT = (
    "852aa6e05965787a4a9bf0bd926771f13ee85231"
)

IMPLEMENTATION_COMMIT = (
    "a66b05c64895a9a7b29aad4f836c68807631ef55"
)

HELPER_HASH = (
    "eaf6372290cc6fca40f185ff9c06cc39df"
    "9fe719a1fbbd8376b63ac0408449e2"
)

BASELINE_HASHES = {

    "backend.jar":
        "76e02feacbcacde12bd8be6ce1b0a4e468b9c4e316590af19aba393b7097901d",

    "gateway.jar":
        "a0a08c09f02aafa10a59410d2b319b00caa7adb35dea54c6ec789e139a9fccdf",

    "benchmark.py":
        "6992886d36aff9465e084fd2c350c5c9e5d9e918120dba388dd3c28f12e499f5",
}

VERSIONS = (
    "baseline",
    "bulkhead",
)

SCENARIOS = (
    "minio",
    "livekit",
)

REPETITIONS = 3

WORKER_THREADS = 24

BURST_SIZE = 48

PERMITS = 4

CONTROL_REQUESTS = 16

CONTROL_INTERVAL = 0.5

REQUEST_TIMEOUT = 60


def load_module(path):

    import importlib.util

    spec = importlib.util.spec_from_file_location(
        path.stem,
        path,
    )

    module = importlib.util.module_from_spec(
        spec
    )

    spec.loader.exec_module(module)

    return module


def read_json(path):

    return json.loads(
        path.read_text(
            encoding="utf-8-sig"
        )
    )


@contextmanager
def application_environment(
    helper,
    bm,
    version,
):

    with helper.application_environment(
        bm,
        "baseline",
    ):

        previous = os.environ.get(
            "SPRING_APPLICATION_JSON"
        )

        os.environ[
            "SPRING_APPLICATION_JSON"
        ] = json.dumps({

            "server": {

                "tomcat": {

                    "threads": {

                        "max": WORKER_THREADS,

                        "min-spare": 4,
                    }
                }
            },

            "app": {

                "bulkhead": {

                    "enabled":
                        version == "bulkhead",

                    "minio-permits": PERMITS,

                    "livekit-permits": PERMITS,
                }
            }
        })

        try:

            yield

        finally:

            if previous is None:

                os.environ.pop(
                    "SPRING_APPLICATION_JSON",
                    None,
                )

            else:

                os.environ[
                    "SPRING_APPLICATION_JSON"
                ] = previous


async def request(
    session,
    bm,
    helper,
    dataset,
    endpoint,
    phase,
    role,
    scheduled,
    clock,
):

    await asyncio.sleep(

        max(

            0,

            clock + scheduled
            - time.perf_counter(),
        )
    )

    started = time.perf_counter()

    row = {

        "endpoint": endpoint,

        "phase": phase,

        "role": role,

        "scheduled_seconds": scheduled,

        "dispatch_delay_ms": round(

            (
                started - clock - scheduled
            ) * 1000,

            3,
        ),

        "status": 0,

        "valid": False,

        "bulkhead_rejected": False,

        "bulkhead_dependency": None,

        "retry_after": None,

        "error": None,
    }

    headers = {}

    if endpoint != "avatar":

        headers["Authorization"] = (
            f"Bearer {dataset['token']}"
        )

    try:

        async with session.get(

            bm.BASE_URL
            + dataset["paths"][endpoint],

            headers=headers,

        ) as response:

            row["status"] = response.status

            row["retry_after"] = (
                response.headers.get(
                    "Retry-After"
                )
            )

            row["bulkhead_dependency"] = (
                response.headers.get(
                    "X-GSS-Bulkhead"
                )
            )

            body = await response.read()

            row["bulkhead_rejected"] = (

                response.status == 503

                and row[
                    "bulkhead_dependency"
                ] is not None
            )

            if response.status == 200:

                if endpoint == "avatar":

                    row["valid"] = (
                        body == helper.PNG
                    )

                elif endpoint == "profile":

                    payload = json.loads(body)

                    row["valid"] = (

                        payload["id"]
                        == dataset["user_id"]
                    )

                else:

                    payload = json.loads(body)

                    row["valid"] = any(

                        item["id"]
                        == dataset["room_id"]

                        and isinstance(
                            item.get(
                                "participants"
                            ),
                            list,
                        )

                        for item in payload
                    )

    except Exception as error:

        row["error"] = (
            type(error).__name__
        )

    row["latency_ms"] = round(

        (
            time.perf_counter()
            - started
        ) * 1000,

        3,
    )

    return row


def summarize(helper, rows):

    if not rows:

        return {}

    status_distribution = {}

    for row in rows:

        status = str(row["status"])

        status_distribution[status] = (

            status_distribution.get(
                status,
                0,
            ) + 1
        )

    rejected = [

        row for row in rows

        if row["bulkhead_rejected"]
    ]

    valid = [

        row for row in rows

        if row["valid"]
    ]

    return {

        "requests": len(rows),

        "valid_responses": len(valid),

        "valid_response_percent": round(

            len(valid)
            / len(rows) * 100,

            3,
        ),

        "bulkhead_rejections": len(rejected),

        "rejections_with_retry_after": sum(

            row["retry_after"] == "1"

            for row in rejected
        ),

        "client_errors": sum(

            row["error"] is not None

            for row in rows
        ),

        "status_distribution":
            status_distribution,

        "all_response_latency":

            helper.latency_statistics([

                row["latency_ms"]

                for row in rows
            ]),

        "valid_response_latency":

            helper.latency_statistics([

                row["latency_ms"]

                for row in valid
            ]),

        "rejection_latency":

            helper.latency_statistics([

                row["latency_ms"]

                for row in rejected
            ]),
    }


def summarize_scenario(
    helper,
    rows,
):

    return {

        phase: {

            endpoint: summarize(

                helper,

                [

                    row for row in rows

                    if row["phase"] == phase

                    and row["endpoint"]
                    == endpoint
                ],
            )

            for endpoint in (

                "avatar",

                "call_rooms",

                "profile",
            )
        }

        for phase in (

            "healthy",

            "outage",

            "recovery",
        )
    }


async def run_scenario(
    bm,
    helper,
    dataset,
    dependency,
    proxies,
):

    target = (

        "avatar"

        if dependency == "minio"

        else "call_rooms"
    )

    controls = [

        endpoint

        for endpoint in (

            "avatar",

            "call_rooms",

            "profile",
        )

        if endpoint != target
    ]

    rows = []

    timeout = aiohttp.ClientTimeout(
        total=REQUEST_TIMEOUT
    )

    connector = aiohttp.TCPConnector(
        limit=0
    )

    proxy_before = {
        name: proxy.snapshot()
        for name, proxy in proxies.items()
    }

    async with aiohttp.ClientSession(

        timeout=timeout,

        connector=connector,

    ) as session:

        async def sample_phase(phase):

            clock = time.perf_counter()

            return await asyncio.gather(*[

                request(

                    session,
                    bm,
                    helper,
                    dataset,
                    endpoint,
                    phase,

                    "target"

                    if endpoint == target

                    else "control",

                    second * 0.5,

                    clock,
                )

                for second in range(3)

                for endpoint in (

                    "avatar",

                    "call_rooms",

                    "profile",
                )
            ])

        rows.extend(
            await sample_phase("healthy")
        )

        proxies[dependency].set_fault(True)

        try:

            clock = time.perf_counter()

            tasks = [

                request(

                    session,
                    bm,
                    helper,
                    dataset,
                    target,
                    "outage",
                    "target",
                    0,
                    clock,
                )

                for _ in range(BURST_SIZE)
            ]

            tasks.extend([

                request(

                    session,
                    bm,
                    helper,
                    dataset,
                    endpoint,
                    "outage",
                    "control",

                    0.2
                    + index * CONTROL_INTERVAL,

                    clock,
                )

                for endpoint in controls

                for index in range(
                    CONTROL_REQUESTS
                )
            ])

            rows.extend(
                await asyncio.gather(*tasks)
            )

        finally:

            proxies[dependency].set_fault(
                False
            )

        rows.extend(
            await sample_phase("recovery")
        )

    proxy_after = {

        name: proxy.snapshot()

        for name, proxy in proxies.items()
    }

    proxy_counters = {

        name: {

            key: value
            - proxy_before[name].get(
                key,
                0,
            )

            for key, value
            in proxy_after[name].items()
        }

        for name in proxies
    }

    expected = (

        18

        + BURST_SIZE

        + len(controls)
        * CONTROL_REQUESTS
    )

    return {

        "scenario": dependency,

        "target_endpoint": target,

        "scheduled_requests": expected,

        "completed_client_observations":
            len(rows),

        "summary":

            summarize_scenario(
                helper,
                rows,
            ),

        "proxy_counters": proxy_counters,

        "requests": rows,
    }


def aggregate(helper, results):

    aggregated = []

    for version in VERSIONS:

        for scenario in SCENARIOS:

            selected = [

                result

                for result in results

                if result["version"] == version

                and result["scenario"]
                == scenario
            ]

            if not selected:
                continue

            rows = [

                row

                for result in selected

                for row in result["requests"]
            ]

            aggregated.append({

                "version": version,

                "scenario": scenario,

                "repetitions": len(selected),

                "summary":

                    summarize_scenario(
                        helper,
                        rows,
                    ),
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

        "--bulkhead",

        required=True,

        type=Path,
    )

    parser.add_argument(

        "--helper",

        required=True,

        type=Path,
    )

    parser.add_argument(

        "--output",

        required=True,

        type=Path,
    )

    parser.add_argument(

        "--pilot",

        action="store_true",
    )

    args = parser.parse_args()

    baseline = args.baseline.resolve()

    bulkhead = args.bulkhead.resolve()

    output = args.output.resolve()

    output.mkdir(
        parents=True,
        exist_ok=True,
    )

    result_path = output / "GSS-32.json"

    if result_path.exists():

        raise RuntimeError(
            "Output already exists"
        )

    bm = load_module(
        baseline / "benchmark.py"
    )

    helper = load_module(
        args.helper
    )

    # Prevent the proxy's small default
    # accept queue from becoming the bottleneck.
    helper.FaultProxy.request_queue_size = 128

    helper.FAULT_DELAY_SECONDS = 4

    # Allocate separate available proxy ports.
    with socket.socket() as minio_socket, socket.socket() as livekit_socket:

        minio_socket.bind(("127.0.0.1", 0))
        livekit_socket.bind(("127.0.0.1", 0))

        helper.MINIO_PROXY_PORT = minio_socket.getsockname()[1]
        helper.LIVEKIT_PROXY_PORT = livekit_socket.getsockname()[1]

    print(
        "[PROXY PORTS]",
        "MinIO:", helper.MINIO_PROXY_PORT,
        "LiveKit:", helper.LIVEKIT_PROXY_PORT,
        flush=True,
    )

    manifests = {

        "baseline":
            read_json(
                baseline / "manifest.json"
            ),

        "bulkhead":
            read_json(
                bulkhead / "manifest.json"
            ),
    }

    assert (

        manifests["baseline"]["source_commit"]

        == BASELINE_COMMIT
    )

    assert (

        manifests["bulkhead"]["source_commit"]

        == IMPLEMENTATION_COMMIT
    )

    for name, expected in (
        BASELINE_HASHES.items()
    ):

        assert (

            bm.sha256(baseline / name)
            == expected

        ), name

    assert (

        bm.sha256(
            bulkhead / "backend.jar"
        )

        == manifests["bulkhead"][
            "backend_sha256"
        ]
    )

    assert (

        bm.sha256(Path(__file__))

        == manifests["bulkhead"][
            "runner_sha256"
        ]
    )

    assert (

        bm.sha256(args.helper)

        == HELPER_HASH
    )

    helper.check_dependency(
        helper.MINIO_PORT
    )

    helper.check_dependency(
        helper.LIVEKIT_PORT
    )

    print(
        "[PASS] Artifact hashes verified",
        flush=True,
    )

    backends = {

        "baseline":
            baseline / "backend.jar",

        "bulkhead":
            bulkhead / "backend.jar",
    }

    gateway = baseline / "gateway.jar"

    repetitions = (

        1 if args.pilot

        else REPETITIONS
    )

    expected_runs = (

        repetitions

        * len(VERSIONS)

        * len(SCENARIOS)
    )

    environment = {

        "pilot": args.pilot,

        "repetitions": repetitions,

        "shared_gateway": True,

        "worker_threads": WORKER_THREADS,

        "burst_size": BURST_SIZE,

        "permits_per_bulkhead": PERMITS,

        "fault_delay_seconds": 4,

        "proxy_ports": {
            "minio": helper.MINIO_PROXY_PORT,
            "livekit": helper.LIVEKIT_PROXY_PORT,
        },

        "control_requests_per_endpoint":
            CONTROL_REQUESTS,

        "control_interval_seconds":
            CONTROL_INTERVAL,

        "request_timeout_seconds":
            REQUEST_TIMEOUT,

        "runner_sha256":
            bm.sha256(Path(__file__)),

        "helper_sha256":
            bm.sha256(args.helper),

        "runner_commit":

            manifests["bulkhead"][
                "runner_commit"
            ],

        "fault_model":

            "Delayed HTTP 503 through "
            "GSS-31 fault proxies",

        "pattern_reference":

            "https://learn.microsoft.com/"
            "en-us/azure/architecture/"
            "patterns/bulkhead",

        "versions": {},
    }

    runtime = Path(
        "/kaggle/working/gss31-runtime/"
        "environment.txt"
    )

    if runtime.exists():

        environment[
            "dependency_environment"
        ] = runtime.read_text(
            encoding="utf-8"
        )

    for version in VERSIONS:

        manifest = manifests[version]

        manifest["gateway_sha256"] = (
            BASELINE_HASHES["gateway.jar"]
        )

        environment["versions"][version] = (
            bm.collect_environment(

                backends[version],

                gateway,

                manifest,
            )
        )

    evidence = {

        "task": "GSS-32",

        "pattern": "Bulkhead",

        "completed": False,

        "expected_runs": expected_runs,

        "environment": environment,

        "results": [],

        "aggregated": [],
    }

    helper.write_json(
        result_path,
        evidence,
    )

    for repetition in range(
        1,
        repetitions + 1,
    ):

        order = (

            VERSIONS

            if repetition % 2 == 1

            else tuple(reversed(VERSIONS))
        )

        for version in order:

            for scenario in SCENARIOS:

                label = (

                    f"{version}_"

                    f"rep{repetition}_"

                    f"{scenario}"
                )

                database = (

                    f"gss_bench_{bm.RUN_ID}_"

                    f"{version[:3]}_"

                    f"{repetition}_"

                    f"{scenario[:3]}"
                )

                bm.create_database(database)

                try:

                    with helper.fault_proxies() as proxies:

                        with application_environment(
                            helper,
                            bm,
                            version,
                        ):

                            with bm.application(

                                backends[version],

                                gateway,

                                database,

                                output,

                                label,

                            ) as processes:

                                dataset = (
                                    helper.seed_case(bm)
                                )

                                stop = threading.Event()

                                samples = []

                                monitor = threading.Thread(

                                    target=bm.resource_sampler,

                                    args=(
                                        processes,
                                        stop,
                                        samples,
                                    ),

                                    daemon=True,
                                )

                                monitor.start()

                                try:

                                    print(

                                        "[MEASURE]",

                                        label,

                                        flush=True,
                                    )

                                    result = asyncio.run(

                                        run_scenario(

                                            bm,

                                            helper,

                                            dataset,

                                            scenario,

                                            proxies,
                                        )
                                    )

                                finally:

                                    stop.set()

                                    monitor.join()

                                result[
                                    "resource_samples"
                                ] = samples

                                if samples:

                                    result[
                                        "resource_summary"
                                    ] = {

                                        key: {

                                            "mean":

                                                statistics.mean([

                                                    sample[key]

                                                    for sample
                                                    in samples
                                                ]),

                                            "peak":

                                                max([

                                                    sample[key]

                                                    for sample
                                                    in samples
                                                ]),
                                        }

                                        for key
                                        in samples[0]
                                    }

                finally:

                    bm.drop_database(database)

                result.update({

                    "label": label,

                    "version": version,

                    "repetition": repetition,
                })

                evidence["results"].append(
                    result
                )

                evidence["aggregated"] = (
                    aggregate(

                        helper,

                        evidence["results"],
                    )
                )

                helper.write_json(
                    result_path,
                    evidence,
                )

                target = result[
                    "target_endpoint"
                ]

                summary = result[
                    "summary"
                ]["outage"][target]

                print(

                    "[RESULT]",

                    label,

                    "rejected=",

                    summary[
                        "bulkhead_rejections"
                    ],

                    "progress=",

                    f"{len(evidence['results'])}"
                    f"/{expected_runs}",

                    flush=True,
                )

    evidence["completed"] = (

        len(evidence["results"])
        == expected_runs

        and all(

            row["scheduled_requests"]

            == row[
                "completed_client_observations"
            ]

            for row in evidence["results"]
        )
    )

    helper.write_json(
        result_path,
        evidence,
    )

    print(
        "[COMPLETE] GSS-32",
        flush=True,
    )

    print(
        "[OUTPUT]",
        result_path,
        flush=True,
    )


if __name__ == "__main__":

    main()
