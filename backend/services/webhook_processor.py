import traceback
import random
from datetime import datetime, timezone
from sqlalchemy.orm import Session
from database import SessionLocal
from models import WebhookEvent, Subscription, DeadLetterQueue
from config import MAX_RETRIES

# Flip this to True during pytest/demo to force processor failures
SIMULATE_FAILURE = False


def _extract_user_id(payload: dict) -> str | None:
    """Clerk payload shape can vary; try common keys."""
    data = payload.get("data", {})
    return data.get("user_id") or data.get("id")


def process_event_logic(event: WebhookEvent, db: Session) -> None:
    """
    Pure business logic: update subscription based on webhook payload.
    Raises on error so the caller can decide retry vs DLQ.
    """
    if SIMULATE_FAILURE:
        raise RuntimeError("Simulated processor failure for demo/testing")

    event_type = event.event_type
    payload = event.payload

    if "subscription" in event_type and "deleted" in event_type:
        user_id = _extract_user_id(payload)
        if not user_id:
            raise ValueError("Missing user_id in subscription.deleted payload")

        sub = db.query(Subscription).filter(Subscription.user_id == user_id).first()
        if sub:
            sub.status = "cancelled"
        else:
            sub = Subscription(user_id=user_id, status="cancelled")
            db.add(sub)
    else:
        # For other events we simply acknowledge without business side-effects
        pass


def process_single_event(event_id: str) -> None:
    """
    Entry-point used by BackgroundTasks (initial ingestion attempt).
    """
    db = SessionLocal()
    try:
        event = db.query(WebhookEvent).filter(WebhookEvent.event_id == event_id).first()
        if not event or event.status == "processed":
            return

        try:
            process_event_logic(event, db)
            event.status = "processed"
            event.processed_at = datetime.now(timezone.utc)
            db.commit()
        except Exception as exc:
            db.rollback()
            event.retry_count += 1
            event.status = "failed"

            if event.retry_count >= MAX_RETRIES:
                _move_to_dlq(db, event, exc)
            else:
                db.commit()
    finally:
        db.close()


def retry_failed_event(event: WebhookEvent, db: Session) -> None:
    """
    Called by the retry worker. Same logic as initial attempt,
    but runs inside an existing session.
    """
    try:
        process_event_logic(event, db)
        event.status = "processed"
        event.processed_at = datetime.now(timezone.utc)
        db.commit()
    except Exception as exc:
        db.rollback()
        event.retry_count += 1
        event.status = "failed"

        if event.retry_count >= MAX_RETRIES:
            _move_to_dlq(db, event, exc)
        else:
            db.commit()


def _move_to_dlq(db: Session, event: WebhookEvent, exc: Exception) -> None:
    """Persist permanently failed event to the Dead Letter Queue."""
    dlq_entry = DeadLetterQueue(
        event_id=event.event_id,
        event_type=event.event_type,
        payload=event.payload,
        error_message=f"{exc}\n{traceback.format_exc()}",
    )
    db.add(dlq_entry)
    event.status = "dead"
    db.commit()
