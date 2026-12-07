"""Run an automated canary against a single gateway with the watchdog enabled."""

import argparse
import asyncio
import csv
import getpass
import ipaddress
import json
import math
import os
import re
import signal
import time
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import boto3
import httpx
from botocore.config import Config


STAGES = (0, 10, 25, 50, 100)
RATE, DURATION = 2, 120
PLANNED_REQUESTS = RATE * DURATION
MAX_COST, MAX_AVG = 1.0, 0.001
HEARTBEAT_INTERVAL = 10
HEARTBEAT_TIMEOUT = 60
LOG_ATTEMPTS, LOG_INTERVAL = 19, 10
PRIVATE_VPC_RANGES = tuple(ipaddress.ip_network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
CASES = [
    ([], ["COEN-6311", "COMP-6481", "ELEC-6851"]),
    (["COMP-6481"], ["COEN-6311", "COEN-6313", "ELEC-6851"]),
    (["COMP-6481", "ELEC-6851"], ["COEN-6311", "COEN-6313", "COEN-6841", "COEN-6861"]),
    (["COEN-6311", "ELEC-6851"], ["COEN-6731", "COEN-6841", "COEN-6861", "COMP-6481"]),
]
AWS_CONFIG = Config(connect_timeout=5, read_timeout=10, retries={"total_max_attempts": 2})
GATEWAY_NAMESPACE = "CloudCoursePlanner/Gateway"
BEDROCK_NAMESPACE = "CloudCoursePlanner/Bedrock"
FAULT_REASON = "v2 error-rate threshold exceeded"
WATCHDOG_REASON = "Controller heartbeat expired"
CSV_FIELDS = ("index", "request_id", "completed", "status", "version", "correct", "error", "latency_ms")


class ExperimentError(RuntimeError):
    pass


class HeartbeatLost(ExperimentError):
    pass


def p95(values):
    return sorted(values)[math.ceil(.95 * len(values)) - 1] if values else None


def logs_between(logs, group, start, end, pattern):
    events = {}
    for page in logs.get_paginator("filter_log_events").paginate(
        logGroupName=group, startTime=start, endTime=end, filterPattern=pattern,
    ):
        for event in page.get("events", []):
            try:
                data = json.loads(event["message"])
            except ValueError:
                continue
            if isinstance(data, dict):
                events[event["eventId"]] = data
    return list(events.values())


def stage_records(logs, group, start, stage):
    records = {"gateway": [], "costs": [], "tokens": []}
    for event in logs_between(
        logs, group, start - 5000, int(time.time() * 1000) + 5000,
        f'{{ $.CanaryStageId = "{stage}" && $.CanaryRequestId = * }}',
    ):
        if event.get("CanaryStageId") != stage or not event.get("CanaryRequestId"):
            continue
        namespaces = {
            metric.get("Namespace")
            for metric in event.get("_aws", {}).get("CloudWatchMetrics", [])
        }
        if GATEWAY_NAMESPACE in namespaces and event.get("RequestCount") == 1:
            records["gateway"].append(event)
        elif BEDROCK_NAMESPACE in namespaces:
            if event.get("CostType") == "EstimatedModelInference":
                records["costs"].append(event)
            elif event.get("BedrockCalls") == 1:
                records["tokens"].append(event)
    return records


def reconcile(rows, records):
    by_id = {}
    for name, events in records.items():
        grouped = defaultdict(list)
        for event in events:
            grouped[event["CanaryRequestId"]].append(event)
        by_id[name] = grouped

    expected = {row["request_id"]: row for row in rows}
    gateway = by_id["gateway"]
    if set(gateway) != set(expected):
        return False
    if any(
        len(gateway[key]) != 1
        or gateway[key][0].get("StatusCode") != row["status"]
        or gateway[key][0].get("Version") != row["version"]
        or row["version"] not in ("v1", "v2")
        for key, row in expected.items()
    ):
        return False

    v2 = {key for key, row in expected.items() if row["version"] == "v2"}
    if set(by_id["costs"]) != v2 or set(by_id["tokens"]) != v2:
        return False
    for key in v2:
        costs, calls = by_id["costs"][key], by_id["tokens"][key]
        if len(costs) != 1:
            return False
        cost = costs[0]
        call_count = cost.get("ExpectedBedrockCalls")
        if (
            not isinstance(call_count, int) or call_count < 1
            or len(calls) != call_count
            or {call.get("BedrockCallIndex") for call in calls} != set(range(1, call_count + 1))
            or not all(call.get("UsageComplete") is True for call in calls)
            or not all(
                all(isinstance(call.get(field), int) and call[field] >= 0 for call in calls)
                and sum(call[field] for call in calls) == cost.get(f"Total{field}")
                for field in ("InputTokens", "OutputTokens")
            )
            or not isinstance(cost.get("ModelCostUSD"), (int, float))
            or not math.isfinite(cost["ModelCostUSD"])
            or cost["ModelCostUSD"] < 0
        ):
            return False
    return True


def evaluate(weight, rows, records, previous_cost, final, planned, reconciled):
    stage_cost = sum(float(event["ModelCostUSD"]) for event in records["costs"])
    versions = {}
    for version in ("v1", "v2"):
        entries = [event for event in records["gateway"] if event["Version"] == version]
        eligible = sum(event["AvailabilityRequestCount"] for event in entries)
        errors = sum(event["ErrorCount"] for event in entries)
        versions[version] = {
            "requests": len(entries),
            "errors": errors,
            "availability": 1 - errors / eligible if eligible else None,
            "p95_ms": p95([event["AvailabilityLatencyMs"] for event in entries if "AvailabilityLatencyMs" in event]),
            "model_cost_per_request": stage_cost / len(entries) if entries and version == "v2" else None,
        }

    n2 = versions["v2"]["requests"]
    successes = [row for row in rows if row["status"] == 200]
    correct = sum(row["correct"] for row in successes)
    available = len(successes) / len(rows) if rows else 0
    latency = p95([row["latency_ms"] for row in rows])
    total_cost = previous_cost + stage_cost
    gates = {
        "planned_requests": len(rows) == planned,
        "availability": available >= .95,
        "client_latency": latency is not None and latency <= 30000,
        "correctness": bool(successes) and correct == len(successes),
        "backend_health": all(
            stats["availability"] is not None and stats["availability"] >= .95
            and stats["p95_ms"] is not None and stats["p95_ms"] <= 30000
            for stats in versions.values() if stats["requests"]
        ),
        "routing_and_sample_count": (
            n2 == 0 if weight == 0 else n2 >= 10 and (weight != 100 or n2 == len(rows))
        ),
        "average_v2_inference_cost": weight == 0 or (n2 > 0 and stage_cost / n2 <= MAX_AVG),
        "cumulative_inference_cost": total_cost <= MAX_COST,
        "log_and_token_reconciliation": reconciled,
        "traffic_unchanged": final["v2_percent"] == weight and not final["rollback_reason"],
    }
    return {
        "weight": weight, "planned": planned, "sent": len(rows), "successes": len(successes),
        "correct": correct, "availability": available, "client_p95_ms": latency,
        "versions": versions, "cost_records": len(records["costs"]),
        "bedrock_calls": len(records["tokens"]),
        "input_tokens": sum(event["InputTokens"] for event in records["tokens"]),
        "output_tokens": sum(event["OutputTokens"] for event in records["tokens"]),
        "estimated_model_cost_usd": stage_cost, "cumulative_model_cost_usd": total_cost,
        "gateway_status": final, "gates": gates, "passed": all(gates.values()),
    }


class Experiment:
    def __init__(self, client, logs, group, token, out, s3=None, bucket="", prefix="canary"):
        self.client = client
        self.logs = logs
        self.group = group
        self.controller_id = str(uuid.uuid4())
        self.out = out
        self.headers = {"X-Admin-Token": token, "X-Controller-ID": self.controller_id}
        self.s3, self.bucket, self.prefix = s3, bucket, prefix
        self.pending = {}
        self.stage_id = None
        self.registration_attempted = False
        self.heartbeat_task = None
        self.heartbeat_failed = asyncio.Event()
        self.summaries = []
        self.total_cost = 0.0
        self.active_evidence = None

    def save_json(self, name, data):
        body = json.dumps(data, indent=2, allow_nan=False).encode("utf-8")
        (self.out / name).write_bytes(body)
        self.pending[name] = body

    def save_rows(self, name, rows):
        path = self.out / name
        with path.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=CSV_FIELDS)
            writer.writeheader()
            writer.writerows(sorted(rows, key=lambda row: row["index"]))
        self.pending[name] = path.read_bytes()

    async def persist(self, *, best_effort=False):
        first_error = None
        for name, body in list(self.pending.items()):
            try:
                if self.s3 is not None:
                    key = f"{self.prefix}/{self.out.name}/{name}"
                    await asyncio.to_thread(
                        self.s3.put_object, Bucket=self.bucket, Key=key,
                        Body=body, ServerSideEncryption="AES256",
                    )
                    print(f"Evidence uploaded to s3://{self.bucket}/{key}", flush=True)
                del self.pending[name]
            except Exception as error:
                if not best_effort:
                    raise
                first_error = first_error or error
        if first_error is not None:
            raise first_error

    async def status(self):
        response = await self.client.get("/admin/canary/status", headers=self.headers, timeout=5)
        response.raise_for_status()
        return response.json()

    def read_stage_id(self, data):
        stage = data.get("stage_id")
        if not isinstance(stage, str) or re.fullmatch(r"[a-f0-9]{32}", stage) is None:
            raise ExperimentError("Gateway did not return a valid stage ID")
        return stage

    async def register(self, isolated):
        self.registration_attempted = True
        response = await self.client.post("/admin/canary/register", headers=self.headers, timeout=5)
        response.raise_for_status()
        data = response.json()
        if not data.get("watchdog_enabled") or data.get("controller_id") != self.controller_id:
            raise ExperimentError("Gateway watchdog disabled or registration mismatch")
        self.stage_id = self.read_stage_id(data)
        if isolated and not data.get("isolated_gateway"):
            raise ExperimentError("Gateway is not configured for isolated demonstrations")
        print(f"Controller registered {self.controller_id}", flush=True)

    async def heartbeat(self):
        response = await self.client.post("/admin/canary/heartbeat", headers=self.headers, timeout=5)
        response.raise_for_status()
        data = response.json()
        if (
            data.get("status") != "accepted" or not data.get("watchdog_enabled")
            or data.get("timeout_seconds") != HEARTBEAT_TIMEOUT
        ):
            raise ExperimentError("Gateway heartbeat configuration did not match")
        return data

    async def send_heartbeats(self):
        try:
            while True:
                await asyncio.sleep(HEARTBEAT_INTERVAL)
                await self.heartbeat()
        except Exception as error:
            self.heartbeat_failed.set()
            print(f"Controller heartbeat failed ({type(error).__name__})", flush=True)

    async def stop_heartbeats(self):
        if self.heartbeat_task is not None:
            self.heartbeat_task.cancel()
            await asyncio.gather(self.heartbeat_task, return_exceptions=True)

    def require_heartbeat(self):
        if self.heartbeat_failed.is_set():
            raise HeartbeatLost("Controller heartbeat failed")

    async def under_lease(self, operation, *args):
        """Wake promptly on lease loss and drain the operation before cleanup."""
        self.require_heartbeat()
        work = asyncio.create_task(operation(*args))
        monitor = asyncio.create_task(self.heartbeat_failed.wait())
        try:
            await asyncio.wait((work, monitor), return_when=asyncio.FIRST_COMPLETED)
            self.require_heartbeat()
            return await work
        finally:
            for task in (work, monitor):
                if not task.done():
                    task.cancel()
            await asyncio.gather(work, monitor, return_exceptions=True)

    async def checkpoint(self, weight):
        self.require_heartbeat()
        heartbeat = await self.heartbeat()
        status = await self.status()
        self.require_heartbeat()
        if (
            self.read_stage_id(heartbeat) != self.stage_id or heartbeat["v2_percent"] != weight
            or status["v2_percent"] != weight or status["rollback_reason"]
        ):
            raise ExperimentError("Gateway stage or routing changed")
        return status

    async def set_weight(self, weight):
        self.require_heartbeat()
        response = await self.client.post(
            f"/admin/canary/{weight}",
            headers={**self.headers, "X-Canary-Stage": self.stage_id}, timeout=5,
        )
        response.raise_for_status()
        self.stage_id = self.read_stage_id(response.json())
        await self.checkpoint(weight)

    async def preflight(self, isolated):
        health = await self.client.get("/health", timeout=5)
        health.raise_for_status()
        if health.json().get("status") != "healthy" or (await self.status())["v2_percent"] != 0:
            raise ExperimentError("Preflight requires a healthy gateway at 100% v1")
        now = int(time.time() * 1000)
        await asyncio.to_thread(logs_between, self.logs, self.group, now - 60000, now, "{ $.CanaryWeight = 0 }")
        await self.register(isolated)
        self.heartbeat_task = asyncio.create_task(self.send_heartbeats())
        status = await self.checkpoint(0)
        self.save_json("preflight.json", {
            "passed": True, "controller_id": self.controller_id, "gateway_status": status,
        })
        await self.under_lease(self.persist)

    async def request(self, index, rows, *, recovery=False):
        completed, expected = CASES[index % len(CASES)]
        probe_id = uuid.uuid4().hex
        begin = time.perf_counter()
        row = {
            "index": index, "request_id": probe_id, "completed": ",".join(completed),
            "status": 0, "version": "", "correct": False, "error": "",
        }
        try:
            headers = {**self.headers, "X-Canary-Stage": self.stage_id, "X-Canary-Request": probe_id}
            if recovery:
                headers["X-Canary-Recovery"] = "1"
            response = await self.client.post(
                "/courses/recommendations", headers=headers, json={"completed_courses": completed},
            )
            row.update(status=response.status_code, version=response.headers.get("X-Service-Version", ""))
            if response.status_code == 200:
                data = response.json()
                row["correct"] = (
                    sorted(course["course_id"] for course in data["recommended_courses"]) == sorted(expected)
                    and data["recommendation_count"] == len(expected)
                    and sorted(data["completed_courses"]) == sorted(completed)
                    and row["version"] in ("v1", "v2")
                )
        except asyncio.CancelledError:
            row["error"] = "cancelled"
            raise
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
            row["error"] = type(error).__name__
        finally:
            row["latency_ms"] = round((time.perf_counter() - begin) * 1000, 3)
            rows.append(row)

    async def collect(self, rows):
        loop = asyncio.get_running_loop()
        start = loop.time()
        tasks = []
        try:
            for index in range(PLANNED_REQUESTS):
                await asyncio.sleep(max(0, start + index / RATE - loop.time()))
                tasks.append(asyncio.create_task(self.request(index, rows)))
            await asyncio.sleep(max(0, start + DURATION - loop.time()))
            await asyncio.gather(*tasks)
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def read_stage_logs(self, start, stage):
        return await asyncio.to_thread(stage_records, self.logs, self.group, start, stage)

    async def run_stage(self, weight):
        print(f"Starting stage at {weight}% v2", flush=True)
        await self.set_weight(weight)
        stage = self.stage_id
        start = int(time.time() * 1000)
        rows = []
        records = {"gateway": [], "costs": [], "tokens": []}
        result = {"weight": weight, "passed": False, "stage_id": stage, "start_ms": start}
        self.active_evidence = result
        try:
            await self.under_lease(self.collect, rows)
            reconciled = False
            for attempt in range(LOG_ATTEMPTS):
                records = await self.under_lease(self.read_stage_logs, start, stage)
                reconciled = reconcile(rows, records)
                if reconciled:
                    break
                if attempt + 1 < LOG_ATTEMPTS:
                    await self.under_lease(asyncio.sleep, LOG_INTERVAL)

            final = await self.checkpoint(weight)
            result.update(evaluate(
                weight, rows, records, self.total_cost, final, PLANNED_REQUESTS, reconciled,
            ))
            self.total_cost = result["cumulative_model_cost_usd"]
        except (Exception, asyncio.CancelledError) as error:
            result["interrupted_by"] = type(error).__name__
            raise
        finally:
            result.update(sent=len(rows), end_ms=int(time.time() * 1000))
            self.summaries.append(result)
            try:
                self.save_rows(f"stage-{weight}.csv", rows)
                self.save_json(f"stage-{weight}-metrics.json", {"summary": result, **records})
            except Exception as error:
                if "interrupted_by" not in result:
                    raise
                print(f"Stage evidence could not be written ({type(error).__name__})", flush=True)

        if not result["passed"]:
            failed = ", ".join(gate for gate, passed in result["gates"].items() if not passed)
            raise ExperimentError(f"Stage acceptance failed at {weight}% v2 ({failed})")
        await self.under_lease(self.persist)
        await self.checkpoint(weight)
        self.active_evidence = None
        print(f"Stage at {weight}% v2 accepted", flush=True)

    async def fault_recovery(self):
        status = await self.status()
        if status["v2_percent"] != 0 or status["rollback_reason"] != FAULT_REASON or not self.active_evidence:
            raise ExperimentError("Expected automatic error-rate rollback was not observed")
        await self.stop_heartbeats()
        stage = self.active_evidence
        for attempt in range(LOG_ATTEMPTS):
            records = await self.read_stage_logs(stage["start_ms"], stage["stage_id"])
            injected = [
                event for event in records["gateway"] if event.get("InjectedFault") is True
                and event["Version"] == "v2" and event["StatusCode"] == 503
            ]
            if len({event["CanaryRequestId"] for event in injected}) >= 10:
                break
            if attempt + 1 < LOG_ATTEMPTS:
                await asyncio.sleep(LOG_INTERVAL)
        else:
            raise ExperimentError("Fewer than ten tagged injected 503s were recorded")

        rows = []
        for index in range(3):
            if (await self.status())["v2_percent"] != 0:
                raise ExperimentError("Traffic changed during recovery verification")
            await self.request(index, rows, recovery=True)
        self.save_rows("recovery.csv", rows)
        self.save_json("fault-rollback.json", {
            "gateway_status": status, "injected_503s": injected, "recovery_requests": rows,
        })
        if not all(row["status"] == 200 and row["version"] == "v1" and row["correct"] for row in rows):
            raise ExperimentError("Three correct v1 recovery responses are required")

    async def watchdog_probe(self):
        await self.set_weight(10)
        await self.stop_heartbeats()
        print("Heartbeats halted at 10% v2; waiting for the gateway watchdog", flush=True)
        async with asyncio.timeout(HEARTBEAT_TIMEOUT + 15):
            while (await self.status())["v2_percent"] == 10:
                await asyncio.sleep(2)
        status = await self.status()
        if status["v2_percent"] != 0 or status["rollback_reason"] != WATCHDOG_REASON:
            raise ExperimentError("Expected watchdog rollback was not observed")
        stale = await self.client.post("/admin/canary/25", headers=self.headers, timeout=5)
        self.save_json("watchdog-rollback.json", {
            "gateway_status": status, "stale_promotion_status": stale.status_code,
        })
        if stale.status_code != 409 or (await self.status()) != status:
            raise ExperimentError("Stale controller promotion was not safely rejected")

    async def cleanup(self, outcome, primary_error):
        await self.stop_heartbeats()
        errors = []
        released = False
        release_status = None
        if self.registration_attempted:
            try:
                response = await self.client.post(
                    "/admin/canary/release",
                    headers={
                        **self.headers,
                        "X-Canary-Outcome": outcome if outcome in ("completed", "failed", "cancelled", "preflight") else "stopped",
                    },
                    timeout=5,
                )
                release_status = response.status_code
                if release_status != 409:
                    response.raise_for_status()
                    released = True
            except Exception as error:
                errors.append(error)

        final = None
        try:
            final = await self.status()
            self.save_json("final-status.json", final)
            if self.stage_id and final["v2_percent"] != 0:
                raise ExperimentError("Final v1 restoration was not verified")
            if outcome in ("completed", "preflight") and (
                not released or final["rollback_reason"]
            ):
                raise ExperimentError("Controller lease was lost before normal restoration")
        except Exception as error:
            errors.append(error)

        summary = {
            "controller_id": self.controller_id, "outcome": "failed" if errors and primary_error is None else outcome,
            "stages": self.summaries, "estimated_model_cost_usd": self.total_cost,
            "release_http_status": release_status, "released_by_controller": released,
            "final_gateway_status": final,
        }
        try:
            self.save_json("summary.json", summary)
            if primary_error is not None or errors:
                self.save_json("failure.json", {
                    "error_type": type(primary_error).__name__ if primary_error else None,
                    "cleanup_errors": [type(error).__name__ for error in errors],
                    "gateway_status": final,
                })
            await self.persist(best_effort=True)
        except Exception as error:
            errors.append(error)
            summary["outcome"] = "failed" if primary_error is None else outcome
            self.save_json("summary.json", summary)
            self.save_json("failure.json", {
                "error_type": type(primary_error).__name__ if primary_error else None,
                "cleanup_errors": [type(item).__name__ for item in errors],
                "gateway_status": final,
            })
            try:
                await self.persist(best_effort=True)
            except Exception:
                pass
        for error in errors:
            print(f"Cleanup or final evidence failed ({type(error).__name__})", flush=True)
        if errors and primary_error is None:
            raise errors[0]

    async def run(self, mode, *, isolated=False):
        self.out.mkdir(parents=True, exist_ok=False)
        print(f"Evidence directory {self.out}", flush=True)
        outcome = "failed"
        primary_error = None
        try:
            try:
                await self.preflight(isolated or mode in ("fault", "watchdog"))
            except (Exception, asyncio.CancelledError) as error:
                if "preflight.json" not in self.pending and not (self.out / "preflight.json").exists():
                    self.save_json("preflight.json", {"passed": False, "error_type": type(error).__name__})
                raise

            if mode == "preflight":
                outcome = "preflight"
            elif mode == "watchdog":
                await self.watchdog_probe()
                outcome = "watchdog_rollback_verified"
            else:
                try:
                    for weight in STAGES:
                        await self.run_stage(weight)
                except (ExperimentError, httpx.HTTPStatusError):
                    if mode != "fault":
                        raise
                    await self.fault_recovery()
                else:
                    if mode == "fault":
                        raise ExperimentError("Fault demonstration finished without automatic rollback")
                outcome = "fault_rollback_verified" if mode == "fault" else "completed"
        except (Exception, asyncio.CancelledError) as error:
            primary_error = error
            if isinstance(error, asyncio.CancelledError):
                outcome = "cancelled"
            raise
        finally:
            try:
                await self.cleanup(outcome, primary_error)
            except Exception as error:
                if primary_error is None:
                    raise
                print(f"Cleanup failed ({type(error).__name__})", flush=True)


def admin_token(non_interactive):
    token = os.getenv("CANARY_ADMIN_TOKEN")
    if not token and not non_interactive:
        token = getpass.getpass("CANARY_ADMIN_TOKEN (hidden): ")
    if not token:
        raise ExperimentError("CANARY_ADMIN_TOKEN is required")
    return token


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--preflight", dest="mode", action="store_const", const="preflight")
    modes.add_argument("--expect-fault-rollback", dest="mode", action="store_const", const="fault")
    modes.add_argument("--watchdog-probe", dest="mode", action="store_const", const="watchdog")
    args = parser.parse_args()
    mode = args.mode or "migration"
    non_interactive = os.getenv("CANARY_NON_INTERACTIVE") == "1"
    token = admin_token(non_interactive)
    configured_url = os.getenv("CANARY_BASE_URL")
    url = configured_url or "http://127.0.0.1:8080"
    parsed_url = urlsplit(url)
    bucket = os.getenv("CANARY_EVIDENCE_BUCKET", "")
    prefix = os.getenv("CANARY_EVIDENCE_PREFIX", "canary").strip("/")
    isolated = os.getenv("CANARY_ISOLATED_DEMO") == "1"
    if mode in ("fault", "watchdog") and not isolated:
        raise ExperimentError("This demonstration requires an isolated gateway")
    if non_interactive and (
        not configured_url or not bucket or not prefix or (parsed_url.scheme != "https" and not isolated)
    ):
        raise ExperimentError("Cloud execution requires an explicit HTTPS URL and S3 evidence destination")
    if non_interactive and parsed_url.scheme != "https":
        try:
            address = ipaddress.ip_address(parsed_url.hostname)
        except ValueError:
            raise ExperimentError("An isolated HTTP gateway requires a literal private VPC address") from None
        if parsed_url.scheme != "http" or not any(address in network for network in PRIVATE_VPC_RANGES):
            raise ExperimentError("An isolated HTTP gateway requires a literal private VPC address")
    if parsed_url.username or parsed_url.password or parsed_url.query or parsed_url.fragment:
        raise ExperimentError("Gateway URL must not contain credentials, a query, or a fragment")

    region = os.getenv("AWS_REGION", "ca-central-1")
    group = os.getenv("CANARY_LOG_GROUP", "/aws/ecs/default/cloud-course-planner-5700")
    logs = boto3.client("logs", region_name=region, config=AWS_CONFIG)
    s3 = boto3.client("s3", region_name=region, config=AWS_CONFIG) if bucket else None
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = Path(os.getenv("CANARY_EVIDENCE_DIR", "evidence")) / f"canary-{stamp}-{uuid.uuid4().hex}"
    async with httpx.AsyncClient(
        base_url=url, timeout=httpx.Timeout(130, connect=5), limits=httpx.Limits(max_connections=260),
        trust_env=False,
    ) as client:
        experiment = Experiment(client, logs, group, token, out, s3, bucket, prefix)
        await experiment.run(mode, isolated=isolated)


async def run_controller():
    loop = asyncio.get_running_loop()
    task = asyncio.create_task(main())
    stopping = False

    def terminate():
        nonlocal stopping
        if not stopping:
            stopping = True
            task.cancel()

    try:
        loop.add_signal_handler(signal.SIGTERM, terminate)
    except NotImplementedError:
        pass
    try:
        await task
    finally:
        loop.remove_signal_handler(signal.SIGTERM)


if __name__ == "__main__":
    try:
        asyncio.run(run_controller())
    except asyncio.CancelledError:
        raise SystemExit("Controller cancelled")
    except Exception as exc:
        # Keep raw HTTP/AWS exception data out of the controller logs.
        print(str(exc) if isinstance(exc, ExperimentError) else f"Controller failed ({type(exc).__name__})", flush=True)
        raise SystemExit(1)
