"""
GSS-31 - Independent Circuit Breaker evaluation.

Versions:
    baseline: frozen Phase 1 artifacts
    timeout_only: GSS-31 backend with breaker disabled
    circuit_breaker: GSS-31 backend with breaker enabled

All versions use the same frozen Phase 1 gateway.

Scenarios:
    minio_outage
    livekit_outage

Requires:
    PostgreSQL 16
    Java
    MinIO listening on localhost:9000
    LiveKit listening on localhost:7880
    aiohttp, requests, psutil

Run in an isolated benchmark environment only.
"""

import argparse
import asyncio
import base64
import importlib.util
import json
import math
import os
import select
import socket
import socketserver
import statistics
import threading
import time

from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import aiohttp


BASELINE_COMMIT = (
    "852aa6e05965787a4a9bf0bd926771f13ee85231"
)

IMPLEMENTATION_COMMIT = (
    "b4f72753ff2d3bd83313cb4b25eaf098b51a0a77"
)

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

REPETITIONS = 3

HEALTHY_SECONDS = 8
OUTAGE_SECONDS = 35
RECOVERY_SECONDS = 25

TOTAL_SECONDS = (
    HEALTHY_SECONDS
    + OUTAGE_SECONDS
    + RECOVERY_SECONDS
)

FAULT_DELAY_SECONDS = 4

REQUEST_TIMEOUT_SECONDS = 20

MINIO_PORT = 9000
LIVEKIT_PORT = 7880

MINIO_PROXY_PORT = 19000
LIVEKIT_PROXY_PORT = 17880

VERSIONS = (
    "baseline",
    "timeout_only",
    "circuit_breaker",
)

SCENARIOS = (
    "minio_outage",
    "livekit_outage",
)

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwC"
    "AAAAC0lEQVR42mP8/x8AAwMCAO+jXWQAAAAASUVORK5CYII="
)


def utc_now():

    return datetime.now(
        timezone.utc
    ).isoformat()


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
        path.read_text(
            encoding="utf-8-sig"
        )
    )


def write_json(path, data):

    temporary = path.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(
            data,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    temporary.replace(path)


def percentile(values, percent):

    if not values:
        return None

    ordered = sorted(values)

    index = max(
        0,
        math.ceil(
            len(ordered) * percent / 100
        ) - 1,
    )

    return round(
        ordered[index],
        3,
    )


def latency_statistics(values):

    if not values:

        return {
            "mean_ms": None,
            "p50_ms": None,
            "p95_ms": None,
            "p99_ms": None,
            "max_ms": None,
        }

    return {
        "mean_ms": round(
            statistics.mean(values),
            3,
        ),

        "p50_ms": percentile(
            values,
            50,
        ),

        "p95_ms": percentile(
            values,
            95,
        ),

        "p99_ms": percentile(
            values,
            99,
        ),

        "max_ms": round(
            max(values),
            3,
        ),
    }


class ProxyHandler(
    socketserver.BaseRequestHandler
):

    def handle(self):

        proxy = self.server

        client = self.request

        upstream = None

        with proxy.lock:

            faulty = proxy.fault_enabled

            proxy.active[client] = faulty

            proxy.counters[
                "fault_connections"
                if faulty
                else "healthy_connections"
            ] += 1

        try:

            if faulty:

                self.inject_fault(
                    client,
                    proxy,
                )

                return

            upstream = socket.create_connection(
                (
                    "127.0.0.1",
                    proxy.upstream_port,
                ),
                timeout=5,
            )

            client.settimeout(5)

            upstream.settimeout(5)

            sockets = [
                client,
                upstream,
            ]

            while True:

                ready, _, errors = select.select(
                    sockets,
                    [],
                    sockets,
                    0.5,
                )

                if errors:
                    return

                for source in ready:

                    data = source.recv(
                        65536
                    )

                    if not data:
                        return

                    target = (
                        upstream
                        if source is client
                        else client
                    )

                    target.sendall(data)

        except (
            OSError,
            ValueError,
        ):

            with proxy.lock:

                proxy.counters[
                    "connection_errors"
                ] += 1

        finally:

            with proxy.lock:

                proxy.active.pop(
                    client,
                    None,
                )

            if upstream is not None:

                upstream.close()

    @staticmethod
    def inject_fault(client, proxy):

        client.settimeout(5)

        incoming = client.recv(
            65536
        )

        if not incoming:
            return

        with proxy.lock:

            proxy.counters[
                "fault_requests_observed"
            ] += 1

        time.sleep(
            FAULT_DELAY_SECONDS
        )

        response = (
            b"HTTP/1.1 503 Service Unavailable\r\n"
            b"Content-Length: 0\r\n"
            b"Connection: close\r\n"
            b"\r\n"
        )

        try:

            client.sendall(response)

            with proxy.lock:

                proxy.counters[
                    "fault_responses_sent"
                ] += 1

        except OSError:

            with proxy.lock:

                proxy.counters[
                    "fault_response_send_errors"
                ] += 1


class FaultProxy(
    socketserver.ThreadingTCPServer
):

    allow_reuse_address = True

    daemon_threads = True

    block_on_close = False

    def __init__(
        self,
        port,
        upstream_port,
    ):

        self.upstream_port = (
            upstream_port
        )

        self.lock = threading.Lock()

        self.fault_enabled = False

        self.active = {}

        self.counters = Counter()

        super().__init__(
            (
                "127.0.0.1",
                port,
            ),
            ProxyHandler,
        )

    def set_fault(self, enabled):

        with self.lock:

            previous = self.fault_enabled

            self.fault_enabled = (
                enabled
            )

            connections = [

                client

                for client, was_faulty
                in self.active.items()

                if not was_faulty
            ]

        # Existing healthy connections must not
        # bypass the injected failure.
        if enabled and not previous:

            for client in connections:

                try:

                    client.shutdown(
                        socket.SHUT_RDWR
                    )

                except OSError:
                    pass

    def snapshot(self):

        with self.lock:

            return dict(
                self.counters
            )


@contextmanager
def fault_proxies():

    minio = FaultProxy(
        MINIO_PROXY_PORT,
        MINIO_PORT,
    )

    try:

        livekit = FaultProxy(
            LIVEKIT_PROXY_PORT,
            LIVEKIT_PORT,
        )

    except Exception:

        minio.server_close()

        raise

    proxies = {
        "minio": minio,
        "livekit": livekit,
    }

    threads = []

    try:

        for proxy in proxies.values():

            thread = threading.Thread(
                target=proxy.serve_forever,
                daemon=True,
            )

            thread.start()

            threads.append(thread)

        yield proxies

    finally:

        for proxy in proxies.values():

            proxy.set_fault(False)

            proxy.shutdown()

            proxy.server_close()

        for thread in threads:

            thread.join(
                timeout=5
            )


@contextmanager
def application_environment(
    bm,
    version,
):

    enabled = (
        version == "circuit_breaker"
    )

    spring_json = {

        "app": {

            "resilience": {

                "circuit-breaker": {

                    "enabled": enabled,
                }
            }
        }
    }

    settings = {

        "SPRING_APPLICATION_JSON":
            json.dumps(spring_json),

        "MINIO_ENDPOINT":
            (
                "http://127.0.0.1:"
                f"{MINIO_PROXY_PORT}"
            ),

        "MINIO_ACCESS_KEY":
            "minioadmin",

        "MINIO_SECRET_KEY":
            "minioadmin",

        "MINIO_BUCKET":
            f"gss-cb-{bm.RUN_ID}",

        "LIVEKIT_INTERNAL_URL":
            (
                "http://127.0.0.1:"
                f"{LIVEKIT_PROXY_PORT}"
            ),

        "LIVEKIT_PUBLIC_URL":
            "ws://127.0.0.1:7880",

        "LIVEKIT_API_KEY":
            "devkey",

        "LIVEKIT_API_SECRET":
            "secret",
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

                os.environ.pop(
                    key,
                    None,
                )

            else:

                os.environ[key] = value


def seed_case(bm):

    with bm.new_session() as session:

        user = bm.api(
            session,
            "POST",
            "/api/auth/register",
            expected=201,
            payload={
                "username": "cb_benchmark_user",

                "email":
                    "cb_benchmark@example.com",

                "password":
                    bm.PASSWORD,
            },
        )

        login = bm.api(
            session,
            "POST",
            "/api/auth/login",
            payload={

                "email":
                    "cb_benchmark@example.com",

                "password":
                    bm.PASSWORD,
            },
        )

        token = login[
            "accessToken"
        ]

        uploaded = session.patch(

            bm.BASE_URL
            + "/api/users/me/avatar",

            headers={

                "Authorization":
                    f"Bearer {token}",
            },

            files={

                "file": (
                    "avatar.png",
                    PNG,
                    "image/png",
                )
            },

            timeout=30,
        )

        if uploaded.status_code != 200:

            raise RuntimeError(
                "Avatar seed failed: "
                f"{uploaded.status_code}"
            )

        avatar_path = (
            f"/api/users/{user['id']}/avatar"
        )

        avatar = session.get(

            bm.BASE_URL
            + avatar_path,

            timeout=15,
        )

        if (
            avatar.status_code != 200
            or avatar.content != PNG
        ):

            raise RuntimeError(
                "Seed avatar integrity check failed"
            )

        group = bm.api(
            session,
            "POST",
            "/api/groups",
            expected=201,
            token=token,

            payload={

                "name":
                    "GSS-31 Benchmark Group",

                "description":
                    "Circuit breaker evaluation",

                "visibility":
                    "PRIVATE",
            },
        )

        rooms_path = (
            f"/api/groups/{group['id']}"
            "/call-rooms"
        )

        room = bm.api(
            session,
            "POST",
            rooms_path,
            expected=201,
            token=token,

            payload={
                "name": "Benchmark Room",
            },
        )

        rooms = bm.api(
            session,
            "GET",
            rooms_path,
            token=token,
        )

        if not any(

            item["id"] == room["id"]

            for item in rooms
        ):

            raise RuntimeError(
                "Call room seed failed"
            )

    return {

        "user_id": user["id"],

        "token": token,

        "room_id": room["id"],

        "paths": {

            "avatar":
                avatar_path,

            "call_rooms":
                rooms_path,

            "profile":
                "/api/users/me/profile",
        },
    }


def phase_at(elapsed):

    if elapsed < HEALTHY_SECONDS:

        return "healthy"

    if elapsed < (
        HEALTHY_SECONDS
        + OUTAGE_SECONDS
    ):

        return "outage"

    if elapsed < TOTAL_SECONDS:

        return "recovery"

    return "drain"


async def measure_request(
    session,
    base_url,
    dataset,
    endpoint,
    role,
    scheduled,
    clock,
):

    started = (
        time.perf_counter()
    )

    row = {

        "endpoint":
            endpoint,

        "role":
            role,

        "phase":
            phase_at(scheduled),

        "scheduled_seconds":
            scheduled,

        "started_seconds":
            round(
                started - clock,
                6,
            ),

        "dispatch_delay_ms":
            round(
                (
                    started
                    - clock
                    - scheduled
                ) * 1000,
                3,
            ),

        "status": 0,

        "valid": False,

        "circuit_rejected": False,

        "retry_after": None,

        "empty_participants": None,

        "error": None,
    }

    headers = {}

    if endpoint != "avatar":

        headers["Authorization"] = (
            f"Bearer {dataset['token']}"
        )

    try:

        async with session.get(

            base_url
            + dataset["paths"][endpoint],

            headers=headers,

        ) as response:

            row["status"] = (
                response.status
            )

            row["retry_after"] = (
                response.headers.get(
                    "Retry-After"
                )
            )

            body = await response.read()

            if endpoint == "avatar":

                if response.status == 200:

                    row["valid"] = (
                        body == PNG
                    )

                elif response.status == 503:

                    row["circuit_rejected"] = (

                        b"circuit is open"
                        in body.lower()
                    )

            elif (
                endpoint == "profile"
                and response.status == 200
            ):

                payload = json.loads(body)

                row["valid"] = (

                    payload["id"]
                    == dataset["user_id"]
                )

            elif (
                endpoint == "call_rooms"
                and response.status == 200
            ):

                payload = json.loads(body)

                target = next(
                    (
                        item

                        for item in payload

                        if item["id"]
                        == dataset["room_id"]
                    ),
                    None,
                )

                row["valid"] = (
                    target is not None
                    and isinstance(
                        target.get(
                            "participants"
                        ),
                        list,
                    )
                )

                if row["valid"]:

                    row["empty_participants"] = (
                        target["participants"]
                        == []
                    )

    except (
        aiohttp.ClientError,
        asyncio.TimeoutError,
        ValueError,
        KeyError,
        TypeError,
    ) as exception:

        row["error"] = (
            type(exception).__name__
        )

    finished = time.perf_counter()

    row["latency_ms"] = round(

        (
            finished - started
        ) * 1000,

        3,
    )

    row["finished_seconds"] = round(

        finished - clock,

        6,
    )

    row["completion_phase"] = (
        phase_at(
            finished - clock
        )
    )

    row["cross_phase"] = (

        row["phase"]
        != row["completion_phase"]
    )

    return row


def summarize_rows(rows):

    valid = [

        row

        for row in rows

        if row["valid"]
    ]

    rejected = [

        row

        for row in rows

        if row["circuit_rejected"]
    ]

    errors = Counter(

        row["error"]

        for row in rows

        if row["error"]
    )

    return {

        "requests":
            len(rows),

        "valid_responses":
            len(valid),

        "valid_response_percent":

            round(
                len(valid)
                * 100
                / len(rows),
                3,
            )

            if rows else None,

        "http_503":

            sum(

                row["status"] == 503

                for row in rows
            ),

        "http_503_with_retry_after":

            sum(

                row["status"] == 503

                and str(
                    row["retry_after"]
                ).isdigit()

                for row in rows
            ),

        "client_errors":
            dict(errors),

        "explicit_circuit_rejections":
            len(rejected),

        "empty_participant_responses":

            sum(

                row["empty_participants"]
                is True

                for row in rows
            ),

        "cross_phase_completions":

            sum(

                row["cross_phase"]

                for row in rows
            ),

        "status_distribution":

            dict(
                Counter(

                    str(row["status"])

                    for row in rows
                )
            ),

        "all_response_latency":

            latency_statistics(
                [
                    row["latency_ms"]

                    for row in rows
                ]
            ),

        "valid_response_latency":

            latency_statistics(
                [
                    row["latency_ms"]

                    for row in valid
                ]
            ),

        "circuit_rejection_latency":

            latency_statistics(
                [
                    row["latency_ms"]

                    for row in rejected
                ]
            ),

        "dispatch_delay":

            latency_statistics(
                [
                    row["dispatch_delay_ms"]

                    for row in rows
                ]
            ),
    }


def summarize_scenario(rows):

    result = {}

    for phase in (

        "healthy",
        "outage",
        "recovery",
    ):

        result[phase] = {}

        for endpoint in (

            "avatar",
            "call_rooms",
            "profile",
        ):

            selected = [

                row

                for row in rows

                if row["phase"] == phase

                and row["endpoint"]
                == endpoint
            ]

            result[phase][endpoint] = (
                summarize_rows(selected)
            )

    return result


def proxy_snapshots(proxies):

    return {

        name: proxy.snapshot()

        for name, proxy
        in proxies.items()
    }


def counter_difference(
    before,
    after,
):

    return {

        name: {

            key:

                value

                - before.get(
                    name,
                    {},
                ).get(key, 0)

            for key, value

            in counters.items()
        }

        for name, counters

        in after.items()
    }


async def run_scenario(
    bm,
    dataset,
    scenario,
    proxies,
):

    target_name = (

        "minio"

        if scenario == "minio_outage"

        else "livekit"
    )

    target_endpoint = (

        "avatar"

        if target_name == "minio"

        else "call_rooms"
    )

    target_proxy = proxies[
        target_name
    ]

    phase_events = []

    tasks = []

    before = proxy_snapshots(
        proxies
    )

    timeout = aiohttp.ClientTimeout(
        total=REQUEST_TIMEOUT_SECONDS
    )

    connector = aiohttp.TCPConnector(
        limit=100
    )

    started_at = utc_now()

    clock = time.perf_counter()

    try:

        async with aiohttp.ClientSession(

            timeout=timeout,

            connector=connector,

            trust_env=False,

        ) as session:

            for tick in range(
                TOTAL_SECONDS
            ):

                delay = (

                    clock
                    + tick
                    - time.perf_counter()
                )

                if delay > 0:

                    await asyncio.sleep(
                        delay
                    )

                if tick == HEALTHY_SECONDS:

                    target_proxy.set_fault(
                        True
                    )

                    phase_events.append({

                        "event":
                            "fault_enabled",

                        "utc":
                            utc_now(),

                        "elapsed_seconds":
                            round(
                                time.perf_counter()
                                - clock,
                                6,
                            ),

                        "proxy_counters":
                            proxy_snapshots(
                                proxies
                            ),
                    })

                    print(
                        f"[FAULT ON] {target_name}",
                        flush=True,
                    )

                elif tick == (
                    HEALTHY_SECONDS
                    + OUTAGE_SECONDS
                ):

                    target_proxy.set_fault(
                        False
                    )

                    phase_events.append({

                        "event":
                            "fault_disabled",

                        "utc":
                            utc_now(),

                        "elapsed_seconds":
                            round(
                                time.perf_counter()
                                - clock,
                                6,
                            ),

                        "proxy_counters":
                            proxy_snapshots(
                                proxies
                            ),
                    })

                    print(
                        f"[FAULT OFF] {target_name}",
                        flush=True,
                    )

                for endpoint in (

                    "avatar",
                    "call_rooms",
                    "profile",
                ):

                    role = (

                        "target"

                        if endpoint
                        == target_endpoint

                        else "control"
                    )

                    task = asyncio.create_task(

                        measure_request(
                            session,
                            bm.BASE_URL,
                            dataset,
                            endpoint,
                            role,
                            tick,
                            clock,
                        )
                    )

                    tasks.append(task)

            delay = (

                clock

                + TOTAL_SECONDS

                - time.perf_counter()
            )

            if delay > 0:

                await asyncio.sleep(delay)

            rows = await asyncio.gather(
                *tasks
            )

    finally:

        target_proxy.set_fault(
            False
        )

    after = proxy_snapshots(
        proxies
    )

    recovery_start = (

        HEALTHY_SECONDS
        + OUTAGE_SECONDS
    )

    recovered = [

        row

        for row in rows

        if row["role"] == "target"

        and row["phase"] == "recovery"

        and row["valid"]
    ]

    first_valid_ms = None

    if recovered:

        first_valid_ms = round(

            (
                min(

                    row["finished_seconds"]

                    for row in recovered
                )

                - recovery_start
            ) * 1000,

            3,
        )

    return {

        "scenario":
            scenario,

        "started_at":
            started_at,

        "finished_at":
            utc_now(),

        "target_dependency":
            target_name,

        "target_endpoint":
            target_endpoint,

        "scheduled_requests":
            TOTAL_SECONDS * 3,

        "completed_client_observations":
            len(rows),

        "measurement_window_seconds":
            TOTAL_SECONDS,

        "elapsed_with_drain_seconds":
            round(
                time.perf_counter()
                - clock,
                3,
            ),

        "phase_events":
            phase_events,

        "proxy_counters":
            counter_difference(
                before,
                after,
            ),

        "first_valid_recovery_response_ms":
            first_valid_ms,

        "recovery_response_scope":

            "persisted room response; "
            "does not prove participant "
            "presence restoration"

            if target_name == "livekit"

            else "verified original avatar bytes",

        "summary":
            summarize_scenario(
                rows
            ),

        "requests":
            rows,
    }


def aggregate(results):

    aggregated = []

    for scenario in SCENARIOS:

        for version in VERSIONS:

            selected = [

                item

                for item in results

                if item["scenario"] == scenario

                and item["version"] == version
            ]

            if not selected:
                continue

            rows = [

                row

                for item in selected

                for row in item["requests"]
            ]

            recovery_values = [

                item[
                    "first_valid_recovery_response_ms"
                ]

                for item in selected

                if item[
                    "first_valid_recovery_response_ms"
                ] is not None
            ]

            aggregated.append({

                "scenario":
                    scenario,

                "version":
                    version,

                "repetitions":
                    len(selected),

                "total_requests":
                    len(rows),

                "summary":
                    summarize_scenario(
                        rows
                    ),

                "mean_first_valid_recovery_ms":

                    round(
                        statistics.mean(
                            recovery_values
                        ),
                        3,
                    )

                    if recovery_values
                    else None,

                "repetitions_with_valid_recovery":
                    len(recovery_values),
            })

    return aggregated


def check_dependency(port):

    try:

        with socket.create_connection(
            (
                "127.0.0.1",
                port,
            ),
            timeout=3,
        ):

            pass

    except OSError as exception:

        raise RuntimeError(
            f"Dependency unavailable on port {port}"
        ) from exception


def collect_state_events(path):

    if not path.exists():
        return []

    return [

        line

        for line in path.read_text(
            encoding="utf-8",
            errors="replace",
        ).splitlines()

        if "CB_STATE" in line
    ]


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--baseline",
        required=True,
        type=Path,
    )

    parser.add_argument(
        "--circuit-breaker",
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

    circuit = (
        args.circuit_breaker.resolve()
    )

    output = args.output.resolve()

    output.mkdir(
        parents=True,
        exist_ok=True,
    )

    result_path = (
        output / "GSS-31.json"
    )

    if result_path.exists():

        raise RuntimeError(
            "Output already contains GSS-31.json. "
            "Use a new output directory."
        )

    bm = load_module(
        baseline / "benchmark.py"
    )

    baseline_manifest = read_json(
        baseline / "manifest.json"
    )

    circuit_manifest = read_json(
        circuit / "manifest.json"
    )

    if baseline_manifest[
        "source_commit"
    ] != BASELINE_COMMIT:

        raise RuntimeError(
            "Incorrect Phase 1 source commit"
        )

    if circuit_manifest[
        "source_commit"
    ] != IMPLEMENTATION_COMMIT:

        raise RuntimeError(
            "Incorrect GSS-31 source commit"
        )

    baseline_backend = (
        baseline / "backend.jar"
    )

    gateway = (
        baseline / "gateway.jar"
    )

    circuit_backend = (
        circuit / "backend.jar"
    )

    for path, expected in [

        (
            baseline_backend,
            BASELINE_BACKEND_HASH,
        ),

        (
            gateway,
            BASELINE_GATEWAY_HASH,
        ),

        (
            baseline / "benchmark.py",
            BASELINE_BENCHMARK_HASH,
        ),

        (
            circuit_backend,
            circuit_manifest[
                "backend_sha256"
            ],
        ),

        (
            Path(__file__),
            circuit_manifest[
                "runner_sha256"
            ],
        ),
    ]:

        actual = bm.sha256(path)

        if actual != expected:

            raise RuntimeError(
                f"Artifact hash mismatch: {path}"
            )

    print(
        "[PASS] Artifact hashes verified",
        flush=True,
    )

    check_dependency(
        MINIO_PORT
    )

    check_dependency(
        LIVEKIT_PORT
    )

    circuit_manifest[
        "gateway_sha256"
    ] = BASELINE_GATEWAY_HASH

    repetitions = (
        1 if args.pilot else REPETITIONS
    )

    expected_runs = (

        repetitions

        * len(VERSIONS)

        * len(SCENARIOS)
    )

    backends = {

        "baseline":
            baseline_backend,

        "timeout_only":
            circuit_backend,

        "circuit_breaker":
            circuit_backend,
    }

    environment = {

        "pilot":
            args.pilot,

        "repetitions":
            repetitions,

        "shared_gateway":
            True,

        "runner_sha256":
            bm.sha256(
                Path(__file__)
            ),

        "healthy_seconds":
            HEALTHY_SECONDS,

        "outage_seconds":
            OUTAGE_SECONDS,

        "recovery_seconds":
            RECOVERY_SECONDS,

        "fault_delay_seconds":
            FAULT_DELAY_SECONDS,

        "request_timeout_seconds":
            REQUEST_TIMEOUT_SECONDS,

        "fault_model":
            (
                "Terminate existing healthy "
                "connections at outage onset. "
                "New faulty connections receive "
                "HTTP 503 after a fixed delay."
            ),

        "proxy_counter_scope":
            (
                "TCP connections and observed "
                "fault traffic, not exact "
                "application-level call counts."
            ),

        "workload":
            {

                "model":
                    "fixed-rate open-loop",

                "avatar_get_rps":
                    1,

                "call_rooms_get_rps":
                    1,

                "profile_get_rps":
                    1,
            },

        "dataset":
            {

                "users":
                    1,

                "groups":
                    1,

                "call_rooms":
                    1,

                "avatar_bytes":
                    len(PNG),

                "active_livekit_participants":
                    0,
            },

        "pattern_reference":
            (
                "https://learn.microsoft.com/"
                "en-us/azure/architecture/"
                "patterns/circuit-breaker"
            ),

        "circuit_breaker_configuration":
            {

                "sliding_window_size":
                    10,

                "minimum_number_of_calls":
                    5,

                "failure_rate_threshold_percent":
                    50,

                "slow_call_duration_seconds":
                    2,

                "slow_call_rate_threshold_percent":
                    50,

                "open_duration_seconds":
                    10,

                "half_open_permitted_calls":
                    3,

                "half_open_max_wait_seconds":
                    15,

                "outbound_call_timeout_seconds":
                    3,
            },

        "versions": {},
    }

    for version in VERSIONS:

        manifest = (

            baseline_manifest

            if version == "baseline"

            else circuit_manifest
        )

        version_environment = (
            bm.collect_environment(

                backends[version],

                gateway,

                manifest,
            )
        )

        version_environment[
            "workload"
        ] = environment["workload"]

        version_environment[
            "circuit_breaker_enabled"
        ] = (

            version == "circuit_breaker"
        )

        environment["versions"][version] = (
            version_environment
        )

    evidence = {

        "task": "GSS-31",

        "pattern": "Circuit Breaker",

        "completed": False,

        "expected_runs":
            expected_runs,

        "environment":
            environment,

        "results": [],

        "aggregated": [],
    }

    write_json(
        result_path,
        evidence,
    )

    for repetition in range(
        1,
        repetitions + 1,
    ):

        # Rotate version order to reduce
        # systematic order bias.
        shift = (
            repetition - 1
        ) % len(VERSIONS)

        order = (

            VERSIONS[shift:]

            + VERSIONS[:shift]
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

                bm.create_database(
                    database
                )

                result = None

                try:

                    with fault_proxies() as proxies:

                        with application_environment(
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

                                dataset = seed_case(
                                    bm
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

                                print(
                                    f"[MEASURE] {label}",
                                    flush=True,
                                )

                                try:

                                    result = asyncio.run(

                                        run_scenario(
                                            bm,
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

                                                statistics.mean(
                                                    [

                                                        sample[key]

                                                        for sample
                                                        in samples
                                                    ]
                                                ),

                                            "peak":

                                                max(
                                                    [

                                                        sample[key]

                                                        for sample
                                                        in samples
                                                    ]
                                                ),
                                        }

                                        for key

                                        in samples[0]
                                    }

                finally:

                    bm.drop_database(
                        database
                    )

                if result is None:

                    raise RuntimeError(
                        f"Missing result: {label}"
                    )

                result.update({

                    "label":
                        label,

                    "version":
                        version,

                    "repetition":
                        repetition,

                    "circuit_breaker_events":

                        collect_state_events(
                            output
                            / f"{label}_backend.log"
                        ),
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

                        "label":
                            label,

                        "requests":
                            result[
                                "completed_client_observations"
                            ],

                        "state_events":

                            len(
                                result[
                                    "circuit_breaker_events"
                                ]
                            ),

                        "progress":

                            (
                                f"{len(evidence['results'])}"
                                f"/{expected_runs}"
                            ),
                    }),

                    flush=True,
                )

    evidence["completed"] = (

        len(evidence["results"])
        == expected_runs

        and all(

            result[
                "completed_client_observations"
            ]

            == result[
                "scheduled_requests"
            ]

            for result
            in evidence["results"]
        )
    )

    write_json(
        result_path,
        evidence,
    )

    print(
        "[COMPLETE] GSS-31 evaluation",
        flush=True,
    )

    print(
        f"[OUTPUT] {result_path}",
        flush=True,
    )


if __name__ == "__main__":

    main()
