import json
import sys
import time
import uuid

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from urllib.error import HTTPError
from urllib.request import Request, urlopen


BASE_URL = "http://127.0.0.1:18080"
CONCURRENT_REQUESTS = 12
TIMEOUT = 30


def request(method, path, token=None, payload=None):
    headers = {
        "Accept": "application/json"
    }

    if token:
        headers["Authorization"] = f"Bearer {token}"

    data = None

    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")

    req = Request(
        BASE_URL + path,
        method=method,
        headers=headers,
        data=data,
    )

    started = time.perf_counter()

    try:
        with urlopen(req, timeout=TIMEOUT) as response:
            status = response.status
            raw = response.read()

    except HTTPError as error:
        status = error.code
        raw = error.read()

    elapsed_ms = (time.perf_counter() - started) * 1000

    try:
        body = json.loads(raw.decode("utf-8")) if raw else None
    except (ValueError, UnicodeError):
        body = None

    return {
        "status": status,
        "body": body,
        "elapsed_ms": elapsed_ms,
    }


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def create_users(count):
    tokens = []

    run_id = uuid.uuid4().hex[:10]

    print("\nPreparing test users...")

    for index in range(count):
        username = f"concurrency_{run_id}_{index}"
        email = f"{username}@example.com"
        password = "ConcurrencyTest123!"

        registered = request(
            "POST",
            "/api/auth/register",
            payload={
                "username": username,
                "email": email,
                "password": password,
            },
        )

        require(
            registered["status"] == 201,
            f"Registration failed: {registered['status']}",
        )

        logged_in = request(
            "POST",
            "/api/auth/login",
            payload={
                "email": email,
                "password": password,
            },
        )

        require(
            logged_in["status"] == 200,
            f"Login failed: {logged_in['status']}",
        )

        tokens.append(
            logged_in["body"]["accessToken"]
        )

        print(f"[READY] User {index + 1}/{count}")

    return tokens


def run_concurrent(tokens, method, path, payload=None):
    barrier = Barrier(
        len(tokens),
        timeout=TIMEOUT,
    )

    def worker(index, token):
        try:
            barrier.wait()

            result = request(
                method,
                path,
                token=token,
                payload=payload,
            )

            result["index"] = index

            return result

        except Exception as error:
            return {
                "index": index,
                "status": 0,
                "body": None,
                "elapsed_ms": 0,
                "error": str(error),
            }

    with ThreadPoolExecutor(
        max_workers=len(tokens)
    ) as executor:

        futures = [
            executor.submit(worker, index, token)
            for index, token in enumerate(tokens)
        ]

        results = [
            future.result()
            for future in futures
        ]

    return results


def print_results(results):
    for item in results:
        print(
            f"Request {item['index'] + 1:02d}: "
            f"HTTP {item['status']} "
            f"({item['elapsed_ms']:.2f} ms)"
        )

        if item["status"] == 0:
            print("  Error:", item.get("error"))

        elif item["status"] >= 500:
            print("  Response:", item["body"])

    distribution = Counter(
        item["status"]
        for item in results
    )

    print("\nHTTP status distribution:")

    for status, count in sorted(distribution.items()):
        print(f"  {status}: {count}")

    return distribution


def test_concurrent_creation(tokens):
    print("\n" + "=" * 60)
    print("TEST 1: CONCURRENT DAILY CHALLENGE CREATION")
    print("=" * 60)

    results = run_concurrent(
        tokens,
        "GET",
        "/api/challenges/today",
    )

    distribution = print_results(results)

    challenge_ids = {
        item["body"]["id"]
        for item in results
        if item["status"] == 200
        and isinstance(item["body"], dict)
        and "id" in item["body"]
    }

    print("Unique challenge IDs:", len(challenge_ids))

    passed = (
        distribution[200] == len(tokens)
        and len(challenge_ids) == 1
    )

    print("RESULT:", "PASS" if passed else "FAIL")

    return passed


def test_duplicate_submission(token):
    print("\n" + "=" * 60)
    print("TEST 2: CONCURRENT DUPLICATE SUBMISSION")
    print("=" * 60)

    current = request(
        "GET",
        "/api/challenges/today",
        token=token,
    )

    require(
        current["status"] == 200,
        "Cannot retrieve daily challenge",
    )

    require(
        current["body"]["completed"] is False,
        "Test user has already submitted the challenge",
    )

    results = run_concurrent(
        [token] * CONCURRENT_REQUESTS,
        "POST",
        "/api/challenges/today/submit",
        payload={
            "selectedOption": "A"
        },
    )

    distribution = print_results(results)

    history = request(
        "GET",
        "/api/challenges/history?page=0&size=20",
        token=token,
    )

    streak = request(
        "GET",
        "/api/challenges/streak",
        token=token,
    )

    require(
        history["status"] == 200,
        "Cannot retrieve challenge history",
    )

    require(
        streak["status"] == 200,
        "Cannot retrieve challenge streak",
    )

    history_count = len(
        history["body"]["content"]
    )

    streak_data = streak["body"]

    print("\nHistory records:", history_count)
    print("Streak data:", streak_data)

    passed = (
        distribution[200] == 1
        and distribution[409] == CONCURRENT_REQUESTS - 1
        and history_count == 1
        and streak_data["completedChallenges"] == 1
        and streak_data["currentStreak"] == 1
        and streak_data["longestStreak"] == 1
    )

    print("RESULT:", "PASS" if passed else "FAIL")

    return passed


def main():
    print("=" * 60)
    print("GSS-23 DAILY CHALLENGE CONCURRENCY TEST")
    print("Target:", BASE_URL)
    print("Concurrent requests:", CONCURRENT_REQUESTS)
    print("=" * 60)

    tokens = create_users(CONCURRENT_REQUESTS)

    creation_passed = test_concurrent_creation(tokens)

    submission_passed = test_duplicate_submission(
        tokens[0]
    )

    print("\n" + "=" * 60)
    print("FINAL SUMMARY")
    print("=" * 60)

    print(
        "Concurrent creation:",
        "PASS" if creation_passed else "FAIL",
    )

    print(
        "Duplicate submission:",
        "PASS" if submission_passed else "FAIL",
    )

    passed = creation_passed and submission_passed

    print(
        "FINAL RESULT:",
        "PASS" if passed else "FAIL",
    )

    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())