import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.router import api_router
from app.cache.redis_client import redis_client
from app.core.config import settings
from app.core.exceptions import AppException
from app.core.logging import get_logger, request_id_ctx, setup_logging
from app.database.session import check_db_health, engine

setup_logging(debug=settings.debug)
logger = get_logger(__name__)

MAX_REQUEST_BODY_BYTES = 1_048_576  # 1 MB
DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")
API_CSP = "default-src 'none'; frame-ancestors 'none'"
DOCS_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "img-src 'self' data: https://fastapi.tiangolo.com; "
    "frame-ancestors 'none'"
)


def _apply_security_headers(response: Response, path: str) -> None:
    # Pasang HTTP security headers standar OWASP dengan CSP adaptif untuk Swagger UI
    csp_policy = DOCS_CSP if path.startswith(DOCS_PATHS) else API_CSP
    response.headers["Content-Security-Policy"] = csp_policy
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Kelola resource startup dan shutdown aplikasi secara bersih
    logger.info("Starting %s in %s mode", settings.app_name, settings.app_env)
    yield
    redis_client.close()
    engine.dispose()
    logger.info("Shutdown complete")


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    debug=settings.debug,
    docs_url="/docs" if settings.debug else None,
    redoc_url="/redoc" if settings.debug else None,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_context_middleware(request: Request, call_next):
    # Terapkan Request ID, batas ukuran payload, security headers, dan pencatatan durasi
    request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
    token = request_id_ctx.set(request_id)
    start_time = time.perf_counter()

    try:
        content_length = request.headers.get("content-length")
        if content_length and content_length.isdigit() and int(content_length) > MAX_REQUEST_BODY_BYTES:
            response = JSONResponse(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                content={
                    "detail": {
                        "code": "PAYLOAD_TOO_LARGE",
                        "message": "Ukuran request melebihi batas maksimum 1 MB",
                    }
                },
            )
        else:
            response = await call_next(request)

        duration_ms = (time.perf_counter() - start_time) * 1000
        response.headers["X-Request-ID"] = request_id
        _apply_security_headers(response, request.url.path)
        logger.info(
            "%s %s -> %s (%.2f ms)",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
        )
        return response
    finally:
        request_id_ctx.reset(token)


@app.exception_handler(AppException)
async def app_exception_handler(_: Request, exc: AppException) -> JSONResponse:
    # Kembalikan error bisnis dalam format standar PRD
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": {"code": exc.code, "message": exc.message}},
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    # Ubah error validasi Pydantic menjadi format 422 yang ringkas
    first_error = exc.errors()[0] if exc.errors() else {}
    field = ".".join(str(loc) for loc in first_error.get("loc", []))
    msg = first_error.get("msg", "Input tidak valid")
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": {"code": "VALIDATION_ERROR", "message": f"{field}: {msg}"}},
    )


@app.exception_handler(SQLAlchemyError)
async def database_exception_handler(_: Request, exc: SQLAlchemyError) -> JSONResponse:
    # Tangani gangguan database tanpa membocorkan detail internal
    logger.error("Database error: %s", exc)
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "detail": {
                "code": "DATABASE_UNAVAILABLE",
                "message": "Layanan database sedang tidak tersedia",
            }
        },
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
    # Cegah kebocoran stack trace pada error tak terduga
    logger.exception("Unhandled error: %s", exc)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "detail": {
                "code": "INTERNAL_SERVER_ERROR",
                "message": "Terjadi kesalahan internal pada server",
            }
        },
    )


@app.get("/health", tags=["Health"])
def health_check() -> JSONResponse:
    # Periksa status aplikasi, MySQL (wajib), dan Redis (opsional dengan fallback)
    db_ok = check_db_health()
    redis_ok = redis_client.ping()

    http_status = status.HTTP_200_OK if db_ok else status.HTTP_503_SERVICE_UNAVAILABLE
    overall = "healthy" if (db_ok and redis_ok) else ("degraded" if db_ok else "unhealthy")

    return JSONResponse(
        status_code=http_status,
        content={
            "status": overall,
            "services": {
                "database": "up" if db_ok else "down",
                "redis": "up" if redis_ok else "down",
            },
        },
    )


app.include_router(api_router, prefix=settings.api_v1_prefix)