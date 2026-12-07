"""
GSS-30 - Throttling functional regression.

Run against the local Docker Compose environment
with the default GSS-30 rate limiting configuration.
"""

import argparse
import json
import subprocess
import threading
import time

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from api_regression import RegressionSuite


def raw_request(
    base_url,
    method,
    path,
    token=None,
    payload=None,
    extra_headers=None,
):

    headers = {
        "Accept": "application/json"
    }

    if token:
        headers["Authorization"] = f"Bearer {token}"

    if extra_headers:
        headers.update(extra_headers)

    data = None

    if payload is not None:
        headers["Content-Type"] = "application/json"

        data = json.dumps(payload).encode(
            "utf-8"
        )

    request = Request(
        base_url.rstrip("/") + path,
        data=data,
        headers=headers,
        method=method,
    )

    started = time.monotonic()

    try:
        with urlopen(request, timeout=30) as response:

            response.read()

            status = response.status

            response_headers = dict(
                response.headers.items()
            )

    except HTTPError as response:

        response.read()

        status = response.code

        response_headers = dict(
            response.headers.items()
        )

    return {
        "status": status,
        "headers": {
            key.lower(): value
            for key, value
            in response_headers.items()
        },
        "latency_ms": (
            time.monotonic() - started
        ) * 1000,
    }


def burst(count, operation):

    barrier = threading.Barrier(count)

    def worker(index):

        barrier.wait(timeout=30)

        return operation(index)

    with ThreadPoolExecutor(
        max_workers=count
    ) as executor:

        results = list(
            executor.map(
                worker,
                range(count)
            )
        )

    print(
        "[BURST]",
        dict(
            Counter(
                row["status"]
                for row in results
            )
        )
    )

    return results


def wait_ready(base_url):

    deadline = time.monotonic() + 120

    while time.monotonic() < deadline:

        try:

            response = raw_request(
                base_url,
                "GET",
                "/api/auth/me",
            )

            if response["status"] == 401:

                return

        except Exception:
            pass

        time.sleep(2)

    raise RuntimeError(
        "Gateway readiness timeout"
    )


def check_retry_headers(suite, rows):

    rejected = [
        row for row in rows
        if row["status"] == 429
    ]

    suite.check(
        "HTTP 429 response contains Retry-After",
        bool(rejected)
        and all(
            row["headers"]
            .get("retry-after", "")
            .isdigit()
            and int(
                row["headers"]["retry-after"]
            ) >= 1
            for row in rejected
        )
    )


def run(suite):

    base_url = suite.base_url
    check = suite.check

    print("\n=== SYSTEM READINESS ===")

    wait_ready(base_url)

    # Refill startup and authentication buckets.
    time.sleep(6)

    alice = suite.register_user("limit_a")
    bob = suite.register_user("limit_b")

    token_a = suite.login(alice)
    token_b = suite.login(bob)

    profile_path = "/api/users/me/profile"

    print("\n=== NORMAL REQUESTS ===")

    normal = suite.request(
        "GET",
        profile_path,
        token=token_a,
    )

    check(
        "Normal authenticated request succeeds",
        normal["id"] == alice["id"],
    )

    suite.request(
        "GET",
        profile_path,
        expected=401,
    )

    print("\n=== PER-USER RATE LIMIT ===")

    results = burst(
        60,
        lambda index: raw_request(
            base_url,
            "GET",
            profile_path,
            token=token_a,
        )
    )

    statuses = [
        row["status"] for row in results
    ]

    check(
        "User burst contains accepted requests",
        200 in statuses,
    )

    check(
        "Excess requests are rejected with HTTP 429",
        429 in statuses,
    )

    check(
        "Burst has no unexpected responses",
        all(
            status in (200, 429)
            for status in statuses
        ),
    )

    check_retry_headers(
        suite,
        results,
    )

    print("\n=== USER ISOLATION ===")

    result_b = raw_request(
        base_url,
        "GET",
        profile_path,
        token=token_b,
    )

    check(
        "Another user's bucket remains available",
        result_b["status"] == 200,
    )

    time.sleep(3)

    recovered = raw_request(
        base_url,
        "GET",
        profile_path,
        token=token_a,
    )

    check(
        "User bucket refills automatically",
        recovered["status"] == 200,
    )

    print("\n=== LOGIN RATE LIMIT ===")

    time.sleep(3)

    login_results = burst(
        15,
        lambda index: raw_request(
            base_url,
            "POST",
            "/api/auth/login",
            payload={
                "email": alice["email"],
                "password": "incorrect-password",
            },
            extra_headers={
                "X-Forwarded-For":
                    f"198.51.100.{index + 1}"
            },
        )
    )

    login_statuses = [
        row["status"]
        for row in login_results
    ]

    check(
        "Login burst is rate limited by real IP",
        429 in login_statuses,
    )

    check(
        "Invalid login requests have expected statuses",
        all(
            status in (401, 429)
            for status in login_statuses
        ),
    )

    check_retry_headers(
        suite,
        login_results,
    )

    print("\n=== REGISTER RATE LIMIT ===")

    time.sleep(4)

    register_results = burst(
        12,
        lambda index: raw_request(
            base_url,
            "POST",
            "/api/auth/register",
            payload={},
            extra_headers={
                "X-Forwarded-For":
                    f"198.51.100.{index + 1}"
            },
        )
    )

    register_statuses = [
        row["status"]
        for row in register_results
    ]

    check(
        "Registration burst is rate limited",
        429 in register_statuses,
    )

    check(
        "Registration responses are expected",
        all(
            status in (400, 429)
            for status in register_statuses
        ),
    )

    check_retry_headers(
        suite,
        register_results,
    )

    print("\n=== INVALID JWT ISOLATION ===")

    time.sleep(3)

    parts = token_a.split(".")

    if len(parts) != 3:
        raise RuntimeError(
            "Unexpected JWT format"
        )

    replacement = (
        "B" if parts[2][0] == "A"
        else "A"
    )

    forged = ".".join([
        parts[0],
        parts[1],
        replacement + parts[2][1:]
    ])

    invalid_results = burst(
        30,
        lambda index: raw_request(
            base_url,
            "GET",
            profile_path,
            token=forged,
        )
    )

    invalid_statuses = [
        row["status"]
        for row in invalid_results
    ]

    check(
        "Invalid signatures never authenticate",
        all(
            status in (401, 429)
            for status in invalid_statuses
        ),
    )

    check(
        "Anonymous invalid JWT burst is rate limited",
        429 in invalid_statuses,
    )

    valid = raw_request(
        base_url,
        "GET",
        profile_path,
        token=token_a,
    )

    check(
        "Invalid JWT cannot drain valid user bucket",
        valid["status"] == 200,
    )

    print("\n=== REDIS FAILURE ===")

    try:

        subprocess.run(
            [
                "docker", "compose",
                "pause", "redis-rate-limit",
            ],
            check=True,
        )

        unavailable = raw_request(
            base_url,
            "GET",
            profile_path,
            token=token_a,
        )

        check(
            "Redis outage uses fail-closed HTTP 503",
            unavailable["status"] == 503,
        )

    finally:

        subprocess.run(
            [
                "docker", "compose",
                "unpause", "redis-rate-limit",
            ],
            check=True,
        )

    print("\n=== REDIS RECOVERY ===")

    deadline = time.monotonic() + 30

    recovered = False

    while time.monotonic() < deadline:

        result = raw_request(
            base_url,
            "GET",
            profile_path,
            token=token_a,
        )

        if result["status"] == 200:

            recovered = True
            break

        time.sleep(1)

    check(
        "Requests resume after Redis recovery",
        recovered,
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
