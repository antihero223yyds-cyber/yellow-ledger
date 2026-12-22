"""FastAPI 应用入口。"""
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.errors import AppError, ErrCode
from app.core.rate_limit import SlidingWindowLimiter
from app.db.session import engine

logger = logging.getLogger("yellow_ledger")


def create_app() -> FastAPI:
    app = FastAPI(title=settings.APP_NAME, version="1.0.0", docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.state.limiter = SlidingWindowLimiter()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_origin_regex=settings.CORS_ORIGIN_REGEX.strip() or None,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition"],
    )

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError):
        body = {"code": exc.code, "message": exc.message}
        if exc.details is not None:
            body["details"] = exc.details
        return JSONResponse(status_code=exc.status_code, content=body)

    @app.exception_handler(RequestValidationError)
    async def handle_validation(_request: Request, exc: RequestValidationError):
        details = []
        for e in exc.errors():
            loc = ".".join(str(x) for x in e.get("loc", []) if x not in ("body", "query", "path"))
            details.append({"field": loc, "message": e.get("msg", "参数不合法")})
        first = details[0]["message"] if details else "请求参数不合法"
        return JSONResponse(
            status_code=422,
            content={"code": ErrCode.VALIDATION, "message": f"请求参数校验失败：{first}", "details": details},
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http(_request: Request, exc: StarletteHTTPException):
        message = exc.detail if isinstance(exc.detail, str) else "请求失败"
        if exc.status_code == 404 and message == "Not Found":
            message = "接口不存在"
        if exc.status_code == 405:
            message = "请求方法不允许"
        return JSONResponse(status_code=exc.status_code, content={"code": exc.status_code * 100, "message": message})

    @app.exception_handler(Exception)
    async def handle_unknown(request: Request, exc: Exception):
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"code": ErrCode.INTERNAL, "message": "服务器内部错误，请稍后重试"})

    app.include_router(api_router, prefix="/api/v1")

    @app.get("/health", include_in_schema=False)
    def root_health():
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"code": 0, "message": "success", "data": {"status": "ok"}}

    @app.get("/", include_in_schema=False)
    def root_landing():
        """直接打开后端地址时给出明确指引（前端页面由 Vercel 或本地 5173 提供）。"""
        from fastapi.responses import HTMLResponse

        if settings.ENV != "production":
            html = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>小黄账 后端服务</title>
<style>body{font-family:system-ui,'Microsoft YaHei',sans-serif;background:#fffbf2;color:#2f2a1f;margin:0;padding:48px 16px}
.box{max-width:560px;margin:0 auto;background:#fff;border:1px solid #f0e6d2;border-radius:16px;padding:28px 30px;box-shadow:0 10px 30px rgba(160,120,20,.08)}
h1{font-size:22px;margin:0 0 6px}p{line-height:1.8;color:#5e5543}a{color:#a67600;font-weight:700}
code{background:#fff4cc;padding:2px 6px;border-radius:6px}.tip{background:#fff8e6;border:1px dashed #f0c36d;border-radius:10px;padding:12px 14px;margin-top:16px}</style></head><body><div class="box">
<h1>小黄账 · 后端 API 服务运行中</h1>
<p>这里是后端接口服务（8000 端口），<strong>页面不在这个地址</strong>。</p>
<p>请打开前端页面：<a href="http://127.0.0.1:5173/">http://127.0.0.1:5173/</a></p>
<p>接口文档（Swagger）：<a href="/api/docs">http://127.0.0.1:8000/api/docs</a><br>健康检查：<code>/api/v1/health</code></p>
<div class="tip">如果前端 5173 打不开：请在 <code>frontend</code> 目录执行 <code>npm run dev</code>；若 5173 可打开但空白，请按 <code>Ctrl + F5</code> 强制刷新，或直接访问 <code>http://127.0.0.1:5173/login</code>。</div>
</div></body></html>"""
        else:
            html = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>小黄账 后端服务</title>
<style>body{font-family:system-ui,'Microsoft YaHei',sans-serif;background:#fffbf2;color:#2f2a1f;margin:0;padding:48px 16px}
.box{max-width:560px;margin:0 auto;background:#fff;border:1px solid #f0e6d2;border-radius:16px;padding:28px 30px;box-shadow:0 10px 30px rgba(160,120,20,.08)}
h1{font-size:22px;margin:0 0 6px}p{line-height:1.8;color:#5e5543}a{color:#a67600;font-weight:700}
code{background:#fff4cc;padding:2px 6px;border-radius:6px}.tip{background:#fff8e6;border:1px dashed #f0c36d;border-radius:10px;padding:12px 14px;margin-top:16px}</style></head><body><div class="box">
<h1>小黄账 · 后端 API 服务运行中</h1>
<p>这是后端接口服务，<strong>用户页面在 Vercel 前端域名打开</strong>（不在这个地址）。</p>
<p>接口文档（Swagger）：<a href="/api/docs">/api/docs</a><br>健康检查：<code>/api/v1/health</code></p>
<div class="tip">云端免费实例在 15 分钟无访问后会休眠，下一次请求需要约 1 分钟唤醒，请耐心等待后重试。</div>
</div></body></html>"""
        return HTMLResponse(html)

    return app


app = create_app()
