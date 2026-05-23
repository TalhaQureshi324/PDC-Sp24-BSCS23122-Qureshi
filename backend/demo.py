"""
Demo script for Assignment 4 - Problem 2 (Coordination / Webhook Resilience).

Run this while the FastAPI server is up:
    uvicorn main:app --port 8765

This script walks through the before/after story for your 2-minute screen recording.
Each section prints narration text you can read aloud while the requests happen.
"""

import time
import httpx

BASE = "http://127.0.0.1:8765"
client = httpx.Client(base_url=BASE, timeout=10)


def banner(text: str):
    print("\n" + "=" * 60)
    print(text)
    print("=" * 60)


def narrate(text: str):
    print(f"\n>> {text}")


# ------------------------------------------------------------------
# 0. Health check + middleware proof
# ------------------------------------------------------------------
banner("PART 0 - Custom Middleware Header (Rubric Requirement)")
narrate("First, let's prove every response carries my student ID header.")
r = client.get("/health")
print(f"   Status: {r.status_code}")
print(f"   X-Student-ID: {r.headers.get('X-Student-ID')}")
assert r.headers.get("X-Student-ID") == "BSCS23122"

# ------------------------------------------------------------------
# 1. BEFORE - The naive inline handler
# ------------------------------------------------------------------
banner("PART 1 - BEFORE: Naive Inline Webhook Handler")
narrate(
    "This is the old code. It processes the webhook inline, with no persistence, "
    "no idempotency, and no retry. If the network blips right here, the event is gone forever."
)

payload = {
    "id": "evt_naive_001",
    "type": "user.subscription.deleted",
    "data": {"id": "user_demo_1", "user_id": "user_demo_1", "status": "cancelled"},
}

r = client.post("/webhooks/clerk-naive", json=payload)
print(f"   Response: {r.status_code} - {r.json()}")

r = client.get("/subscriptions/user_demo_1")
print(f"   Subscription now: {r.json()}")

# ------------------------------------------------------------------
# 2. AFTER - Happy path with the resilient handler
# ------------------------------------------------------------------
banner("PART 2 - AFTER: Resilient Handler (Happy Path)")
narrate(
    "Now the fixed code. We return 200 OK immediately after persisting the event. "
    "The actual business logic runs in the background."
)

payload2 = {
    "id": "evt_resilient_002",
    "type": "user.subscription.deleted",
    "data": {"id": "user_demo_2", "user_id": "user_demo_2", "status": "cancelled"},
}

r = client.post(
    "/webhooks/clerk",
    json=payload2,
    headers={"svix-id": "evt_resilient_002"},
)
print(f"   Webhook response: {r.status_code} - {r.json()}")

time.sleep(1)

r = client.get("/webhooks/events")
events = r.json()
print(f"   Events table: {[e['status'] for e in events]}")

r = client.get("/subscriptions/user_demo_2")
print(f"   Subscription now: {r.json()}")

# ------------------------------------------------------------------
# 3. AFTER - Retry recovers from transient failure
# ------------------------------------------------------------------
banner("PART 3 - AFTER: Retry Mechanism")
narrate(
    "Let's simulate a dropped network packet during processing. "
    "I will flip the SIMULATE_FAILURE flag so the first attempt crashes."
)

client.post("/webhooks/simulate-failure", params={"enabled": True})
print("   [RED] SIMULATE_FAILURE = True")

payload3 = {
    "id": "evt_retry_003",
    "type": "user.subscription.deleted",
    "data": {"id": "user_demo_3", "user_id": "user_demo_3", "status": "cancelled"},
}

r = client.post(
    "/webhooks/clerk",
    json=payload3,
    headers={"svix-id": "evt_retry_003"},
)
print(f"   Webhook response: {r.status_code} - {r.json()}")

time.sleep(1)

r = client.get("/webhooks/events")
event = next(e for e in r.json() if e["event_id"] == "evt_retry_003")
print(f"   Event status after 1st attempt: {event['status']} (retry_count={event['retry_count']})")

narrate("Now I turn the failure flag OFF and wait for the background retry worker to pick it up...")
client.post("/webhooks/simulate-failure", params={"enabled": False})
print("   [GRN] SIMULATE_FAILURE = False")

for i in range(10):
    time.sleep(1)
    r = client.get("/webhooks/events")
    event = next(e for e in r.json() if e["event_id"] == "evt_retry_003")
    if event["status"] == "processed":
        print(f"   [OK] Event processed after {i + 1} second(s)!")
        break
    else:
        print(f"   ... polling ({i + 1}s) - status: {event['status']}")

r = client.get("/subscriptions/user_demo_3")
print(f"   Subscription now: {r.json()}")

# ------------------------------------------------------------------
# 4. AFTER - Dead Letter Queue
# ------------------------------------------------------------------
banner("PART 4 - AFTER: Dead Letter Queue (Permanent Failure)")
narrate(
    "Finally, what if the failure is permanent? After 3 retries, the event graduates to the DLQ."
)

client.post("/webhooks/simulate-failure", params={"enabled": True})
print("   [RED] SIMULATE_FAILURE = True")

payload4 = {
    "id": "evt_dlq_004",
    "type": "user.subscription.deleted",
    "data": {"id": "user_demo_4", "user_id": "user_demo_4", "status": "cancelled"},
}

r = client.post(
    "/webhooks/clerk",
    json=payload4,
    headers={"svix-id": "evt_dlq_004"},
)
print(f"   Webhook response: {r.status_code} - {r.json()}")

narrate("Waiting for the retry worker to exhaust all 3 attempts...")
for i in range(15):
    time.sleep(1)
    r = client.get("/webhooks/events")
    event = next((e for e in r.json() if e["event_id"] == "evt_dlq_004"), None)
    if event is None or event["status"] == "dead":
        print(f"   [OK] Event moved to DLQ after ~{i + 1} second(s)")
        break
    else:
        print(f"   ... polling ({i + 1}s) - status: {event['status']}, retries: {event['retry_count']}")

r = client.get("/webhooks/dlq")
dlq = r.json()
print(f"   DLQ contents ({len(dlq)} items):")
for entry in dlq:
    print(f"      - {entry['event_id']}: {entry['error_message'][:80]}...")

# ------------------------------------------------------------------
# Cleanup
# ------------------------------------------------------------------
banner("DEMO COMPLETE")
client.post("/webhooks/simulate-failure", params={"enabled": False})
print("   SIMULATE_FAILURE reset to False.")
print("\n[DONE] You now have all the footage needed for your 2-minute video.")
