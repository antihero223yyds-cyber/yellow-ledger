"""系统配置读写（system_settings 表）。"""
from sqlalchemy.orm import Session

from app.models import SystemSetting


def get_setting(db: Session, key: str, default=None):
    row = db.get(SystemSetting, key)
    if row is None or row.value is None:
        return default
    return row.value


def set_setting(db: Session, key: str, value) -> None:
    row = db.get(SystemSetting, key)
    if row is None:
        row = SystemSetting(key=key, value=value)
        db.add(row)
    else:
        row.value = value
