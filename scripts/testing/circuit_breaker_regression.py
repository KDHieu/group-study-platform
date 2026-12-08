"""
GSS-31 - Circuit Breaker functional regression.

Run only against the local Docker Compose
development environment.

Tests:
    - Healthy MinIO and LiveKit integration
    - MinIO circuit opening
    - Storage fail-fast responses
    - Independent LiveKit behavior
    - MinIO half-open and recovery
    - LiveKit circuit opening
    - Participant fallback
    - Independent MinIO behavior
    - LiveKit half-open and recovery
"""

import argparse
import base64
import json
import subprocess
import time
import uuid

from contextlib import contextmanager
from datetime import datetime, timezone
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from api_regression import RegressionSuite


PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwC"
    "AAAAC0lEQVR42mP8/x8AAwMCAO+jXWQAAAAASUVORK5CYII="
)


def raw_request(
    base_url,
    method,
    path,
    token=None,
    data=None,
    content_type=None,
):

    headers = {}

    if token:
        headers["Authorization"] = f"Bearer {token}"

    if content_type:
        headers["Content-Type"] = content_type

    request = Request(
        base_url.rstrip("/") + path,
        data=data,
        headers=headers,
        method=method,
    )

    started = time.monotonic()

    try:

        with urlopen(
            request,
            timeout=60,
        ) as response:

            status = response.status

            body = response.read()

            response_headers = dict(
                response.headers.items()
            )

    except HTTPError as response:

        status = response.code

        body = response.read()

        response_headers = dict(
            response.headers.items()
        )

    elapsed = (
        time.monotonic() - started
    ) * 1000

    print(
        f"[HTTP] {method} {path} "
        f"status={status} "
        f"latency={elapsed:.2f}ms",
        flush=True,
    )

    parsed = None

    try:
        parsed = json.loads(body)

    except (
        ValueError,
        UnicodeDecodeError,
    ):
        pass

    return {
        "status": status,
        "body": body,
        "json": parsed,
        "headers": {
            key.lower(): value
            for key, value in response_headers.items()
        },
        "latency_ms": elapsed,
    }


def upload_avatar(
    base_url,
    token,
):

    boundary = uuid.uuid4().hex

    data = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; '
        'name="file"; filename="test.png"\r\n'
        "Content-Type: image/png\r\n"
        "\r\n"
    ).encode("utf-8")

    data += PNG

    data += (
        f"\r\n--{boundary}--\r\n"
    ).encode("utf-8")

    return raw_request(
        base_url,
        "PATCH",
        "/api/users/me/avatar",
        token=token,
        data=data,
        content_type=(
            "multipart/form-data; "
            f"boundary={boundary}"
        ),
    )


def compose(*args):

    subprocess.run(
        [
            "docker",
            "compose",
            *args,
        ],
        check=True,
        timeout=60,
    )


@contextmanager
def paused_dependency(service):

    compose(
        "pause",
        service,
    )

    try:
        yield

    finally:
        compose(
            "unpause",
            service,
        )


def backend_logs(since):

    return subprocess.check_output(
        [
            "docker",
            "compose",
            "logs",
            "--no-color",
            "--since",
            since,
            "backend",
        ],
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )


def transition_seen(
    since,
    name,
    old,
    new,
):

    marker = (
        f"CB_STATE name={name} "
        f"from={old} to={new}"
    )

    return marker in backend_logs(
        since
    )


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
        "Application readiness timeout"
    )


def run(suite):

    base_url = suite.base_url

    check = suite.check

    request = suite.request

    wait_ready(base_url)

    started_at = datetime.now(
        timezone.utc
    ).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )

    alice = suite.register_user(
        "cb_alice"
    )

    bob = suite.register_user(
        "cb_bob"
    )

    token = suite.login(alice)

    token_b = suite.login(bob)

    print("\n=== HEALTHY DEPENDENCIES ===")

    uploaded = upload_avatar(
        base_url,
        token,
    )

    check(
        "Avatar upload succeeds",
        uploaded["status"] == 200,
    )

    avatar_path = (
        f"/api/users/{alice['id']}/avatar"
    )

    avatar = raw_request(
        base_url,
        "GET",
        avatar_path,
    )

    check(
        "Avatar content is preserved",
        avatar["status"] == 200
        and avatar["body"] == PNG,
    )

    group = request(
        "POST",
        "/api/groups",
        expected=201,
        token=token,
        payload={
            "name": (
                f"CB Group {suite.run_id}"
            ),
            "description":
                "GSS-31 regression group",
            "visibility": "PRIVATE",
        },
    )

    group_id = group["id"]

    rooms_path = (
        f"/api/groups/{group_id}/call-rooms"
    )

    room = request(
        "POST",
        rooms_path,
        expected=201,
        token=token,
        payload={
            "name": "CB Test Room",
        },
    )

    room_id = room["id"]

    def check_call_rooms():

        rooms = request(
            "GET",
            rooms_path,
            token=token,
        )

        check(
            "Persisted call room remains available",
            any(
                item["id"] == room_id
                for item in rooms
            ),
        )

        return rooms

    check_call_rooms()

    request(
        "GET",
        rooms_path,
        token=token_b,
        expected=403,
    )

    check(
        "Healthy LiveKit does not open circuit",
        not transition_seen(
            started_at,
            "livekit",
            "CLOSED",
            "OPEN",
        ),
    )

    print("\n=== MINIO FAILURE ===")

    with paused_dependency("minio"):

        opened = False

        for attempt in range(12):

            result = raw_request(
                base_url,
                "GET",
                avatar_path,
            )

            check(
                "Unavailable storage returns HTTP 503",
                result["status"] == 503,
            )

            message = (
                result["json"] or {}
            ).get("message", "")

            if "circuit is open" in message.lower():

                opened = True

                check(
                    "Open circuit supplies Retry-After",
                    result["headers"]
                    .get("retry-after", "")
                    .isdigit(),
                )

                break

        check(
            "MinIO circuit opens and rejects calls",
            opened,
        )

        check(
            "MinIO CLOSED to OPEN observed",
            transition_seen(
                started_at,
                "minio",
                "CLOSED",
                "OPEN",
            ),
        )

        profile = request(
            "GET",
            "/api/users/me/profile",
            token=token,
        )

        check(
            "Profile remains available during storage failure",
            profile["id"] == alice["id"],
        )

        check_call_rooms()

        check(
            "MinIO failure does not open LiveKit circuit",
            not transition_seen(
                started_at,
                "livekit",
                "CLOSED",
                "OPEN",
            ),
        )

    print("\n=== MINIO RECOVERY ===")

    time.sleep(11)

    for _ in range(3):

        result = raw_request(
            base_url,
            "GET",
            avatar_path,
        )

        check(
            "MinIO recovery probe returns original avatar",
            result["status"] == 200
            and result["body"] == PNG,
        )

    check(
        "MinIO transitions OPEN to HALF_OPEN",
        transition_seen(
            started_at,
            "minio",
            "OPEN",
            "HALF_OPEN",
        ),
    )

    check(
        "MinIO transitions HALF_OPEN to CLOSED",
        transition_seen(
            started_at,
            "minio",
            "HALF_OPEN",
            "CLOSED",
        ),
    )

    print("\n=== LIVEKIT FAILURE ===")

    with paused_dependency("livekit"):

        opened = False

        for attempt in range(12):

            rooms = check_call_rooms()

            target = next(
                item for item in rooms
                if item["id"] == room_id
            )

            check(
                "Participant fallback is available",
                target["participants"] == [],
            )

            if transition_seen(
                started_at,
                "livekit",
                "CLOSED",
                "OPEN",
            ):

                opened = True
                break

        check(
            "LiveKit circuit opens independently",
            opened,
        )

        check_call_rooms()

        for _ in range(2):

            result = raw_request(
                base_url,
                "GET",
                avatar_path,
            )

            check(
                "MinIO continues serving during LiveKit failure",
                result["status"] == 200
                and result["body"] == PNG,
            )

        request(
            "GET",
            rooms_path,
            token=token_b,
            expected=403,
        )

    print("\n=== LIVEKIT RECOVERY ===")

    time.sleep(11)

    for _ in range(3):

        check_call_rooms()

    check(
        "LiveKit transitions OPEN to HALF_OPEN",
        transition_seen(
            started_at,
            "livekit",
            "OPEN",
            "HALF_OPEN",
        ),
    )

    check(
        "LiveKit transitions HALF_OPEN to CLOSED",
        transition_seen(
            started_at,
            "livekit",
            "HALF_OPEN",
            "CLOSED",
        ),
    )

    print("\n=== FINAL VERIFICATION ===")

    result = raw_request(
        base_url,
        "GET",
        avatar_path,
    )

    check(
        "Storage is healthy after both failure scenarios",
        result["status"] == 200
        and result["body"] == PNG,
    )

    check_call_rooms()

    request(
        "DELETE",
        f"/api/groups/{group_id}",
        expected=204,
        token=token,
    )

    print("\n=== CIRCUIT BREAKER EVENTS ===")

    for line in backend_logs(
        started_at
    ).splitlines():

        if "CB_STATE" in line:
            print(line)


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

    except Exception as exception:

        if suite.failed == 0:
            suite.failed += 1

        print(
            f"\nExecution stopped: {exception}"
        )

    finally:

        suite.summary()

    return 0 if suite.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
