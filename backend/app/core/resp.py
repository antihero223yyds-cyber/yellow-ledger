"""统一响应封装。"""
from typing import Any

from app.core.errors import ErrCode


def ok(data: Any = None, message: str = "success") -> dict:
    return {"code": ErrCode.OK, "message": message, "data": data}


def page(items: list, total: int, page_no: int, page_size: int) -> dict:
    pages = (total + page_size - 1) // page_size if page_size else 0
    return {
        "items": items,
        "total": total,
        "page": page_no,
        "page_size": page_size,
        "pages": pages,
    }
