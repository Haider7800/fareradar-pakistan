from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.core.config import get_settings
from app.db.session import ApiUsage, session_factory, utcnow

_lock = threading.Lock()


class BudgetExceeded(Exception):
    def __init__(self, message: str, snapshot: dict):
        super().__init__(message)
        self.snapshot = snapshot


def _month_start(now: datetime) -> datetime:
    return datetime(now.year, now.month, 1, tzinfo=timezone.utc)


def budget_snapshot() -> dict:
    settings = get_settings()
    now = utcnow()
    db = session_factory()
    try:
        month_used = db.scalar(
            select(func.coalesce(func.sum(ApiUsage.credits), 0)).where(
                ApiUsage.created_at >= _month_start(now),
                ApiUsage.state.in_(["reserved", "consumed"]),
            )
        )
        hour_used = db.scalar(
            select(func.coalesce(func.sum(ApiUsage.credits), 0)).where(
                ApiUsage.created_at >= now - timedelta(hours=1),
                ApiUsage.state.in_(["reserved", "consumed"]),
            )
        )
    finally:
        db.close()
    month_used = int(month_used or 0)
    hour_used = int(hour_used or 0)
    hard_cap = settings.monthly_search_budget
    return {
        "mode": "live" if settings.live_fares_enabled else "snapshot",
        "monthly_budget": hard_cap,
        "reserved_credits": settings.reserved_search_credits,
        "month_used": month_used,
        "month_remaining": max(0, hard_cap - month_used),
        "hourly_limit": settings.hourly_search_limit,
        "hour_used": hour_used,
        "live_enabled": settings.live_fares_enabled,
        "note": "Snapshot searches spend 0 SerpApi credits. Live searches reserve 1 credit before the provider call.",
    }


def check_budget(credits_needed: int) -> dict:
    snap = budget_snapshot()
    if credits_needed <= 0:
        return {**snap, "allowed": True, "credits_needed": 0, "reason": "Snapshot or local filter; no provider credit required."}
    if snap["month_remaining"] < credits_needed:
        return {**snap, "allowed": False, "credits_needed": credits_needed, "reason": "Monthly SerpApi budget exhausted."}
    if snap["hour_used"] + credits_needed > snap["hourly_limit"]:
        return {**snap, "allowed": False, "credits_needed": credits_needed, "reason": "Hourly SerpApi limit reached."}
    return {**snap, "allowed": True, "credits_needed": credits_needed, "reason": "Credit available."}


def reserve_credits(credits: int, action: str, detail: str = "") -> dict:
    if credits <= 0:
        db = session_factory()
        try:
            db.add(
                ApiUsage(
                    provider="snapshot",
                    action=action,
                    credits=0,
                    state="consumed",
                    detail=detail[:255],
                    created_at=utcnow(),
                )
            )
            db.commit()
        finally:
            db.close()
        return check_budget(0)

    with _lock:
        decision = check_budget(credits)
        if not decision["allowed"]:
            raise BudgetExceeded(decision["reason"], decision)
        db = session_factory()
        try:
            db.add(
                ApiUsage(
                    provider="serpapi",
                    action=action,
                    credits=credits,
                    state="reserved",
                    detail=detail[:255],
                    created_at=utcnow(),
                )
            )
            db.commit()
        finally:
            db.close()
        return check_budget(0)
