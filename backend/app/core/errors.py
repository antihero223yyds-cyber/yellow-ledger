"""统一业务错误与错误码。响应格式：{code, message, details?}。"""


class ErrCode:
    OK = 0
    VALIDATION = 40000
    MISSING_AMOUNT = 40001
    INVITE_REQUIRED = 40010
    INVITE_INVALID = 40011
    INVITE_EXPIRED = 40012
    INVITE_EXHAUSTED = 40013
    LEDGER_DELETED = 41010
    DRAFT_EXPIRED = 41011

    AUTH_REQUIRED = 40100
    INVALID_CREDENTIALS = 40101
    TOKEN_EXPIRED = 40102
    TOKEN_INVALID = 40103
    USER_DISABLED = 40310
    OLD_PASSWORD_WRONG = 40311

    FORBIDDEN = 40300
    ROLE_FORBIDDEN = 40301
    NOT_OWNER = 40302

    NOT_FOUND = 40400
    RESOURCE_NOT_FOUND = 40401

    CONFLICT = 40900
    USERNAME_TAKEN = 40910
    EMAIL_TAKEN = 40911
    ALREADY_MEMBER = 40912
    DRAFT_STATE = 40920
    BUDGET_CONFLICT = 40930
    OWNER_CANNOT_LEAVE = 40940
    CATEGORY_IN_USE = 40950
    CATEGORY_SYSTEM = 40951
    MEMBER_LAST_OWNER = 40952

    RATE_LIMITED = 42900

    REFUND_ORIGINAL_MISSING = 42210
    REFUND_EXCEED = 42211
    REFUND_INVALID = 42212
    ORIGINAL_HAS_REFUND = 42213
    REFUND_MISMATCH = 42214

    INTERNAL = 50000


class AppError(Exception):
    def __init__(self, status_code: int, code: int, message: str, details=None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details


def bad_request(message: str, code: int = ErrCode.VALIDATION, details=None) -> AppError:
    return AppError(400, code, message, details)


def unauthorized(message: str = "未登录或登录已失效", code: int = ErrCode.AUTH_REQUIRED) -> AppError:
    return AppError(401, code, message)


def forbidden(message: str = "没有操作权限", code: int = ErrCode.FORBIDDEN) -> AppError:
    return AppError(403, code, message)


def not_found(message: str = "资源不存在", code: int = ErrCode.NOT_FOUND) -> AppError:
    return AppError(404, code, message)


def conflict(message: str, code: int = ErrCode.CONFLICT, details=None) -> AppError:
    return AppError(409, code, message, details)


def unprocessable(message: str, code: int = ErrCode.VALIDATION, details=None) -> AppError:
    return AppError(422, code, message, details)
