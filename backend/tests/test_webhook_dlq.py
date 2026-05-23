"""
Test suite for the resilient Clerk webhook handler.

These tests prove:
1. Idempotency: duplicate events are deduplicated.
2. Happy path: a cancellation webhook correctly updates the subscription.
3. Retry: a transient failure is retried and eventually succeeds.
4. DLQ: after max retries, the event lands in the Dead Letter Queue.
5. Middleware: every response carries X-Student-ID.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from main import app
from database import SessionLocal
from models import WebhookEvent, Subscription, DeadLetterQueue
from services import webhook_processor as wp

client = TestClient(app)


def _build_payload(user_id: str, event_type: str = "user.subscription.deleted") -> dict:
    return {
        "id": f"evt_{user_id}",
        "type": event_type,
        "data": {
            "id": user_id,
            "user_id": user_id,
            "status": "cancelled",
        },
    }


def test_middleware_injects_student_id():
    """Strict requirement: every response must include X-Student-ID."""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.headers["X-Student-ID"] == "BSCS23122"


def test_webhook_idempotency():
    """Sending the same svix-id twice must only create one persisted event."""
    payload = _build_payload("user_001")
    headers = {"svix-id": "unique-123"}

    r1 = client.post("/webhooks/clerk", json=payload, headers=headers)
    assert r1.status_code == 200
    assert r1.json()["status"] == "accepted"

    r2 = client.post("/webhooks/clerk", json=payload, headers=headers)
    assert r2.status_code == 200
    assert r2.json()["status"] == "already_received"

    db = SessionLocal()
    events = db.query(WebhookEvent).filter(WebhookEvent.event_id == "unique-123").all()
    assert len(events) == 1
    db.close()


def test_happy_path_cancels_subscription():
    """A well-formed cancellation webhook should mark the subscription cancelled."""
    payload = _build_payload("user_002")
    headers = {"svix-id": "happy-456"}

    response = client.post("/webhooks/clerk", json=payload, headers=headers)
    assert response.status_code == 200

    # BackgroundTasks in TestClient runs synchronously, so processing is done
    db = SessionLocal()
    event = db.query(WebhookEvent).filter(WebhookEvent.event_id == "happy-456").first()
    assert event.status == "processed"

    sub = db.query(Subscription).filter(Subscription.user_id == "user_002").first()
    assert sub is not None
    assert sub.status == "cancelled"
    db.close()


def test_retry_recovers_from_transient_failure():
    """
    Simulate a dropped network blip during processing:
    - First attempt fails (SIMULATE_FAILURE = True).
    - Event status becomes 'failed' with retry_count = 1.
    - Retry worker (simulated manually here) reprocesses with SIMULATE_FAILURE = False.
    - Event eventually reaches 'processed'.
    """
    payload = _build_payload("user_003")
    headers = {"svix-id": "retry-789"}

    # 1. Inject failure
    original_flag = wp.SIMULATE_FAILURE
    wp.SIMULATE_FAILURE = True

    response = client.post("/webhooks/clerk", json=payload, headers=headers)
    assert response.status_code == 200

    db = SessionLocal()
    event = db.query(WebhookEvent).filter(WebhookEvent.event_id == "retry-789").first()
    assert event.status == "failed"
    assert event.retry_count == 1

    # 2. Simulate retry worker succeeding on second attempt
    wp.SIMULATE_FAILURE = False
    wp.retry_failed_event(event, db)
    db.refresh(event)
    assert event.status == "processed"

    sub = db.query(Subscription).filter(Subscription.user_id == "user_003").first()
    assert sub.status == "cancelled"

    db.close()
    wp.SIMULATE_FAILURE = original_flag


def test_dlq_after_max_retries():
    """
    If the processor fails persistently, the event must graduate to the DLQ
    after exhausting MAX_RETRIES (3).
    """
    payload = _build_payload("user_004")
    headers = {"svix-id": "dlq-abc"}

    original_flag = wp.SIMULATE_FAILURE
    wp.SIMULATE_FAILURE = True

    # Initial ingestion attempt (BackgroundTasks runs inline in TestClient)
    response = client.post("/webhooks/clerk", json=payload, headers=headers)
    assert response.status_code == 200

    db = SessionLocal()
    event = db.query(WebhookEvent).filter(WebhookEvent.event_id == "dlq-abc").first()

    # Manually exhaust retries
    while event.retry_count < 3:
        wp.retry_failed_event(event, db)
        db.refresh(event)

    assert event.status == "dead"

    dlq_entry = (
        db.query(DeadLetterQueue)
        .filter(DeadLetterQueue.event_id == "dlq-abc")
        .first()
    )
    assert dlq_entry is not None
    assert "Simulated processor failure" in dlq_entry.error_message

    db.close()
    wp.SIMULATE_FAILURE = original_flag


def test_naive_endpoint_for_demo():
    """
    The naive endpoint mimics the old architecture. It works in the happy path
    but offers no resilience. We keep it only for before/after demo narration.
    """
    payload = _build_payload("user_005")
    response = client.post("/webhooks/clerk-naive", json=payload)
    assert response.status_code == 200
    assert response.json()["status"] == "processed_inline"

    db = SessionLocal()
    sub = db.query(Subscription).filter(Subscription.user_id == "user_005").first()
    assert sub.status == "cancelled"
    db.close()
