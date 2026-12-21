"""通知接口。"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.core.errors import not_found
from app.core.resp import ok, page
from app.core.timeutil import utcnow
from app.db.session import get_db
from app.models import Notification, User
from app.services.serializers import notification_out

router = APIRouter()


@router.get("/notifications")
def list_notifications(
    unread_only: bool = False,
    page_no: int = Query(default=1, alias="page", ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conds = [Notification.user_id == user.id]
    if unread_only:
        conds.append(Notification.read_at.is_(None))
    total = db.scalar(select(func.count(Notification.id)).where(*conds)) or 0
    rows = db.scalars(
        select(Notification).where(*conds)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .offset((page_no - 1) * page_size).limit(page_size)
    ).all()
    unread = db.scalar(
        select(func.count(Notification.id)).where(Notification.user_id == user.id, Notification.read_at.is_(None))
    ) or 0
    data = page([notification_out(n) for n in rows], int(total), page_no, page_size)
    data["unread_count"] = int(unread)
    return ok(data)


@router.put("/notifications/read-all")
def read_all(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        .values(read_at=utcnow())
    )
    db.commit()
    return ok(None, "已全部标为已读")


@router.put("/notifications/{notification_id}/read")
def read_one(notification_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    n = db.get(Notification, notification_id)
    if n is None or n.user_id != user.id:
        raise not_found("通知不存在")
    if n.read_at is None:
        n.read_at = utcnow()
        db.commit()
    return ok(notification_out(n))
