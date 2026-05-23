import time
import threading
from sqlalchemy.orm import Session
from database import SessionLocal, engine
from models import WebhookEvent
from services.webhook_processor import retry_failed_event
from config import MAX_RETRIES, RETRY_DELAY_SECONDS


class RetryWorker:
    def __init__(self, interval: int = RETRY_DELAY_SECONDS):
        self.interval = interval
        self._thread = None
        self._stop_event = threading.Event()

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=5)

    def _run(self):
        # Wait a bit on startup so the app finishes initializing
        time.sleep(2)
        while not self._stop_event.is_set():
            try:
                self._tick()
            except Exception as exc:
                # Worker must never die; log and continue
                print(f"[RetryWorker] Error during tick: {exc}")
            time.sleep(self.interval)

    def _tick(self):
        db = SessionLocal()
        try:
            candidates = (
                db.query(WebhookEvent)
                .filter(WebhookEvent.status.in_(["pending", "failed"]))
                .filter(WebhookEvent.retry_count < MAX_RETRIES)
                .all()
            )

            for event in candidates:
                retry_failed_event(event, db)
                db.commit()
        finally:
            db.close()


worker = RetryWorker()
