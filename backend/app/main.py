from collections import defaultdict
from threading import Lock
from time import monotonic

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from redis import Redis
from sqlalchemy import text

from .accounts import router as accounts
from .config import get_settings
from .db import engine
from .workspace import router as workspace

settings = get_settings()
app = FastAPI(title="BizMind AI", version="1.0.0",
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
        action = request.url.path.removeprefix("/api/auth/")
        if action in AUTH_LIMITS:
            from starlette.concurrency import run_in_threadpool

            client = request.client.host if request.client else "unknown"
            try:
                exceeded = await run_in_threadpool(limited, f"{action}:{client}", AUTH_LIMITS[action])
            except Exception:
                return JSONResponse({"detail": "Authentication is temporarily unavailable."}, status_code=503)
            if exceeded:
                return JSONResponse({"detail": "Too many attempts. Try again in ten minutes."}, status_code=429)
        declared_size = request.headers.get("content-length")
        if declared_size and declared_size.isdigit() and int(declared_size) > (5 * settings.max_upload_bytes + 128 * 1024):
            return JSONResponse({"detail": "Request exceeds the upload limit."}, status_code=413)
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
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
