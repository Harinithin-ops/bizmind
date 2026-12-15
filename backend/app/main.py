from collections import defaultdict
from contextlib import asynccontextmanager
from threading import Lock
from time import monotonic

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from redis import Redis
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool

from .accounts import router as accounts
from .auth import bootstrap_admin
from .config import get_settings
from .db import engine
from .workspace import router as workspace

settings = get_settings()


@asynccontextmanager
async def lifespan(_app):
    await run_in_threadpool(bootstrap_admin)
    yield


app = FastAPI(title="BizMind AI", version="1.0.0",
              lifespan=lifespan,
              docs_url=None if settings.production else "/docs",
              openapi_url=None if settings.production else "/openapi.json")
app.include_router(accounts, prefix="/api")
app.include_router(workspace, prefix="/api")
limiter = Redis.from_url(settings.redis_url, socket_timeout=2) if settings.redis_url else None
attempts = defaultdict(lambda: (0.0, 0))
lock = Lock()
AUTH_LIMITS = {"login": 15, "register": 5, "forgot": 10, "resend": 10,
               "verification-document": 6, "verify": 20, "reset": 20, "invite": 20}
INCREMENT = "local n = redis.call('INCR', KEYS[1]); if n == 1 then redis.call('EXPIRE', KEYS[1], 600) end; return n"
BODY_LIMIT_MESSAGE = "Request exceeds the upload limit."


class RequestBodyLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in {"POST", "PATCH", "PUT", "DELETE"}:
            await self.app(scope, receive, send)
            return
        path = scope["path"].rstrip("/")
        if path == "/api/datasets/upload":
            limit = 5 * settings.max_upload_bytes + 128 * 1024
        elif path in {"/api/auth/register", "/api/auth/verification-document"}:
            limit = settings.max_upload_bytes + 128 * 1024
        else:
            limit = 64 * 1024
        length = dict(scope["headers"]).get(b"content-length", b"")
        if length and (not length.isdigit() or len(length) > 20 or int(length) > limit):
            await JSONResponse({"detail": BODY_LIMIT_MESSAGE}, status_code=413)(scope, receive, send)
            return
        size = 0

        async def bounded_receive():
            nonlocal size
            message = await receive()
            if message["type"] == "http.request":
                size += len(message.get("body", b""))
                if size > limit:
                    raise HTTPException(413, BODY_LIMIT_MESSAGE)
            return message

        await self.app(scope, bounded_receive, send)


app.add_middleware(RequestBodyLimit)


@app.exception_handler(RequestValidationError)
async def validation_error(_request, error):
    return JSONResponse({"detail": [{"loc": item["loc"], "msg": item["msg"]} for item in error.errors()]}, status_code=422)


def limited(key, limit):
    if limiter:
        return limiter.eval(INCREMENT, 1, "bizmind:ratelimit:" + key) > limit
    with lock:
        now = monotonic()
        if len(attempts) > 5000:
            for old in [key for key, (end, _) in attempts.items() if end <= now]:
                del attempts[old]
            if len(attempts) > 5000 and key not in attempts:
                return True
        expiry, count = attempts[key]
        if expiry <= now:
            expiry, count = now + 600, 0
        attempts[key] = (expiry, count + 1)
        return count >= limit


@app.middleware("http")
async def request_security(request: Request, call_next):
    if request.method in {"POST", "PATCH", "PUT", "DELETE"}:
        if request.headers.get("origin") != settings.frontend_url:
            return JSONResponse({"detail": "Request origin is not allowed."}, status_code=403)
        action = request.url.path.rstrip("/").removeprefix("/api/auth/")
        if action in AUTH_LIMITS:
            client = request.client.host if request.client else "unknown"
            try:
                exceeded = await run_in_threadpool(limited, f"{action}:{client}", AUTH_LIMITS[action])
            except Exception:
                return JSONResponse({"detail": "Authentication is temporarily unavailable."}, status_code=503)
            if exceeded:
                return JSONResponse({"detail": "Too many attempts. Try again in ten minutes."}, status_code=429)
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if settings.production:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


app.add_middleware(CORSMiddleware, allow_origins=[settings.frontend_url], allow_credentials=True,
                   allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Content-Type"],
                   expose_headers=["Content-Disposition"])


@app.get("/health")
def health():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        if limiter:
            limiter.ping()
    except Exception:
        return JSONResponse({"status": "unavailable"}, status_code=503)
    return {"status": "ok", "database": "connected", "queue": "connected" if limiter else "local"}
