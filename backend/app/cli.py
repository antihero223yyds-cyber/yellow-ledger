"""命令行工具：初始化平台管理员、清理过期草稿与 AI 解析日志。

用法（在 backend 目录）：
  python -m app.cli create-admin --username admin --email admin@example.com --password "Admin@12345"
  python -m app.cli reset-password --username admin --password "NewPass@12345"   # 忘记密码时在数据库直接重置
  python -m app.cli purge-expired-drafts
  python -m app.cli purge-ai-logs [--days 30]
"""
import argparse
import sys
from datetime import timedelta

from sqlalchemy import delete, func, select

from app.core.config import settings
from app.core.security import hash_password
from app.core.timeutil import utcnow
from app.db.session import SessionLocal
from app.models import AiDraft, AiParseLog, User
from app.services import ledger_service, settings_service


def create_admin(args) -> int:
    db = SessionLocal()
    try:
        if db.scalar(select(User.id).where((func.lower(User.username) == args.username.lower()) | (User.email == args.email.lower()))):
            print("用户名或邮箱已存在")
            return 1
        if len(args.password) < 8:
            print("密码至少 8 位")
            return 1
        user = User(
            username=args.username.strip(),
            email=args.email.strip().lower(),
            password_hash=hash_password(args.password),
            is_platform_admin=True,
            status="active",
        )
        db.add(user)
        db.flush()
        from app.models import UserSetting

        setting = UserSetting(user_id=user.id)
        db.add(setting)
        db.flush()
        ledger_service.create_personal_ledger_for_user(db, user, setting)
        db.commit()
        print(f"平台管理员已创建：{user.username} ({user.email})，id={user.id}")
        return 0
    finally:
        db.close()


def reset_password(args) -> int:
    """忘记密码时重置：密码只保存 Argon2id 哈希，无法找回原文，只能用此命令换成新密码。"""
    db = SessionLocal()
    try:
        if not args.username and not args.email:
            print("请提供 --username 或 --email")
            return 1
        stmt = select(User)
        if args.username:
            stmt = stmt.where(func.lower(User.username) == args.username.strip().lower())
        else:
            stmt = stmt.where(User.email == args.email.strip().lower())
        user = db.scalar(stmt)
        if user is None:
            print("未找到该用户")
            return 1
        pwd = args.password or ""
        if len(pwd) < 8 or len(pwd) > 64 or pwd.strip() != pwd:
            print("新密码需为 8-64 位，且首尾不能有空格")
            return 1
        user.password_hash = hash_password(pwd)
        user.token_version = user.token_version + 1  # 让旧登录会话全部失效
        db.commit()
        print(f"已重置 {user.username} 的密码，旧登录会话已失效")
        return 0
    finally:
        db.close()


def purge_expired_drafts(_args) -> int:
    db = SessionLocal()
    try:
        cutoff = utcnow() - timedelta(hours=24)
        res = db.execute(
            delete(AiDraft).where(AiDraft.status.in_(("cancelled", "expired", "confirmed")), AiDraft.updated_at < cutoff)
        )
        db.commit()
        print(f"已清理过期/已处理草稿 {res.rowcount or 0} 条")
        return 0
    finally:
        db.close()


def purge_ai_logs(args) -> int:
    db = SessionLocal()
    try:
        days = args.days or int(settings_service.get_setting(db, "ai_log_retention_days", settings.AI_LOG_RETENTION_DAYS))
        cutoff = utcnow() - timedelta(days=days)
        res = db.execute(delete(AiParseLog).where(AiParseLog.created_at < cutoff))
        db.commit()
        print(f"已清理 {days} 天前的 AI 解析日志 {res.rowcount or 0} 条")
        return 0
    finally:
        db.close()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="小黄账后端命令行工具")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_admin = sub.add_parser("create-admin", help="创建平台管理员及其个人账本")
    p_admin.add_argument("--username", required=True)
    p_admin.add_argument("--email", required=True)
    p_admin.add_argument("--password", required=True)
    p_admin.set_defaults(func=create_admin)

    p_reset = sub.add_parser("reset-password", help="忘记密码时重置指定用户密码（密码为哈希保存，不可找回）")
    p_reset.add_argument("--username", default=None)
    p_reset.add_argument("--email", default=None)
    p_reset.add_argument("--password", required=True)
    p_reset.set_defaults(func=reset_password)

    p_drafts = sub.add_parser("purge-expired-drafts", help="清理一天前已取消/过期/已确认的草稿")
    p_drafts.set_defaults(func=purge_expired_drafts)

    p_logs = sub.add_parser("purge-ai-logs", help="按保留天数清理 AI 解析日志")
    p_logs.add_argument("--days", type=int, default=None)
    p_logs.set_defaults(func=purge_ai_logs)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
