"""
GSS-32 - Bulkhead functional regression.

Tests:
- Normal media operations
- Independent concurrency limits
- Immediate overload rejection
- Availability of unrelated endpoints
- Permit release and recovery
"""

import argparse
import base64
import json
import subprocess
import threading
import time

from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from api_regression import RegressionSuite


PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwC"
    "AAAAC0lEQVR42mP8/x8AAwMCAO+jXWQAAAAASUVORK5CYII="
)

BURST_SIZE = 12

PERMIT_LIMIT = 4


def raw_request(
    base_url,
    method,
    path,
    token=None,
    body=None,
    headers=None,
):

    request_headers = {
        "Accept": "*/*",
    }

    if token:

        request_headers["Authorization"] = (
            f"Bearer {token}"
        )

    if headers:

        request_headers.update(headers)

    request = Request(
        base_url.rstrip("/") + path,
        data=body,
        headers=request_headers,
        method=method,
    )

    started = time.perf_counter()

    try:

        with urlopen(
            request,
            timeout=30,
        ) as response:

            status = response.status

            content = response.read()

            response_headers = dict(
                response.headers.items()
            )

    except HTTPError as response:

        status = response.code

        content = response.read()

        response_headers = dict(
            response.headers.items()
        )

    return {

        "status": status,

        "body": content,

        "headers": {

            key.lower(): value

            for key, value
            in response_headers.items()
        },

        "latency_ms": (
            time.perf_counter() - started
        ) * 1000,
    }


def wait_ready(base_url):

    deadline = time.monotonic() + 120

    while time.monotonic() < deadline:

        try:

            result = raw_request(
                base_url,
                "GET",
                "/api/auth/me",
            )

            if result["status"] == 401:
                return

        except Exception:
            pass

        time.sleep(2)

    raise RuntimeError(
        "Gateway readiness timeout"
    )


def upload_avatar(base_url, token):

    boundary = "GSS32AvatarBoundary"

    body = (

        f"--{boundary}\r\n"
        'Content-Disposition: form-data; '
        'name="file"; filename="avatar.png"\r\n'
        "Content-Type: image/png\r\n\r\n"

    ).encode()

    body += PNG

    body += (
        f"\r\n--{boundary}--\r\n"
    ).encode()

    return raw_request(

        base_url,

        "PATCH",

        "/api/users/me/avatar",

        token=token,

        body=body,

        headers={

            "Content-Type": (
                "multipart/form-data; "
                f"boundary={boundary}"
            )
        },
    )


def is_rejection(result, dependency):

    return (

        result["status"] == 503

        and result["headers"].get(
            "x-gss-bulkhead"
        ) == dependency
    )


def test_bulkhead(

    suite,

    dependency,

    target,

    controls,

    validate_target,

):

    print(
        f"\n=== {dependency.upper()} BULKHEAD ==="
    )

    barrier = threading.Barrier(
        BURST_SIZE + 1
    )

    def worker():

        barrier.wait(
            timeout=15
        )

        return target()

    with ThreadPoolExecutor(

        max_workers=BURST_SIZE

    ) as executor:

        subprocess.run(
            [
                "docker",
                "compose",
                "pause",
                dependency,
            ],
            check=True,
        )

        try:

            futures = [

                executor.submit(worker)

                for _ in range(BURST_SIZE)
            ]

            barrier.wait(
                timeout=15
            )

            deadline = (
                time.monotonic() + 5
            )

            rejected = []

            while time.monotonic() < deadline:

                rejected = [

                    future.result()

                    for future in futures

                    if future.done()

                    and is_rejection(
                        future.result(),
                        dependency,
                    )
                ]

                if len(rejected) >= (
                    BURST_SIZE - PERMIT_LIMIT
                ):

                    break

                time.sleep(0.05)

            suite.check(

                "Excess requests are rejected",

                len(rejected)
                >= BURST_SIZE - PERMIT_LIMIT,
            )

            suite.check(

                "At most four requests remain in flight",

                sum(

                    not future.done()

                    for future in futures

                ) <= PERMIT_LIMIT,
            )

            suite.check(

                "Bulkhead supplies Retry-After",

                all(

                    result["headers"].get(
                        "retry-after"
                    ) == "1"

                    for result in rejected
                ),
            )

            suite.check(

                "Bulkhead rejection is fail-fast",

                all(

                    result["latency_ms"] < 2000

                    for result in rejected
                ),
            )

            for name, operation, validator in controls:

                result = operation()

                suite.check(

                    name,

                    validator(result),
                )

        finally:

            subprocess.run(
                [
                    "docker",
                    "compose",
                    "unpause",
                    dependency,
                ],
                check=True,
            )

        results = [

            future.result(
                timeout=35
            )

            for future in futures
        ]

    print(

        "Accepted:",

        sum(
            validate_target(result)

            for result in results
        ),

        "Rejected:",

        sum(
            is_rejection(
                result,
                dependency,
            )

            for result in results
        ),
    )

    suite.check(

        "Admitted requests complete after recovery",

        sum(

            validate_target(result)

            for result in results

        ) == PERMIT_LIMIT,
    )

    suite.check(

        "All remaining requests are explicit rejections",

        sum(

            is_rejection(
                result,
                dependency,
            )

            for result in results

        ) == BURST_SIZE - PERMIT_LIMIT,
    )

    suite.check(

        "Permits are released after completion",

        validate_target(
            target()
        ),
    )


def run(suite):

    base_url = suite.base_url

    wait_ready(base_url)

    user = suite.register_user(
        "bulkhead"
    )

    token = suite.login(user)

    uploaded = upload_avatar(
        base_url,
        token,
    )

    suite.check(

        "Avatar upload succeeds",

        uploaded["status"] == 200,
    )

    avatar_path = (
        f"/api/users/{user['id']}/avatar"
    )

    group = suite.request(

        "POST",

        "/api/groups",

        expected=201,

        token=token,

        payload={

            "name":
                f"Bulkhead {suite.run_id}",

            "description":
                "GSS-32 regression",

            "visibility":
                "PRIVATE",
        },
    )

    group_id = group["id"]

    rooms_path = (
        f"/api/groups/{group_id}/call-rooms"
    )

    try:

        room = suite.request(

            "POST",

            rooms_path,

            expected=201,

            token=token,

            payload={

                "name": "Bulkhead Test Room",
            },
        )

        room_id = room["id"]

        def avatar():

            return raw_request(

                base_url,

                "GET",

                avatar_path,
            )

        def rooms():

            return raw_request(

                base_url,

                "GET",

                rooms_path,

                token=token,
            )

        def profile():

            return raw_request(

                base_url,

                "GET",

                "/api/users/me/profile",

                token=token,
            )

        def valid_avatar(result):

            return (

                result["status"] == 200

                and result["body"] == PNG
            )

        def valid_rooms(result):

            if result["status"] != 200:
                return False

            payload = json.loads(
                result["body"]
            )

            return any(

                item["id"] == room_id

                for item in payload
            )

        def valid_profile(result):

            if result["status"] != 200:
                return False

            payload = json.loads(
                result["body"]
            )

            return (
                payload["id"] == user["id"]
            )

        suite.check(

            "Healthy avatar is accessible",

            valid_avatar(avatar()),
        )

        suite.check(

            "Healthy call rooms are accessible",

            valid_rooms(rooms()),
        )

        suite.check(

            "Healthy profile is accessible",

            valid_profile(profile()),
        )

        test_bulkhead(

            suite,

            "minio",

            avatar,

            [

                (
                    "Profile remains available",
                    profile,
                    valid_profile,
                ),

                (
                    "LiveKit remains available",
                    rooms,
                    valid_rooms,
                ),
            ],

            valid_avatar,
        )

        test_bulkhead(

            suite,

            "livekit",

            rooms,

            [

                (
                    "Profile remains available",
                    profile,
                    valid_profile,
                ),

                (
                    "MinIO remains available",
                    avatar,
                    valid_avatar,
                ),
            ],

            valid_rooms,
        )

    finally:

        suite.request(

            "DELETE",

            f"/api/groups/{group_id}",

            expected=204,

            token=token,
        )


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(

        "--base-url",

        default="http://127.0.0.1:8080",
    )

    args = parser.parse_args()

    suite = RegressionSuite(
        args.base_url
    )

    try:

        run(suite)

    except Exception as error:

        if suite.failed == 0:
            suite.failed += 1

        print(
            f"\nExecution stopped: {error}"
        )

    finally:

        suite.summary()

    return 0 if suite.failed == 0 else 1


if __name__ == "__main__":

    raise SystemExit(main())
