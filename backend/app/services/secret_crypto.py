"""本地敏感配置的对称加密（仅用于保存在数据库里的第三方 API Key）。

密钥由 JWT_SECRET 派生，密文带 "enc:" 前缀；不落明文日志、不随接口返回。
"""
import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings


def _fernet() -> Fernet:
    digest = hashlib.sha256(("yellow-ledger:secret:" + settings.JWT_SECRET).encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(plain: str) -> str:
    return "enc:" + _fernet().encrypt(plain.encode("utf-8")).decode("ascii")


def decrypt_secret(stored: str | None) -> str | None:
    if not stored or not isinstance(stored, str) or not stored.startswith("enc:"):
        return None
    try:
        return _fernet().decrypt(stored[4:].encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, TypeError):
        return None
