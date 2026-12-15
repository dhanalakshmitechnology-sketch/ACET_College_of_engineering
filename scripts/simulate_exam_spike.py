#!/usr/bin/env python3
"""
ACET-CloudScale | Async Exam-Day Traffic Spike & Failover Simulator
Simulates 500 concurrent students logging into a campus lab exam and
verifies zero-downtime Layer-7 load balancing + AI auto-scaling.
"""

import argparse
import asyncio
from collections import Counter
import time

import httpx


async def simulate_student(
    client: httpx.AsyncClient,
    semaphore: asyncio.Semaphore,
    student_idx: int,
    base_url: str,
    stats: dict,
) -> None:
    student_id = f"ACET26CS{student_idx:04d}"
    async with semaphore:
        t0 = time.perf_counter()
        try:
            # 1. Launch isolated lab workspace
            lab_resp = await client.post(
                f"{base_url}/api/labs/launch",
                json={
                    "student_id": student_id,
                    "student_name": f"Student {student_idx}",
                    "department": "CSE",
                    "lab_type": "python-ds",
                    "workload_intensity": 2,
                },
            )
            if lab_resp.status_code != 200:
                stats["errors"] += 1
                stats["status_codes"][lab_resp.status_code] += 1
                return

            lab_node = lab_resp.json().get("served_by_node", "unknown")
            stats["nodes"][lab_node] += 1

            # 2. Submit exam solution under load
            exam_resp = await client.post(
                f"{base_url}/api/exam/submit",
                json={
                    "exam_code": "CS3401-9AM-BATCH",
                    "student_id": student_id,
                    "question_id": "Q1-GRAPH",
                    "language": "python",
                    "code_payload": f"def solve(n):\n    return sum(range(n + {student_idx}))\n",
                    "simulate_heavy_compile": (student_idx % 5 == 0),
                },
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            stats["latencies_ms"].append(elapsed_ms)

            if exam_resp.status_code != 200:
                stats["errors"] += 1
                stats["status_codes"][exam_resp.status_code] += 1
                return

            exam_node = exam_resp.json().get("served_by_node", "unknown")
            stats["nodes"][exam_node] += 1
            stats["success"] += 1
        except Exception as exc:
            stats["errors"] += 1
            stats["exceptions"][type(exc).__name__] += 1


async def main() -> None:
    parser = argparse.ArgumentParser(description="Simulate 500 concurrent ACET exam students")
    parser.add_argument("--url", default="http://localhost", help="Load balancer base URL")
    parser.add_argument("--students", type=int, default=500, help="Total concurrent student workflows")
    parser.add_argument("--concurrency", type=int, default=80, help="Max in-flight connections")
    parser.add_argument("--trigger-cpu-spike", action="store_true", help="Also inject synthetic CPU spike")
    args = parser.parse_args()

    stats = {
        "success": 0,
        "errors": 0,
        "nodes": Counter(),
        "status_codes": Counter(),
        "exceptions": Counter(),
        "latencies_ms": [],
    }

    limits = httpx.Limits(max_connections=args.concurrency + 20, max_keepalive_connections=args.concurrency)
    timeout = httpx.Timeout(20.0, connect=5.0)
    semaphore = asyncio.Semaphore(args.concurrency)

    print(f"[SPIKE] Launching {args.students} student exam workflows against {args.url} (concurrency={args.concurrency})...")
    start = time.perf_counter()

    async with httpx.AsyncClient(limits=limits, timeout=timeout) as client:
        if args.trigger_cpu_spike:
            await client.post(
                f"{args.url}/api/workload/spike",
                json={"duration_seconds": 35, "cpu_target": 0.88, "memory_mb": 48},
            )

        tasks = [
            simulate_student(client, semaphore, i, args.url.rstrip("/"), stats)
            for i in range(1, args.students + 1)
        ]
        await asyncio.gather(*tasks)

    total_sec = time.perf_counter() - start
    latencies = sorted(stats["latencies_ms"])
    p95 = latencies[min(len(latencies) - 1, int(0.95 * len(latencies)))] if latencies else 0.0
    avg = (sum(latencies) / len(latencies)) if latencies else 0.0

    print("\n==================== EXAM SPIKE REPORT ====================")
    print(f"Total Duration      : {total_sec:.2f}s")
    print(f"Successful Students : {stats['success']}/{args.students}")
    print(f"Failed Requests     : {stats['errors']}")
    print(f"Avg End-to-End Lat  : {avg:.1f}ms | P95: {p95:.1f}ms")
    print("Traffic Distribution Across Backend Replicas:")
    for node, count in sorted(stats["nodes"].items()):
        print(f"  - {node}: {count} requests")
    if stats["status_codes"]:
        print(f"Non-200 Statuses    : {dict(stats['status_codes'])}")
    if stats["exceptions"]:
        print(f"Exceptions          : {dict(stats['exceptions'])}")
    print("===========================================================")


if __name__ == "__main__":
    asyncio.run(main())
