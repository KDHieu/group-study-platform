"""
GSS-33 Valet Key regression.

Tests upload grants, membership authorization,
object validation, direct downloads, grant replay,
and legacy API compatibility.
"""

import argparse
import time

from urllib.parse import urlsplit, urlunsplit, parse_qs

import requests

from api_regression import RegressionSuite


# Deterministic binary test payload.
# Used for transport integrity, not audio playback.
AUDIO = b"OggS" + bytes(range(256)) * 4096

CONTENT_TYPE = "audio/ogg"

DURATION_MS = 3000


def wait_ready(base_url):

    deadline = time.monotonic() + 120

    while time.monotonic() < deadline:

        try:

            response = requests.get(
                base_url + "/api/auth/me",
                timeout=3,
            )

            if response.status_code == 401:
                return

        except requests.RequestException:
            pass

        time.sleep(2)

    raise RuntimeError("System readiness timeout")


def raw_request(
    base_url,
    method,
    path,
    token=None,
    **kwargs,
):

    headers = {}

    if token:

        headers["Authorization"] = f"Bearer {token}"

    return requests.request(
        method,
        base_url + path,
        headers=headers,
        timeout=30,
        **kwargs,
    )


def run(suite):

    base_url = suite.base_url.rstrip("/")

    wait_ready(base_url)

    owner = suite.register_user("valet_owner")

    outsider = suite.register_user("valet_outsider")

    owner_token = suite.login(owner)

    outsider_token = suite.login(outsider)

    group = suite.request(
        "POST",
        "/api/groups",
        expected=201,
        token=owner_token,
        payload={
            "name": f"Valet Key {suite.run_id}",
            "description": "GSS-33 regression",
            "visibility": "PRIVATE",
        },
    )

    group_id = group["id"]

    base_path = f"/api/groups/{group_id}"

    upload_path = base_path + "/messages/audio/uploads"

    def grant_payload(size=len(AUDIO)):

        return {
            "contentType": CONTENT_TYPE,
            "size": size,
            "durationMs": DURATION_MS,
        }

    def issue(size=len(AUDIO)):

        return suite.request(
            "POST",
            upload_path,
            token=owner_token,
            payload=grant_payload(size),
        )

    def complete_path(grant):

        return (
            upload_path
            + "/"
            + grant["uploadId"]
            + "/complete"
        )

    def put(grant, content=AUDIO, content_type=CONTENT_TYPE):

        return requests.put(
            grant["url"],
            data=content,
            headers={"Content-Type": content_type},
            timeout=30,
        )

    def check(name, condition):

        suite.check(name, condition)

    try:

        print("\n=== AUTHORIZATION ===")

        response = raw_request(
            base_url,
            "POST",
            upload_path,
            json=grant_payload(),
        )

        check(
            "Unauthenticated upload grant is denied",
            response.status_code == 401,
        )

        response = raw_request(
            base_url,
            "POST",
            upload_path,
            outsider_token,
            json=grant_payload(),
        )

        check(
            "Non-member upload grant is denied",
            response.status_code == 403,
        )

        print("\n=== INPUT VALIDATION ===")

        response = raw_request(
            base_url,
            "POST",
            upload_path,
            owner_token,
            json=grant_payload(
                size=11 * 1024 * 1024
            ),
        )

        check(
            "Oversized audio grant is rejected",
            response.status_code == 400,
        )

        print("\n=== UPLOAD VERIFICATION ===")

        missing = issue()

        response = raw_request(
            base_url,
            "POST",
            complete_path(missing),
            owner_token,
        )

        check(
            "Missing upload cannot be committed",
            response.status_code == 409,
        )

        wrong_size = issue()

        check(
            "Wrong-size object reaches staging",
            put(wrong_size, AUDIO[:-1]).status_code == 200,
        )

        response = raw_request(
            base_url,
            "POST",
            complete_path(wrong_size),
            owner_token,
        )

        check(
            "Wrong-size object cannot be committed",
            response.status_code == 400,
        )

        wrong_type = issue()

        check(
            "Wrong-type object reaches staging",
            put(
                wrong_type,
                AUDIO,
                "application/octet-stream",
            ).status_code == 200,
        )

        response = raw_request(
            base_url,
            "POST",
            complete_path(wrong_type),
            owner_token,
        )

        check(
            "Wrong-type object cannot be committed",
            response.status_code == 400,
        )

        print("\n=== DIRECT UPLOAD ===")

        grant = issue()

        check(
            "Upload grant uses PUT",
            grant["method"] == "PUT",
        )

        check(
            "Upload grant expires after 120 seconds",
            grant["expiresInSeconds"] == 120,
        )

        query = parse_qs(
            urlsplit(grant["url"]).query
        )

        check(
            "Signature has a bounded expiration",
            query.get("X-Amz-Expires") == ["120"],
        )

        check(
            "Audio uploads directly to MinIO",
            put(grant).status_code == 200,
        )

        response = raw_request(
            base_url,
            "POST",
            complete_path(grant),
            outsider_token,
        )

        check(
            "Non-member cannot complete another upload",
            response.status_code == 403,
        )

        message = suite.request(
            "POST",
            complete_path(grant),
            expected=201,
            token=owner_token,
        )

        check(
            "Completion creates an audio message",
            message["type"] == "AUDIO",
        )

        check(
            "Audio duration is preserved",
            message["durationMs"] == DURATION_MS,
        )

        message_id = message["id"]

        response = raw_request(
            base_url,
            "POST",
            complete_path(grant),
            owner_token,
        )

        check(
            "Upload grant cannot create duplicate messages",
            response.status_code in (404, 409),
        )

        print("\n=== DIRECT DOWNLOAD ===")

        download_path = (
            base_path
            + "/messages/"
            + message_id
            + "/audio/download-url"
        )

        response = raw_request(
            base_url,
            "GET",
            download_path,
            outsider_token,
        )

        check(
            "Non-member download grant is denied",
            response.status_code == 403,
        )

        download = suite.request(
            "GET",
            download_path,
            token=owner_token,
        )

        check(
            "Download grant uses GET",
            download["method"] == "GET",
        )

        response = requests.get(
            download["url"],
            timeout=30,
        )

        check(
            "Direct download preserves all bytes",
            response.status_code == 200
            and response.content == AUDIO,
        )

        parts = urlsplit(download["url"])

        anonymous_url = urlunsplit(
            (
                parts.scheme,
                parts.netloc,
                parts.path,
                "",
                "",
            )
        )

        response = requests.get(
            anonymous_url,
            timeout=30,
        )

        check(
            "Private object cannot be read without signature",
            response.status_code in (401, 403, 404),
        )

        response = requests.put(
            download["url"],
            data=b"Unauthorized overwrite",
            timeout=30,
        )

        check(
            "GET grant cannot overwrite the object",
            response.status_code in (400, 403, 405),
        )

        print("\n=== STAGING REPLAY ===")

        response = put(
            grant,
            b"Changed staging data",
        )

        check(
            "Replay behavior is bounded to staging",
            response.status_code in (200, 403),
        )

        response = requests.get(
            download["url"],
            timeout=30,
        )

        check(
            "Replaying PUT cannot change committed audio",
            response.status_code == 200
            and response.content == AUDIO,
        )

        print("\n=== LEGACY COMPATIBILITY ===")

        legacy_path = (
            base_path
            + "/messages/"
            + message_id
            + "/audio"
        )

        response = raw_request(
            base_url,
            "GET",
            legacy_path,
            owner_token,
        )

        check(
            "Legacy audio API reads committed object",
            response.status_code == 200
            and response.content == AUDIO,
        )

        response = raw_request(
            base_url,
            "GET",
            legacy_path,
            outsider_token,
        )

        check(
            "Legacy private media remains protected",
            response.status_code == 403,
        )

        history = suite.request(
            "GET",
            base_path + "/messages",
            token=owner_token,
        )

        check(
            "Committed audio appears in chat history",
            any(
                item["id"] == message_id
                for item in suite.content(history)
            ),
        )

    finally:

        suite.request(
            "DELETE",
            base_path,
            expected=204,
            token=owner_token,
        )


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8080",
    )

    args = parser.parse_args()

    suite = RegressionSuite(args.base_url)

    try:

        run(suite)

    except Exception as exception:

        if suite.failed == 0:
            suite.failed += 1

        print(f"\nExecution stopped: {exception}")

    finally:

        suite.summary()

    return 0 if suite.failed == 0 else 1


if __name__ == "__main__":

    raise SystemExit(main())
