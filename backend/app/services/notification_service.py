"""通知写入。"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Notification


def add_notification(
    db: Session,
    user_id: int,
    type_: str,
    title: str,
    content: str,
    ledger_id: int | None = None,
    dedupe_key: str | None = None,
) -> Notification | None:
    if dedupe_key:
        db.flush()  # 让同一事务内新加入的通知对去重查询可见
        exists = db.scalar(
            select(Notification.id).where(
                Notification.user_id == user_id, Notification.dedupe_key == dedupe_key
            )
        )
        if exists:
            return None
    n = Notification(
        user_id=user_id,
        ledger_id=ledger_id,
        type=type_,
        title=title,
        content=content,
        dedupe_key=dedupe_key,
    )
    db.add(n)
    return n
