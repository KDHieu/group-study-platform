"""
GSS-29 - Cache-Aside functional regression.

Run against the isolated/local Docker Compose
development environment.

Checks:
    - Redis cache hits and misses
    - Profile invalidation
    - User-specific search cache
    - Friendship invalidation
    - Group discovery and membership invalidation
    - Private group authorization
    - Daily challenge isolation
    - Redis failure and recovery
"""

import argparse
import subprocess
import time

from api_regression import RegressionSuite


def redis_command(*arguments):

    return subprocess.check_output(
        [
            "docker",
            "compose",
            "exec",
            "-T",
            "redis",
            "redis-cli",
            *arguments,
        ],
        text=True,
        timeout=15,
    ).strip()


def redis_stats():

    output = redis_command(
        "INFO",
        "stats",
    )

    result = {}

    for line in output.splitlines():

        if ":" not in line:
            continue

        key, value = line.split(":", 1)

        if key in (
            "keyspace_hits",
            "keyspace_misses",
        ):

            result[key] = int(value.strip())

    return result


def wait_for_system(suite):

    deadline = time.monotonic() + 120

    while time.monotonic() < deadline:

        try:

            suite.request(
                "GET",
                "/api/auth/me",
                expected=401,
            )

            if redis_command("PING") == "PONG":

                return

        except Exception:

            # Startup attempts are not regression cases.
            suite.failed = 0

        time.sleep(2)

    raise RuntimeError("System startup timed out")


def run(suite):

    request = suite.request
    check = suite.check
    content = suite.content

    alice = suite.register_user("cache_a")
    bob = suite.register_user("cache_b")

    token_a = suite.login(alice)
    token_b = suite.login(bob)

    profile_path = "/api/users/me/profile"

    print("\n=== PROFILE CACHE ===")

    before = redis_stats()

    first = request(
        "GET",
        profile_path,
        token=token_a,
    )

    second = request(
        "GET",
        profile_path,
        token=token_a,
    )

    after = redis_stats()

    check(
        "Profile response is identical on cache hit",
        first == second,
    )

    check(
        "First read creates a Redis cache miss",
        after["keyspace_misses"]
        > before["keyspace_misses"],
    )

    check(
        "Second read creates a Redis cache hit",
        after["keyspace_hits"]
        > before["keyspace_hits"],
    )

    request(
        "GET",
        profile_path,
        expected=401,
    )

    request(
        "PATCH",
        profile_path,
        token=token_a,
        payload={
            "displayName": "Cache Alice Updated",
            "bio": "GSS-29 profile update",
        },
    )

    updated = request(
        "GET",
        profile_path,
        token=token_a,
    )

    check(
        "Profile update invalidates cached data",
        updated["displayName"]
        == "Cache Alice Updated",
    )

    print("\n=== USER SEARCH CACHE ===")

    search = {
        "query": suite.run_id,
        "page": 0,
        "size": 10,
    }

    result_a = request(
        "GET",
        "/api/users/search",
        token=token_a,
        query=search,
    )

    result_b = request(
        "GET",
        "/api/users/search",
        token=token_b,
        query=search,
    )

    ids_a = {
        item["id"]
        for item in content(result_a)
    }

    ids_b = {
        item["id"]
        for item in content(result_b)
    }

    check(
        "User search cache is isolated by requester",
        bob["id"] in ids_a
        and alice["id"] not in ids_a
        and alice["id"] in ids_b
        and bob["id"] not in ids_b,
    )

    cached_search = request(
        "GET",
        "/api/users/search",
        token=token_b,
        query=search,
    )

    check(
        "Cached page preserves response structure",
        cached_search == result_b,
    )

    request(
        "PATCH",
        profile_path,
        token=token_a,
        payload={
            "displayName": "Cache Search Updated",
            "bio": "Search invalidation",
        },
    )

    refreshed_search = request(
        "GET",
        "/api/users/search",
        token=token_b,
        query=search,
    )

    check(
        "Profile update invalidates user search",
        any(
            item["id"] == alice["id"]
            and item["displayName"]
            == "Cache Search Updated"
            for item in content(
                refreshed_search
            )
        ),
    )

    print("\n=== FRIEND CACHE ===")

    for token in [token_a, token_b]:

        check(
            "Initial friend list is empty",
            request(
                "GET",
                "/api/friends",
                token=token,
            ) == [],
        )

    friend_request = request(
        "POST",
        f"/api/friends/requests/{bob['id']}",
        expected=201,
        token=token_a,
    )

    request(
        "POST",
        f"/api/friends/requests/{friend_request['id']}/accept",
        token=token_b,
    )

    friends_a = request(
        "GET",
        "/api/friends",
        token=token_a,
    )

    friends_b = request(
        "GET",
        "/api/friends",
        token=token_b,
    )

    check(
        "Friendship invalidates both friend lists",
        any(
            item["friend"]["id"] == bob["id"]
            for item in friends_a
        )
        and any(
            item["friend"]["id"] == alice["id"]
            for item in friends_b
        ),
    )

    request(
        "PATCH",
        profile_path,
        token=token_b,
        payload={
            "displayName": "Cache Friend Updated",
            "bio": "Friend cache invalidation",
        },
    )

    friends_a = request(
        "GET",
        "/api/friends",
        token=token_a,
    )

    check(
        "Profile changes invalidate friend DTOs",
        any(
            item["friend"]["id"] == bob["id"]
            and item["friend"]["displayName"]
            == "Cache Friend Updated"
            for item in friends_a
        ),
    )

    request(
        "DELETE",
        f"/api/friends/{bob['id']}",
        expected=204,
        token=token_a,
    )

    for token in [token_a, token_b]:

        check(
            "Friend removal invalidates both lists",
            request(
                "GET",
                "/api/friends",
                token=token,
            ) == [],
        )

    print("\n=== GROUP CACHE ===")

    public_name = (
        f"Cache Public {suite.run_id}"
    )

    query = {
        "search": public_name,
        "page": 0,
        "size": 10,
    }

    before_group = request(
        "GET",
        "/api/groups",
        token=token_b,
        query=query,
    )

    check(
        "Group is absent before creation",
        content(before_group) == [],
    )

    group = request(
        "POST",
        "/api/groups",
        expected=201,
        token=token_a,
        payload={
            "name": public_name,
            "description": "GSS-29 cache regression",
            "visibility": "PUBLIC",
        },
    )

    group_id = group["id"]

    discovery = request(
        "GET",
        "/api/groups",
        token=token_b,
        query=query,
    )

    check(
        "Group creation invalidates discovery cache",
        any(
            item["id"] == group_id
            for item in content(discovery)
        ),
    )

    repeat = request(
        "GET",
        "/api/groups",
        token=token_b,
        query=query,
    )

    check(
        "Cached group page matches original page",
        discovery == repeat,
    )

    mine_before = request(
        "GET",
        "/api/groups/mine",
        token=token_b,
        query=query,
    )

    check(
        "Group is not in Bob's groups before join",
        content(mine_before) == [],
    )

    request(
        "POST",
        f"/api/groups/{group_id}/join",
        expected=204,
        token=token_b,
    )

    mine_after = request(
        "GET",
        "/api/groups/mine",
        token=token_b,
        query=query,
    )

    check(
        "Join invalidates membership cache",
        any(
            item["id"] == group_id
            for item in content(mine_after)
        ),
    )

    request(
        "GET",
        f"/api/groups/{group_id}",
        token=token_b,
    )

    request(
        "GET",
        f"/api/groups/{group_id}",
        token=token_b,
    )

    request(
        "DELETE",
        f"/api/groups/{group_id}/members/me",
        expected=204,
        token=token_b,
    )

    mine_after_leave = request(
        "GET",
        "/api/groups/mine",
        token=token_b,
        query=query,
    )

    check(
        "Leave invalidates membership cache",
        content(mine_after_leave) == [],
    )

    request(
        "DELETE",
        f"/api/groups/{group_id}",
        expected=204,
        token=token_a,
    )

    request(
        "GET",
        f"/api/groups/{group_id}",
        expected=404,
        token=token_b,
    )

    discovery_after_delete = request(
        "GET",
        "/api/groups",
        token=token_b,
        query=query,
    )

    check(
        "Group deletion invalidates discovery",
        content(discovery_after_delete) == [],
    )

    print("\n=== PRIVATE GROUP SECURITY ===")

    private_name = (
        f"Cache Private {suite.run_id}"
    )

    private = request(
        "POST",
        "/api/groups",
        expected=201,
        token=token_a,
        payload={
            "name": private_name,
            "description": "Private cache regression",
            "visibility": "PRIVATE",
        },
    )

    private_id = private["id"]

    partial = request(
        "GET",
        "/api/groups",
        token=token_b,
        query={
            "search": "Cache Private",
            "size": 100,
        },
    )

    check(
        "Private group remains hidden from partial search",
        all(
            item["id"] != private_id
            for item in content(partial)
        ),
    )

    exact = request(
        "GET",
        "/api/groups",
        token=token_b,
        query={
            "search": private_name,
        },
    )

    check(
        "Private group exact-name discovery is preserved",
        any(
            item["id"] == private_id
            for item in content(exact)
        ),
    )

    for _ in range(2):

        request(
            "GET",
            f"/api/groups/{private_id}/members",
            expected=403,
            token=token_b,
        )

    request(
        "GET",
        f"/api/groups/{private_id}/members",
        token=token_a,
    )

    request(
        "DELETE",
        f"/api/groups/{private_id}",
        expected=204,
        token=token_a,
    )

    print("\n=== DAILY CHALLENGE CACHE ===")

    challenge_a = request(
        "GET",
        "/api/challenges/today",
        token=token_a,
    )

    challenge_b = request(
        "GET",
        "/api/challenges/today",
        token=token_b,
    )

    check(
        "Both users initially have incomplete challenge",
        not challenge_a["completed"]
        and not challenge_b["completed"],
    )

    request(
        "POST",
        "/api/challenges/today/submit",
        token=token_a,
        payload={
            "selectedOption": "A",
        },
    )

    completed = request(
        "GET",
        "/api/challenges/today",
        token=token_a,
    )

    other_user = request(
        "GET",
        "/api/challenges/today",
        token=token_b,
    )

    check(
        "Submission invalidates challenge cache",
        completed["completed"] is True,
    )

    check(
        "Another user cannot access completed answers",
        other_user["completed"] is False
        and other_user.get("correctOption") is None
        and other_user.get("explanation") is None,
    )

    print("\n=== REDIS FAILURE AND RECOVERY ===")

    request(
        "GET",
        profile_path,
        token=token_a,
    )

    request(
        "GET",
        profile_path,
        token=token_a,
    )

    try:

        subprocess.run(
            [
                "docker",
                "compose",
                "pause",
                "redis",
            ],
            check=True,
        )

        fallback = request(
            "GET",
            profile_path,
            token=token_a,
        )

        check(
            "Database fallback works while Redis is unavailable",
            fallback["id"] == alice["id"],
        )

        request(
            "PATCH",
            profile_path,
            token=token_a,
            payload={
                "displayName": "Updated During Redis Failure",
                "bio": "GSS-29 failure recovery",
            },
        )

        during_failure = request(
            "GET",
            profile_path,
            token=token_a,
        )

        check(
            "Writes remain available during Redis failure",
            during_failure["displayName"]
            == "Updated During Redis Failure",
        )

    finally:

        subprocess.run(
            [
                "docker",
                "compose",
                "unpause",
                "redis",
            ],
            check=True,
        )

    time.sleep(2)

    check(
        "Redis is available after recovery",
        redis_command("PING") == "PONG",
    )

    recovered = request(
        "GET",
        profile_path,
        token=token_a,
    )

    check(
        "Old cache is not reused after Redis recovery",
        recovered["displayName"]
        == "Updated During Redis Failure",
    )

    print("\n=== CACHE STATISTICS ===")

    stats = redis_stats()

    print(stats)

    check(
        "Redis contains cached entries",
        int(redis_command("DBSIZE")) > 0,
    )

    check(
        "Cache hits were observed",
        stats["keyspace_hits"] > 0,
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

        wait_for_system(suite)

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
