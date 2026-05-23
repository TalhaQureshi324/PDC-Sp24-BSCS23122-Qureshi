from fastapi import APIRouter, Depends, Request, BackgroundTasks, HTTPException
from sqlalchemy.orm import Session
from database import get_db
from models import WebhookEvent, DeadLetterQueue, Subscription
from services.webhook_processor import process_single_event, SIMULATE_FAILURE as simulate_flag
from services import webhook_processor as wp

router = APIRouter()


@router.post("/clerk")
async def clerk_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """
    Resilient Clerk webhook ingress.
    - Persists the raw event immediately (idempotency key = svix-id).
    - Returns 200 OK so Clerk stops retrying.
    - Actual business logic runs asynchronously via BackgroundTasks + retry worker.
    """
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    headers = dict(request.headers)

    # Idempotency key: Clerk sends this in the Svix-Id header
    event_id = headers.get("svix-id") or payload.get("id")
    if not event_id:
        raise HTTPException(status_code=400, detail="Missing event idempotency key")

    # Deduplication check
    existing = db.query(WebhookEvent).filter(WebhookEvent.event_id == event_id).first()
    if existing:
        return {"status": "already_received", "event_id": event_id}

    event_type = payload.get("type", "unknown")

    webhook_event = WebhookEvent(
        event_id=event_id,
        event_type=event_type,
        payload=payload,
        status="pending",
        retry_count=0,
    )
    db.add(webhook_event)
    db.commit()

    # Kick off background processing immediately
    background_tasks.add_task(process_single_event, event_id)

    return {"status": "accepted", "event_id": event_id}


@router.get("/events")
def list_events(db: Session = Depends(get_db)):
    events = db.query(WebhookEvent).all()
    return [
        {
            "event_id": e.event_id,
            "event_type": e.event_type,
            "status": e.status,
            "retry_count": e.retry_count,
            "created_at": e.created_at,
            "processed_at": e.processed_at,
        }
        for e in events
    ]


@router.get("/dlq")
def list_dlq(db: Session = Depends(get_db)):
    entries = db.query(DeadLetterQueue).all()
    return [
        {
            "event_id": e.event_id,
            "event_type": e.event_type,
            "error_message": e.error_message,
            "failed_at": e.failed_at,
        }
        for e in entries
    ]


@router.post("/simulate-failure")
def toggle_simulation(enabled: bool = True):
    """Demo helper: force the processor to fail so we can show retries / DLQ."""
    wp.SIMULATE_FAILURE = enabled
    return {"simulate_failure": wp.SIMULATE_FAILURE}


@router.post("/clerk-naive")
async def clerk_webhook_naive(request: Request, db: Session = Depends(get_db)):
    """
    OLD / NAIVE implementation for demo comparison only.
    Processes the webhook inline with no persistence, no idempotency,
    and no retry. If the server crashes here, the event is lost forever.
    """
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    user_id = payload.get("data", {}).get("user_id") or payload.get("data", {}).get("id")
    if not user_id:
        raise HTTPException(status_code=400, detail="Missing user_id")

    sub = db.query(Subscription).filter(Subscription.user_id == user_id).first()
    if sub:
        sub.status = "cancelled"
    else:
        db.add(Subscription(user_id=user_id, status="cancelled"))
    db.commit()

    return {"status": "processed_inline", "event_id": payload.get("id")}
