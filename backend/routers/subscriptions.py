from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from database import get_db
from models import Subscription

router = APIRouter()


@router.get("/{user_id}")
def get_subscription(user_id: str, db: Session = Depends(get_db)):
    sub = db.query(Subscription).filter(Subscription.user_id == user_id).first()
    if not sub:
        raise HTTPException(status_code=404, detail="Subscription not found")
    return {
        "user_id": sub.user_id,
        "status": sub.status,
        "updated_at": sub.updated_at,
    }


@router.get("/")
def list_subscriptions(db: Session = Depends(get_db)):
    subs = db.query(Subscription).all()
    return [
        {
            "user_id": s.user_id,
            "status": s.status,
            "updated_at": s.updated_at,
        }
        for s in subs
    ]
