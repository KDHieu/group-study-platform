import argparse
import json
import sys
import time
import uuid

from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class RegressionSuite:

    def __init__(self, base_url):
        self.base_url = base_url.rstrip("/")
        self.passed = 0
        self.failed = 0
        self.run_id = uuid.uuid4().hex[:10]

    def check(self, name, condition):
        if not condition:
            self.failed += 1
            print(f"[FAIL] {name}")
            raise AssertionError(name)

        self.passed += 1
        print(f"[PASS] {name}")

    def request(
        self,
        method,
        path,
        expected=200,
        token=None,
        payload=None,
        query=None,
    ):
        url = self.base_url + path

        if query:
            url += "?" + urlencode(query)

        headers = {
            "Accept": "application/json"
        }

        if token:
            headers["Authorization"] = f"Bearer {token}"

        data = None

        if payload is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload).encode("utf-8")

        request = Request(
            url,
            data=data,
            headers=headers,
            method=method,
        )

        started = time.perf_counter()

        try:
            with urlopen(request, timeout=30) as response:
                status = response.status
                raw = response.read()

        except HTTPError as error:
            status = error.code
            raw = error.read()

        elapsed = (time.perf_counter() - started) * 1000

        if status != expected:
            self.failed += 1

            print(
                f"[FAIL] {method} {path}: "
                f"expected {expected}, received {status}"
            )

            # Avoid printing authentication tokens.
            if not path.startswith("/api/auth"):
                print(raw.decode("utf-8", errors="replace")[:1000])

            raise AssertionError(
                f"Unexpected HTTP status: {status}"
            )

        self.passed += 1

        print(
            f"[PASS] {method} {path} "
            f"-> {status} ({elapsed:.1f} ms)"
        )

        if not raw:
            return None

        return json.loads(raw.decode("utf-8"))

    def register_user(self, suffix):
        username = f"gss23_{self.run_id}_{suffix}"

        payload = {
            "username": username,
            "email": f"{username}@example.com",
            "password": "RegressionTest123!",
        }

        user = self.request(
            "POST",
            "/api/auth/register",
            expected=201,
            payload=payload,
        )

        return {
            **payload,
            "id": user["id"],
        }

    def login(self, user):
        response = self.request(
            "POST",
            "/api/auth/login",
            payload={
                "email": user["email"],
                "password": user["password"],
            },
        )

        self.check(
            "Login returns access token",
            bool(response.get("accessToken")),
        )

        self.check(
            "Login returns correct user",
            response["user"]["id"] == user["id"],
        )

        return response["accessToken"]

    @staticmethod
    def content(page):
        if isinstance(page, list):
            return page

        return page["content"]

    def run(self):
        print("=" * 60)
        print("GSS-23 API FUNCTIONAL REGRESSION")
        print(f"Target: {self.base_url}")
        print(f"Run ID: {self.run_id}")
        print("=" * 60)

        # ==================================================
        # 1. AUTHENTICATION
        # ==================================================

        print("\n=== AUTHENTICATION ===")

        self.request(
            "GET",
            "/api/auth/me",
            expected=401,
        )

        alice = self.register_user("alice")
        bob = self.register_user("bob")

        self.request(
            "POST",
            "/api/auth/register",
            expected=409,
            payload={
                "username": alice["username"],
                "email": alice["email"],
                "password": alice["password"],
            },
        )

        self.request(
            "POST",
            "/api/auth/login",
            expected=401,
            payload={
                "email": alice["email"],
                "password": "incorrect-password",
            },
        )

        token_a = self.login(alice)
        token_b = self.login(bob)

        me = self.request(
            "GET",
            "/api/auth/me",
            token=token_a,
        )

        self.check(
            "JWT identifies authenticated user",
            me["id"] == alice["id"],
        )

        self.request(
            "GET",
            "/api/auth/me",
            expected=401,
            token="invalid-token",
        )

        # ==================================================
        # 2. PROFILE
        # ==================================================

        print("\n=== PROFILE ===")

        profile = self.request(
            "GET",
            "/api/users/me/profile",
            token=token_a,
        )

        self.check(
            "Profile belongs to authenticated user",
            profile["id"] == alice["id"],
        )

        self.request(
            "PATCH",
            "/api/users/me/profile",
            token=token_a,
            payload={
                "displayName": "Regression Alice",
                "bio": "Automated regression test",
            },
        )

        profile = self.request(
            "GET",
            f"/api/users/{alice['id']}/profile",
            token=token_b,
        )

        self.check(
            "Profile changes are persisted",
            profile["displayName"] == "Regression Alice",
        )

        users = self.request(
            "GET",
            "/api/users/search",
            token=token_b,
            query={
                "query": alice["username"],
                "page": 0,
                "size": 20,
            },
        )

        self.check(
            "User search returns matching account",
            any(
                user["id"] == alice["id"]
                for user in self.content(users)
            ),
        )

        # ==================================================
        # 3. FRIEND MANAGEMENT
        # ==================================================

        print("\n=== FRIEND MANAGEMENT ===")

        self.request(
            "POST",
            f"/api/messages/{bob['id']}",
            expected=403,
            token=token_a,
            payload={"content": "Not friends yet"},
        )

        friend_request = self.request(
            "POST",
            f"/api/friends/requests/{bob['id']}",
            expected=201,
            token=token_a,
        )

        request_id = friend_request["id"]

        self.check(
            "Friend request is pending",
            friend_request["status"] == "PENDING",
        )

        incoming = self.request(
            "GET",
            "/api/friends/requests/incoming",
            token=token_b,
        )

        self.check(
            "Receiver sees incoming request",
            any(
                item["id"] == request_id
                for item in incoming
            ),
        )

        self.request(
            "POST",
            f"/api/friends/requests/{request_id}/accept",
            token=token_b,
        )

        friends = self.request(
            "GET",
            "/api/friends",
            token=token_a,
        )

        self.check(
            "Accepted friendship exists",
            any(
                item["friend"]["id"] == bob["id"]
                for item in friends
            ),
        )

        # ==================================================
        # 4. PUBLIC STUDY GROUP
        # ==================================================

        print("\n=== PUBLIC GROUP ===")

        public_name = f"Regression Public {self.run_id}"

        public_group = self.request(
            "POST",
            "/api/groups",
            expected=201,
            token=token_a,
            payload={
                "name": public_name,
                "description": "Public regression group",
                "visibility": "PUBLIC",
            },
        )

        public_id = public_group["id"]

        self.check(
            "Public group has correct owner",
            public_group["ownerId"] == alice["id"],
        )

        groups = self.request(
            "GET",
            "/api/groups",
            token=token_b,
            query={"search": public_name},
        )

        self.check(
            "Public group is discoverable",
            any(
                item["id"] == public_id
                for item in self.content(groups)
            ),
        )

        self.request(
            "POST",
            f"/api/groups/{public_id}/join",
            expected=204,
            token=token_b,
        )

        self.request(
            "POST",
            f"/api/groups/{public_id}/join",
            expected=409,
            token=token_b,
        )

        members = self.request(
            "GET",
            f"/api/groups/{public_id}/members",
            token=token_a,
        )

        self.check(
            "Public group has both members",
            {item["userId"] for item in members}
            == {alice["id"], bob["id"]},
        )

        self.request(
            "DELETE",
            f"/api/groups/{public_id}",
            expected=403,
            token=token_b,
        )

        # ==================================================
        # 5. PRIVATE STUDY GROUP
        # ==================================================

        print("\n=== PRIVATE GROUP ===")

        private_name = f"Regression Private {self.run_id}"

        private_group = self.request(
            "POST",
            "/api/groups",
            expected=201,
            token=token_a,
            payload={
                "name": private_name,
                "description": "Private regression group",
                "visibility": "PRIVATE",
            },
        )

        private_id = private_group["id"]

        groups = self.request(
            "GET",
            "/api/groups",
            token=token_b,
            query={
                "search": "Regression Private",
                "size": 100,
            },
        )

        self.check(
            "Private group is hidden from partial search",
            all(
                item["id"] != private_id
                for item in self.content(groups)
            ),
        )

        groups = self.request(
            "GET",
            "/api/groups",
            token=token_b,
            query={"search": private_name},
        )

        self.check(
            "Private group supports exact-name search",
            any(
                item["id"] == private_id
                for item in self.content(groups)
            ),
        )

        self.request(
            "GET",
            f"/api/groups/{private_id}/members",
            expected=403,
            token=token_b,
        )

        self.request(
            "GET",
            f"/api/groups/{private_id}/messages",
            expected=403,
            token=token_b,
        )

        self.request(
            "POST",
            f"/api/groups/{private_id}/join",
            expected=204,
            token=token_b,
        )

        join_request = self.request(
            "GET",
            f"/api/groups/{private_id}/join-request/me",
            token=token_b,
        )

        join_id = join_request["id"]

        self.check(
            "Private join request is pending",
            join_request["status"] == "PENDING",
        )

        self.request(
            "POST",
            f"/api/groups/{private_id}/join-requests/"
            f"{join_id}/approve",
            expected=403,
            token=token_b,
        )

        self.request(
            "POST",
            f"/api/groups/{private_id}/join-requests/"
            f"{join_id}/approve",
            expected=204,
            token=token_a,
        )

        join_request = self.request(
            "GET",
            f"/api/groups/{private_id}/join-request/me",
            token=token_b,
        )

        self.check(
            "Private join request is approved",
            join_request["status"] == "APPROVED",
        )

        my_groups = self.request(
            "GET",
            "/api/groups/mine",
            token=token_b,
        )

        self.check(
            "My groups contains public and private groups",
            {public_id, private_id}.issubset(
                {
                    item["id"]
                    for item in self.content(my_groups)
                }
            ),
        )

        # ==================================================
        # 6. STUDY ROOM
        # ==================================================

        print("\n=== STUDY ROOM ===")

        self.request(
            "GET",
            f"/api/groups/{private_id}/messages",
            token=token_b,
        )

        self.request(
            "GET",
            f"/api/groups/{private_id}/call-rooms",
            token=token_b,
        )

        room = self.request(
            "POST",
            f"/api/groups/{private_id}/call-rooms",
            expected=201,
            token=token_a,
            payload={"name": "Regression Room"},
        )

        room_id = room["id"]

        rooms = self.request(
            "GET",
            f"/api/groups/{private_id}/call-rooms",
            token=token_b,
        )

        self.check(
            "Created call room is visible to members",
            any(item["id"] == room_id for item in rooms),
        )

        video = self.request(
            "POST",
            f"/api/groups/{private_id}/call-rooms/"
            f"{room_id}/token",
            token=token_b,
        )

        self.check(
            "LiveKit token is generated",
            bool(video.get("token")),
        )

        # ==================================================
        # 7. DIRECT MESSAGING
        # ==================================================

        print("\n=== DIRECT MESSAGING ===")

        message_text = f"Regression message {self.run_id}"

        message = self.request(
            "POST",
            f"/api/messages/{bob['id']}",
            expected=201,
            token=token_a,
            payload={"content": message_text},
        )

        self.check(
            "Direct message has correct sender and receiver",
            message["senderId"] == alice["id"]
            and message["receiverId"] == bob["id"],
        )

        history = self.request(
            "GET",
            f"/api/messages/{alice['id']}",
            token=token_b,
            query={"page": 0, "size": 30},
        )

        self.check(
            "Receiver can retrieve persisted message",
            any(
                item["id"] == message["id"]
                and item["content"] == message_text
                for item in self.content(history)
            ),
        )

        conversations = self.request(
            "GET",
            "/api/messages/conversations",
            token=token_b,
        )

        self.check(
            "Conversation appears in receiver inbox",
            any(
                item["userId"] == alice["id"]
                for item in conversations
            ),
        )

        # ==================================================
        # 8. DAILY CHALLENGE
        # ==================================================

        print("\n=== DAILY CHALLENGE ===")

        challenge = self.request(
            "GET",
            "/api/challenges/today",
            token=token_a,
        )

        self.check(
            "Daily challenge contains four options",
            len(challenge["options"]) == 4,
        )

        self.check(
            "New user has not completed challenge",
            challenge["completed"] is False,
        )

        self.check(
            "Correct answer is hidden before submission",
            challenge.get("correctOption") is None,
        )

        result = self.request(
            "POST",
            "/api/challenges/today/submit",
            token=token_a,
            payload={"selectedOption": "A"},
        )

        self.check(
            "Challenge submission is completed",
            result["completed"] is True,
        )

        self.check(
            "Correct answer is revealed after submission",
            result.get("correctOption") in ("A", "B", "C", "D"),
        )

        self.request(
            "POST",
            "/api/challenges/today/submit",
            expected=409,
            token=token_a,
            payload={"selectedOption": "A"},
        )

        history = self.request(
            "GET",
            "/api/challenges/history",
            token=token_a,
            query={"page": 0, "size": 20},
        )

        self.check(
            "Challenge history contains submitted attempt",
            any(
                item["challengeId"] == challenge["id"]
                for item in self.content(history)
            ),
        )

        streak = self.request(
            "GET",
            "/api/challenges/streak",
            token=token_a,
        )

        self.check(
            "First completed challenge creates streak",
            streak["currentStreak"] == 1
            and streak["longestStreak"] == 1
            and streak["completedChallenges"] == 1,
        )

        # ==================================================
        # 9. LEAVE AND DELETE GROUP
        # ==================================================

        print("\n=== GROUP CLEANUP ===")

        self.request(
            "DELETE",
            f"/api/groups/{public_id}/members/me",
            expected=204,
            token=token_b,
        )

        self.request(
            "DELETE",
            f"/api/groups/{public_id}",
            expected=204,
            token=token_a,
        )

        self.request(
            "GET",
            f"/api/groups/{public_id}",
            expected=404,
            token=token_a,
        )

        self.request(
            "DELETE",
            f"/api/friends/{bob['id']}",
            expected=204,
            token=token_a,
        )

        self.request(
            "POST",
            f"/api/messages/{bob['id']}",
            expected=403,
            token=token_a,
            payload={"content": "Friendship removed"},
        )

    def summary(self):
        print("\n" + "=" * 60)
        print("REGRESSION SUMMARY")
        print("=" * 60)
        print(f"Total checks: {self.passed + self.failed}")
        print(f"Passed:       {self.passed}")
        print(f"Failed:       {self.failed}")
        print(f"Run ID:       {self.run_id}")

        if self.failed == 0:
            print("RESULT: PASS")
        else:
            print("RESULT: FAIL")


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:18080",
    )

    args = parser.parse_args()

    suite = RegressionSuite(args.base_url)

    try:
        suite.run()

    except Exception as error:
        if suite.failed == 0:
            suite.failed += 1

        print(f"\nExecution stopped: {error}")

    finally:
        suite.summary()

    return 0 if suite.failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())