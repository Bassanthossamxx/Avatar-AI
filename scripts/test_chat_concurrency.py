"""Concurrent chat/message load tester.

Sends a number of concurrent POST requests to the /chat/message endpoint
and reports per-request latency and a small summary.

Usage example:
    python scripts/test_chat_concurrency.py --base-url http://localhost:8000 --messages 10 --concurrency 10
"""
import asyncio
import time
import argparse
from statistics import mean, median
import httpx


async def send_message(client: httpx.AsyncClient, url: str, payload: dict) -> dict:
    start = time.perf_counter()
    try:
        r = await client.post(url, json=payload, timeout=30.0)
        latency = (time.perf_counter() - start) * 1000
        try:
            data = r.json()
        except Exception:
            data = None
        return {"status_code": r.status_code, "latency_ms": latency, "json": data}
    except Exception as e:
        latency = (time.perf_counter() - start) * 1000
        return {"status_code": None, "latency_ms": latency, "error": str(e)}


async def run_test(base_url: str, client_id: str, messages: int, concurrency: int):
    url = base_url.rstrip("/") + "/chat/message"
    headers = {"Content-Type": "application/json"}

    async with httpx.AsyncClient(headers=headers) as client:
        sem = asyncio.Semaphore(concurrency)

        async def task(i: int):
            async with sem:
                payload = {"client_id": client_id, "question": f"Test message #{i+1}: How are you?"}
                return await send_message(client, url, payload)

        tasks = [asyncio.create_task(task(i)) for i in range(messages)]
        results = await asyncio.gather(*tasks)

    return results


def summarize(results: list):
    latencies = [r.get("latency_ms") for r in results if r.get("latency_ms") is not None]
    successes = [r for r in results if r.get("status_code") == 200]
    failures = [r for r in results if r.get("status_code") != 200]

    print("\nResults per request:")
    for i, r in enumerate(results, 1):
        status = r.get("status_code") if r.get("status_code") is not None else "ERR"
        note = r.get("error") if r.get("error") else (r.get("json") and "ok")
        print(f"#{i}: status={status}, latency={r.get('latency_ms'):.1f}ms, info={note}")

    print("\nSummary:")
    print(f"  Total requests: {len(results)}")
    print(f"  Success (200): {len(successes)}")
    print(f"  Failures/non-200: {len(failures)}")
    if latencies:
        print(f"  Avg latency: {mean(latencies):.1f} ms")
        print(f"  Median latency: {median(latencies):.1f} ms")
        print(f"  Min latency: {min(latencies):.1f} ms")
        print(f"  Max latency: {max(latencies):.1f} ms")


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--base-url", default="http://localhost:8000", help="Base URL of the running service")
    p.add_argument("--client-id", default="26", help="client_id to send in the request")
    p.add_argument("--messages", type=int, default=15, help="Total number of messages to send")
    p.add_argument("--concurrency", type=int, default=15, help="Number of concurrent requests")
    return p.parse_args()


def main():
    args = parse_args()
    print(f"Sending {args.messages} total messages with concurrency {args.concurrency} to {args.base_url}/chat/message")
    results = asyncio.run(run_test(args.base_url, args.client_id, args.messages, args.concurrency))
    summarize(results)


if __name__ == "__main__":
    main()
