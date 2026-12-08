"""
GSS-28 - Health Endpoint Monitoring.

External monitoring agent for the Group Study Platform.
Supports both baseline and dedicated health probes.
"""

import argparse
import json
import os
import socket
import time

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


DEFAULT_GATEWAY = "http://127.0.0.1:8080"
DEFAULT_BACKEND = "http://127.0.0.1:8081"
DEFAULT_INTERVAL = 2.0
DEFAULT_TIMEOUT = 2.0


def http_probe(
    url,
    expected_status=200,
    require_up=False,
    token=None,
    timeout=DEFAULT_TIMEOUT,
):
    """
    Send an HTTP probe and validate the response.

    Actuator probes validate both the HTTP status
    and the reported application health status.
    """

    started = time.perf_counter()

    headers = {
        "Accept": "application/json"
    }

    if token:
        headers["Authorization"] = f"Bearer {token}"

    request = Request(
        url,
        headers=headers,
        method="GET",
    )

    status = None
    raw = b""
    error = None
    state = "UNREACHABLE"

    try:

        with urlopen(
            request,
            timeout=timeout,
        ) as response:

            status = response.status
            raw = response.read()

    except HTTPError as exception:

        status = exception.code
        raw = exception.read()

    except (URLError, TimeoutError, OSError) as exception:

        error = str(exception)

        reason = getattr(
            exception,
            "reason",
            exception,
        )

        if isinstance(reason, TimeoutError):
            state = "TIMEOUT"

    body = None

    if raw:

        try:

            body = json.loads(
                raw.decode("utf-8")
            )

        except (ValueError, UnicodeError):

            body = None

    if status is not None:

        healthy = status == expected_status

        if require_up:

            healthy = (
                healthy
                and isinstance(body, dict)
                and body.get("status") == "UP"
            )

        state = "UP" if healthy else "DOWN"

    elapsed_ms = (
        time.perf_counter() - started
    ) * 1000

    return {
        "state": state,
        "http_status": status,
        "latency_ms": round(elapsed_ms, 3),
        "reported_status": (
            body.get("status")
            if isinstance(body, dict)
            else None
        ),
        "error": error,
    }


def tcp_probe(
    host,
    port,
    timeout=DEFAULT_TIMEOUT,
):
    """
    Check TCP reachability.

    This is a connectivity check only, not a
    complete application-level health check.
    """

    started = time.perf_counter()

    state = "UP"
    error = None

    try:

        with socket.create_connection(
            (host, port),
            timeout=timeout,
        ):
            pass

    except (TimeoutError, OSError) as exception:

        state = "DOWN"
        error = str(exception)

    elapsed_ms = (
        time.perf_counter() - started
    ) * 1000

    return {
        "state": state,
        "probe_type": "tcp_reachability",
        "latency_ms": round(elapsed_ms, 3),
        "error": error,
    }


def sample(
    gateway=DEFAULT_GATEWAY,
    backend=DEFAULT_BACKEND,
    mode="health",
    functional_token=None,
    minio=None,
    livekit=None,
    timeout=DEFAULT_TIMEOUT,
):
    """
    Collect one monitoring sample.

    Baseline mode checks the legacy HTTP 401 probe.

    Health mode checks dedicated liveness and
    readiness endpoints in addition to the legacy probe.

    An authenticated functional probe is optional.
    """

    if mode not in ("baseline", "health"):
        raise ValueError("Unsupported monitoring mode")

    gateway = gateway.rstrip("/")
    backend = backend.rstrip("/")

    started = time.monotonic()

    probes = {
        "legacy_gateway": lambda: http_probe(
            gateway + "/api/auth/me",
            expected_status=401,
            timeout=timeout,
        )
    }

    if mode == "health":

        for name, base in [
            ("gateway", gateway),
            ("backend", backend),
        ]:

            for kind in [
                "liveness",
                "readiness",
            ]:

                probes[f"{name}_{kind}"] = (
                    lambda url=base, endpoint=kind:
                    http_probe(
                        url
                        + "/actuator/health/"
                        + endpoint,
                        require_up=True,
                        timeout=timeout,
                    )
                )

    if functional_token:

        probes["functional_profile"] = (
            lambda: http_probe(
                gateway + "/api/users/me/profile",
                token=functional_token,
                timeout=timeout,
            )
        )

    if minio:

        probes["minio"] = (
            lambda: http_probe(
                minio.rstrip("/")
                + "/minio/health/live",
                timeout=timeout,
            )
        )

    if livekit:

        host, port = livekit

        probes["livekit"] = (
            lambda: tcp_probe(
                host,
                port,
                timeout=timeout,
            )
        )

    # Run independent probes concurrently to avoid
    # accumulating the waiting time of each dependency.
    with ThreadPoolExecutor(
        max_workers=len(probes)
    ) as executor:

        futures = {
            name: executor.submit(probe)
            for name, probe in probes.items()
        }

        results = {
            name: future.result()
            for name, future in futures.items()
        }

    readiness = None

    if mode == "health":

        readiness = (
            results["gateway_readiness"]["state"] == "UP"
            and
            results["backend_readiness"]["state"] == "UP"
        )

    elapsed_ms = (
        time.monotonic() - started
    ) * 1000

    return {
        "timestamp": datetime.now(
            timezone.utc
        ).isoformat(),

        "mode": mode,

        "system_ready": readiness,

        "sample_duration_ms": round(
            elapsed_ms,
            3,
        ),

        "probes": results,
    }


def main():

    parser = argparse.ArgumentParser(
        description=(
            "External health monitoring agent "
            "for Group Study Platform."
        )
    )

    parser.add_argument(
        "--gateway",
        default=DEFAULT_GATEWAY,
        help="Gateway base URL",
    )

    parser.add_argument(
        "--backend",
        default=DEFAULT_BACKEND,
        help="Backend base URL",
    )

    parser.add_argument(
        "--mode",
        choices=[
            "health",
            "baseline",
        ],
        default="health",
    )

    parser.add_argument(
        "--minio",
        help="Optional MinIO base URL",
    )

    parser.add_argument(
        "--livekit",
        help=(
            "Optional LiveKit TCP address, "
            "e.g. 127.0.0.1:7880"
        ),
    )

    parser.add_argument(
        "--interval",
        type=float,
        default=DEFAULT_INTERVAL,
        help="Monitoring interval in seconds",
    )

    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help="Probe timeout in seconds",
    )

    parser.add_argument(
        "--samples",
        type=int,
        default=0,
        help="Number of samples; 0 means continuous",
    )

    parser.add_argument(
        "--functional-probe",
        action="store_true",
        help=(
            "Enable authenticated profile probe "
            "using GSS_MONITOR_TOKEN"
        ),
    )

    args = parser.parse_args()

    if args.interval <= 0:

        parser.error(
            "Monitoring interval must be positive"
        )

    if args.timeout <= 0:

        parser.error(
            "Probe timeout must be positive"
        )

    if args.samples < 0:

        parser.error(
            "Number of samples must not be negative"
        )

    livekit = None

    if args.livekit:

        try:

            host, port = args.livekit.rsplit(
                ":",
                1,
            )

            port = int(port)

            if not host or not 1 <= port <= 65535:
                raise ValueError("Invalid address")

            livekit = (
                host,
                port,
            )

        except ValueError:

            parser.error(
                "LiveKit address must be host:port"
            )

    functional_token = None

    if args.functional_probe:

        functional_token = os.environ.get(
            "GSS_MONITOR_TOKEN"
        )

        if not functional_token:

            parser.error(
                "GSS_MONITOR_TOKEN is required "
                "when --functional-probe is enabled"
            )

    index = 0

    try:

        while (
            args.samples == 0
            or index < args.samples
        ):

            started = time.monotonic()

            result = sample(
                gateway=args.gateway,
                backend=args.backend,
                mode=args.mode,
                functional_token=functional_token,
                minio=args.minio,
                livekit=livekit,
                timeout=args.timeout,
            )

            print(
                json.dumps(result),
                flush=True,
            )

            index += 1

            if (
                args.samples
                and index >= args.samples
            ):
                break

            elapsed = (
                time.monotonic() - started
            )

            time.sleep(
                max(
                    0,
                    args.interval - elapsed,
                )
            )

    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
