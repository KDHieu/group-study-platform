import argparse
import importlib.util
import json
import os
import statistics
import threading
import time

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import requests


BASELINE_COMMIT = (
    "852aa6e05965787a4a9bf0bd926771f13ee85231"
)

IMPLEMENTATION_COMMIT = (
    "6e13bf384d9b5d3c157f2e5228bb09229a672200"
)

BASELINE_HASHES = {
    "backend.jar":
        "76e02feacbcacde12bd8be6ce1b0a4e468b9c4e316590af19aba393b7097901d",

    "gateway.jar":
        "a0a08c09f02aafa10a59410d2b319b00caa7adb35dea54c6ec789e139a9fccdf",

    "benchmark.py":
        "6992886d36aff9465e084fd2c350c5c9e5d9e918120dba388dd3c28f12e499f5",
}

HELPER_HASH = (
    "eaf6372290cc6fca40f185ff9c06cc39df"
    "9fe719a1fbbd8376b63ac0408449e2"
)

VERSIONS = ("baseline", "valet_key")

FILE_SIZES = (1, 5, 9)

CONCURRENCY = (1, 10)

REPETITIONS = 3

FILES_PER_WORKLOAD = 10

MIB = 1024 * 1024

CONTENT_TYPE = "audio/ogg"

DURATION_MS = 3000

REQUEST_TIMEOUT = 60


def load_module(path):

    spec = importlib.util.spec_from_file_location(
        path.stem,
        path,
    )

    module = importlib.util.module_from_spec(spec)

    spec.loader.exec_module(module)

    return module


def read_json(path):

    return json.loads(
        path.read_text(encoding="utf-8-sig")
    )


@contextmanager
def application_environment(
    bm,
    version,
    repetition,
):

    settings = {
        "MINIO_ENDPOINT": "http://127.0.0.1:9000",

        "MINIO_PUBLIC_ENDPOINT":
            "http://127.0.0.1:9000",

        "MINIO_ACCESS_KEY": "minioadmin",

        "MINIO_SECRET_KEY": "minioadmin",

        "MINIO_BUCKET":
            f"gss-vk-{bm.RUN_ID}-{version}-{repetition}"
            .replace("_", "-"),

        "LIVEKIT_INTERNAL_URL":
            "http://127.0.0.1:7880",

        "LIVEKIT_PUBLIC_URL":
            "ws://127.0.0.1:7880",

        "LIVEKIT_API_KEY": "devkey",

        "LIVEKIT_API_SECRET": "secret",

        "SPRING_SERVLET_MULTIPART_MAX_FILE_SIZE":
            "10MB",

        "SPRING_SERVLET_MULTIPART_MAX_REQUEST_SIZE":
            "12MB",

        "SPRING_APPLICATION_JSON": json.dumps({
            "spring": {
                "servlet": {
                    "multipart": {
                        "max-file-size": "10MB",
                        "max-request-size": "12MB",
                    }
                }
            }
        }),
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


def seed_case(bm):

    with bm.new_session() as session:

        user = bm.api(
            session,
            "POST",
            "/api/auth/register",
            expected=201,
            payload={
                "username": "valet_benchmark_user",
                "email": "valet_benchmark@example.com",
                "password": bm.PASSWORD,
            },
        )

        login = bm.api(
            session,
            "POST",
            "/api/auth/login",
            payload={
                "email": "valet_benchmark@example.com",
                "password": bm.PASSWORD,
            },
        )

        token = login["accessToken"]

        group = bm.api(
            session,
            "POST",
            "/api/groups",
            expected=201,
            token=token,
            payload={
                "name": "Valet Key Benchmark",
                "description": "GSS-33 media benchmark",
                "visibility": "PRIVATE",
            },
        )

    return {
        "token": token,
        "group_id": group["id"],
        "user_id": user["id"],
    }


def make_payload(size_mib):

    size = size_mib * MIB

    pattern = bytes(range(256))

    return b"OggS" + (
        pattern * ((size + 255) // 256)
    )[:size - 4]


def body_size(body):

    if body is None:
        return 0

    if isinstance(body, str):
        return len(body.encode("utf-8"))

    return len(body)


def new_row(index, operation, payload_size):

    return {
        "index": index,
        "operation": operation,
        "payload_bytes": payload_size,
        "valid": False,
        "error": None,
        "api_request_bytes": 0,
        "api_response_bytes": 0,
        "direct_request_bytes": 0,
        "direct_response_bytes": 0,
        "steps": [],
    }


def transfer_request(
    session,
    row,
    method,
    url,
    step,
    expected,
    direct=False,
    **kwargs,
):

    started = time.perf_counter()

    response = session.request(
        method,
        url,
        timeout=REQUEST_TIMEOUT,
        allow_redirects=False,
        **kwargs,
    )

    elapsed = (
        time.perf_counter() - started
    ) * 1000

    prefix = "direct" if direct else "api"

    request_bytes = body_size(
        response.request.body
    )

    response_bytes = len(response.content)

    row[prefix + "_request_bytes"] += request_bytes

    row[prefix + "_response_bytes"] += response_bytes

    row["steps"].append({
        "step": step,
        "status": response.status_code,
        "latency_ms": round(elapsed, 3),
        "request_bytes": request_bytes,
        "response_bytes": response_bytes,
    })

    if response.status_code != expected:

        raise RuntimeError(
            f"{step}: HTTP {response.status_code}"
        )

    return response


def upload(
    bm,
    version,
    dataset,
    payload,
    index,
):

    row = new_row(
        index,
        "upload",
        len(payload),
    )

    started = time.perf_counter()

    message_id = None

    base = (
        bm.BASE_URL
        + f"/api/groups/{dataset['group_id']}"
    )

    headers = {
        "Authorization": f"Bearer {dataset['token']}"
    }

    try:

        with requests.Session() as session:

            session.trust_env = False

            if version == "baseline":

                response = transfer_request(
                    session,
                    row,
                    "POST",
                    base + "/messages/audio",
                    "multipart_upload",
                    expected=201,
                    headers=headers,
                    data={
                        "durationMs": DURATION_MS,
                    },
                    files={
                        "audio": (
                            "benchmark.ogg",
                            payload,
                            CONTENT_TYPE,
                        ),
                    },
                )

            else:

                grant = transfer_request(
                    session,
                    row,
                    "POST",
                    base + "/messages/audio/uploads",
                    "issue_upload_grant",
                    expected=200,
                    headers=headers,
                    json={
                        "contentType": CONTENT_TYPE,
                        "size": len(payload),
                        "durationMs": DURATION_MS,
                    },
                ).json()

                if (
                    grant["method"] != "PUT"
                    or grant["expiresInSeconds"] != 120
                ):

                    raise RuntimeError(
                        "Invalid upload grant"
                    )

                transfer_request(
                    session,
                    row,
                    "PUT",
                    grant["url"],
                    "direct_put",
                    expected=200,
                    direct=True,
                    data=payload,
                    headers={
                        "Content-Type": CONTENT_TYPE,
                    },
                )

                response = transfer_request(
                    session,
                    row,
                    "POST",
                    base
                    + "/messages/audio/uploads/"
                    + grant["uploadId"]
                    + "/complete",
                    "verify_and_commit",
                    expected=201,
                    headers=headers,
                )

            message = response.json()

            if (
                message["type"] != "AUDIO"
                or message["durationMs"] != DURATION_MS
                or message["groupId"]
                != dataset["group_id"]
            ):

                raise RuntimeError(
                    "Invalid committed message"
                )

            message_id = message["id"]

            row["valid"] = True

    except Exception as error:

        row["error"] = (
            str(error)
            if isinstance(error, RuntimeError)
            else type(error).__name__
        )

    row["latency_ms"] = round(
        (time.perf_counter() - started) * 1000,
        3,
    )

    return row, message_id


def download(
    bm,
    version,
    dataset,
    payload,
    index,
    message_id,
):

    row = new_row(
        index,
        "download",
        len(payload),
    )

    started = time.perf_counter()

    if message_id is None:

        row["error"] = "Upload failed"

        row["latency_ms"] = 0

        return row

    url = (
        bm.BASE_URL
        + f"/api/groups/{dataset['group_id']}"
        + f"/messages/{message_id}/audio"
    )

    headers = {
        "Authorization": f"Bearer {dataset['token']}"
    }

    try:

        with requests.Session() as session:

            session.trust_env = False

            if version == "baseline":

                response = transfer_request(
                    session,
                    row,
                    "GET",
                    url,
                    "legacy_download",
                    expected=200,
                    headers=headers,
                )

            else:

                grant = transfer_request(
                    session,
                    row,
                    "GET",
                    url + "/download-url",
                    "issue_download_grant",
                    expected=200,
                    headers=headers,
                ).json()

                if (
                    grant["method"] != "GET"
                    or grant["expiresInSeconds"] != 120
                ):

                    raise RuntimeError(
                        "Invalid download grant"
                    )

                response = transfer_request(
                    session,
                    row,
                    "GET",
                    grant["url"],
                    "direct_get",
                    expected=200,
                    direct=True,
                )

            row["valid"] = (
                response.content == payload
            )

            if not row["valid"]:

                row["error"] = "Media integrity mismatch"

    except Exception as error:

        row["error"] = (
            str(error)
            if isinstance(error, RuntimeError)
            else type(error).__name__
        )

    row["latency_ms"] = round(
        (time.perf_counter() - started) * 1000,
        3,
    )

    return row


def summarize(
    helper,
    rows,
    elapsed,
):

    valid = [
        row for row in rows
        if row["valid"]
    ]

    valid_bytes = sum(
        row["payload_bytes"]
        for row in valid
    )

    api_request = sum(
        row["api_request_bytes"]
        for row in rows
    )

    api_response = sum(
        row["api_response_bytes"]
        for row in rows
    )

    return {
        "operations": len(rows),

        "valid_operations": len(valid),

        "failed_operations":
            len(rows) - len(valid),

        "duration_seconds": round(
            elapsed, 6
        ),

        "goodput_mib_per_second": round(
            valid_bytes / MIB / elapsed, 6
        ),

        "valid_media_bytes": valid_bytes,

        "api_request_bytes": api_request,

        "api_response_bytes": api_response,

        "api_total_body_bytes":
            api_request + api_response,

        "direct_request_bytes": sum(
            row["direct_request_bytes"]
            for row in rows
        ),

        "direct_response_bytes": sum(
            row["direct_response_bytes"]
            for row in rows
        ),

        "all_latency": helper.latency_statistics([
            row["latency_ms"]
            for row in rows
        ]),

        "valid_latency": helper.latency_statistics([
            row["latency_ms"]
            for row in valid
        ]),
    }


def run_workload(
    bm,
    helper,
    processes,
    version,
    dataset,
    size,
    concurrency,
):

    payload = make_payload(size)

    samples = []

    stop = threading.Event()

    monitor = threading.Thread(
        target=bm.resource_sampler,
        args=(processes, stop, samples),
        daemon=True,
    )

    monitor.start()

    try:

        with ThreadPoolExecutor(
            max_workers=concurrency
        ) as executor:

            started = time.perf_counter()

            uploaded = list(
                executor.map(
                    lambda index: upload(
                        bm,
                        version,
                        dataset,
                        payload,
                        index,
                    ),
                    range(FILES_PER_WORKLOAD),
                )
            )

            upload_elapsed = (
                time.perf_counter() - started
            )

            upload_rows = [
                row for row, _ in uploaded
            ]

            started = time.perf_counter()

            download_rows = list(
                executor.map(
                    lambda pair: download(
                        bm,
                        version,
                        dataset,
                        payload,
                        pair[0],
                        pair[1][1],
                    ),
                    enumerate(uploaded),
                )
            )

            download_elapsed = (
                time.perf_counter() - started
            )

    finally:

        stop.set()

        monitor.join()

    resource_summary = {}

    if samples:

        for key in samples[0]:

            values = [
                sample[key]
                for sample in samples
            ]

            resource_summary[key] = {
                "mean": statistics.mean(values),
                "peak": max(values),
            }

    return {
        "version": version,

        "file_size_mib": size,

        "concurrency": concurrency,

        "upload_summary": summarize(
            helper,
            upload_rows,
            upload_elapsed,
        ),

        "download_summary": summarize(
            helper,
            download_rows,
            download_elapsed,
        ),

        "resource_samples": samples,

        "resource_sample_count": len(samples),

        "resource_summary": resource_summary,

        "upload_rows": upload_rows,

        "download_rows": download_rows,
    }


def aggregate(helper, results):

    output = []

    for version in VERSIONS:

        for size in FILE_SIZES:

            for concurrency in CONCURRENCY:

                selected = [
                    row for row in results
                    if row["version"] == version
                    and row["file_size_mib"] == size
                    and row["concurrency"] == concurrency
                ]

                if not selected:

                    continue

                item = {
                    "version": version,

                    "file_size_mib": size,

                    "concurrency": concurrency,

                    "repetitions": len(selected),
                }

                for operation in ("upload", "download"):

                    rows = [
                        raw
                        for result in selected
                        for raw in result[
                            operation + "_rows"
                        ]
                    ]

                    elapsed = sum(
                        result[
                            operation + "_summary"
                        ]["duration_seconds"]
                        for result in selected
                    )

                    item[operation] = summarize(
                        helper,
                        rows,
                        elapsed,
                    )

                samples = [
                    sample
                    for result in selected
                    for sample in result["resource_samples"]
                ]

                item["resource_sample_count"] = len(samples)

                item["resources"] = {}

                if samples:

                    for key in samples[0]:

                        values = [
                            sample[key]
                            for sample in samples
                        ]

                        item["resources"][key] = {
                            "mean":
                                statistics.mean(values),

                            "peak":
                                max(values),
                        }

                output.append(item)

    return output


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--baseline",
        required=True,
        type=Path,
    )

    parser.add_argument(
        "--valet-key",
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

    args = parser.parse_args()

    baseline = args.baseline.resolve()

    valet = args.valet_key.resolve()

    output = args.output.resolve()

    output.mkdir(
        parents=True,
        exist_ok=True,
    )

    result_path = output / "GSS-33.json"

    if result_path.exists():

        raise RuntimeError(
            "Output already exists"
        )

    bm = load_module(
        baseline / "benchmark.py"
    )

    helper = load_module(args.helper)

    manifests = {
        "baseline": read_json(
            baseline / "manifest.json"
        ),

        "valet_key": read_json(
            valet / "manifest.json"
        ),
    }

    assert (
        manifests["baseline"]["source_commit"]
        == BASELINE_COMMIT
    )

    assert (
        manifests["valet_key"]["source_commit"]
        == IMPLEMENTATION_COMMIT
    )

    for name, expected in BASELINE_HASHES.items():

        assert (
            bm.sha256(baseline / name) == expected
        ), name

    assert (
        bm.sha256(valet / "backend.jar")
        == manifests["valet_key"]["backend_sha256"]
    )

    assert (
        bm.sha256(Path(__file__))
        == manifests["valet_key"]["runner_sha256"]
    )

    assert bm.sha256(args.helper) == HELPER_HASH

    helper.check_dependency(9000)

    helper.check_dependency(7880)

    print(
        "[PASS] Artifact hashes verified",
        flush=True,
    )

    gateway = baseline / "gateway.jar"

    backends = {
        "baseline": baseline / "backend.jar",

        "valet_key": valet / "backend.jar",
    }

    expected = (
        len(VERSIONS)
        * len(FILE_SIZES)
        * len(CONCURRENCY)
        * REPETITIONS
    )

    environment = {
        "pilot": False,

        "repetitions": REPETITIONS,

        "shared_gateway": True,

        "file_sizes_mib": FILE_SIZES,

        "concurrency_levels": CONCURRENCY,

        "files_per_workload": FILES_PER_WORKLOAD,

        "warmup_files_per_application": 1,

        "multipart_max_file_size": "10MB",

        "multipart_max_request_size": "12MB",

        "payload_type":
            "Deterministic synthetic binary; "
            "transport integrity only, not audio playback",

        "traffic_scope":
            "Client-facing API HTTP request/response "
            "body bytes and direct MinIO HTTP body bytes. "
            "Excludes headers, TCP overhead, internal "
            "storage calls and server-side copies.",

        "resource_scope":
            "Periodic process CPU/RSS samples across "
            "upload and download batches; short workloads "
            "may have few samples.",

        "runner_sha256": bm.sha256(Path(__file__)),

        "runner_commit":
            manifests["valet_key"]["runner_commit"],

        "helper_sha256": bm.sha256(args.helper),

        "pattern_reference":
            "https://learn.microsoft.com/"
            "en-us/azure/architecture/patterns/valet-key",

        "versions": {},
    }

    runtime = Path(
        "/kaggle/working/gss31-runtime/environment.txt"
    )

    if runtime.exists():

        environment["dependency_environment"] = (
            runtime.read_text(encoding="utf-8")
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
        "task": "GSS-33",

        "pattern": "Valet Key",

        "completed": False,

        "correctness_pass": False,

        "expected_runs": expected,

        "environment": environment,

        "results": [],

        "aggregated": [],
    }

    helper.write_json(
        result_path,
        evidence,
    )

    workloads = [
        (size, concurrency)
        for size in FILE_SIZES
        for concurrency in CONCURRENCY
    ]

    for repetition in range(1, REPETITIONS + 1):

        order = (
            VERSIONS
            if repetition % 2 == 1
            else tuple(reversed(VERSIONS))
        )

        shift = (repetition - 1) * 2

        workload_order = (
            workloads[shift:] + workloads[:shift]
        )

        for version in order:

            label = (
                f"{version}_rep{repetition}"
            )

            database = (
                f"gss_bench_{bm.RUN_ID}_"
                f"{version[:3]}_{repetition}"
            )

            bm.create_database(database)

            try:

                with application_environment(
                    bm,
                    version,
                    repetition,
                ):

                    with bm.application(
                        backends[version],
                        gateway,
                        database,
                        output,
                        label,
                    ) as processes:

                        dataset = seed_case(bm)

                        # Matched warmup, excluded from
                        # official measurement.
                        warmup = make_payload(1)

                        warm_row, warm_id = upload(
                            bm,
                            version,
                            dataset,
                            warmup,
                            -1,
                        )

                        if not warm_row["valid"]:

                            raise RuntimeError(
                                f"Warmup upload failed: "
                                f"{warm_row}"
                            )

                        warm_download = download(
                            bm,
                            version,
                            dataset,
                            warmup,
                            -1,
                            warm_id,
                        )

                        if not warm_download["valid"]:

                            raise RuntimeError(
                                f"Warmup download failed: "
                                f"{warm_download}"
                            )

                        print(
                            "[READY]",
                            label,
                            flush=True,
                        )

                        for size, concurrency in workload_order:

                            print(
                                "[MEASURE]",
                                label,
                                f"{size} MiB",
                                f"C={concurrency}",
                                flush=True,
                            )

                            result = run_workload(
                                bm,
                                helper,
                                processes,
                                version,
                                dataset,
                                size,
                                concurrency,
                            )

                            result["repetition"] = repetition

                            evidence["results"].append(
                                result
                            )

                            evidence["aggregated"] = aggregate(
                                helper,
                                evidence["results"],
                            )

                            helper.write_json(
                                result_path,
                                evidence,
                            )

                            print(
                                "[RESULT]",
                                f"Upload "
                                f"{result['upload_summary']['valid_operations']}"
                                f"/{FILES_PER_WORKLOAD}",

                                f"Download "
                                f"{result['download_summary']['valid_operations']}"
                                f"/{FILES_PER_WORKLOAD}",

                                f"Progress "
                                f"{len(evidence['results'])}"
                                f"/{expected}",

                                flush=True,
                            )

            finally:

                bm.drop_database(database)

    evidence["completed"] = (
        len(evidence["results"]) == expected
    )

    evidence["correctness_pass"] = (
        evidence["completed"]
        and all(
            result["upload_summary"]["valid_operations"]
            == FILES_PER_WORKLOAD
            and result["download_summary"]["valid_operations"]
            == FILES_PER_WORKLOAD

            for result in evidence["results"]
        )
    )

    helper.write_json(
        result_path,
        evidence,
    )

    print(
        "[COMPLETE] GSS-33",
        flush=True,
    )

    print(
        "[CORRECTNESS]",
        evidence["correctness_pass"],
        flush=True,
    )

    print(
        "[OUTPUT]",
        result_path,
        flush=True,
    )


if __name__ == "__main__":

    main()
