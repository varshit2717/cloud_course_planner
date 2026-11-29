import sys
import json
import logging
import os
import time
from pathlib import Path

from starlette.types import ASGIApp, Receive, Scope, Send


NAMESPACE = "CloudCoursePlanner"

logger = logging.getLogger("cloudwatch_metrics")
logger.setLevel(logging.INFO)
logger.propagate = False



def setup_cloudwatch_logging():
    """Configure JSON metrics output for local or Docker use."""

    if os.getenv(
        "CLOUDWATCH_LOGGING_ENABLED", "false"
    ).lower() != "true":
        return

    if logger.handlers:
        return

    output = os.getenv(
        "CLOUDWATCH_LOG_OUTPUT", "file"
    ).lower()

    if output == "stdout":
        handler = logging.StreamHandler(sys.stdout)

    elif output == "file":
        log_path = Path(
            os.getenv(
                "CLOUDWATCH_LOG_PATH",
                "logs/cloudwatch-metrics.jsonl"
            )
        )

        log_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        handler = logging.FileHandler(
            log_path,
            encoding="utf-8"
        )

    else:
        raise ValueError(
            "CLOUDWATCH_LOG_OUTPUT must be 'file' or 'stdout'"
        )

    handler.setFormatter(
        logging.Formatter("%(message)s")
    )

    logger.addHandler(handler)



def record_request(version, method, path, status_code, latency_ms):
    """Write one CloudWatch EMF event per request."""

    if os.getenv("CLOUDWATCH_LOGGING_ENABLED", "false").lower() != "true":
        return

    timed_out = status_code == 504

    event = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [
                {
                    "Namespace": NAMESPACE,
                    "Dimensions": [["Version"]],
                    "Metrics": [
                        {"Name": "RequestCount", "Unit": "Count"},
                        {"Name": "ErrorCount", "Unit": "Count"},
                        {"Name": "TimeoutCount", "Unit": "Count"},
                        {"Name": "LatencyMs", "Unit": "Milliseconds"}
                    ]
                }
            ]
        },
        "Version": version,
        "RequestCount": 1,
        "ErrorCount": int(status_code >= 500),
        "TimeoutCount": int(timed_out),
        "LatencyMs": round(latency_ms, 3),
        "Method": method,
        "Path": path,
        "StatusCode": status_code
    }

    logger.info(json.dumps(event))


class CloudWatchMiddleware:
    def __init__(self, app: ASGIApp, version: str):
        self.app = app
        self.version = version
        setup_cloudwatch_logging()

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send
    ):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        start = time.perf_counter()
        status_code = 500

        async def monitored_send(message):
            nonlocal status_code

            if message["type"] == "http.response.start":
                status_code = message["status"]

            await send(message)

        try:
            await self.app(scope, receive, monitored_send)
        except Exception:
            status_code = 500
            raise
        finally:
            latency_ms = (
                time.perf_counter() - start
            ) * 1000

            record_request(
                version=self.version,
                method=scope["method"],
                path=scope["path"],
                status_code=status_code,
                latency_ms=latency_ms
            )
