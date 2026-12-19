from datetime import datetime, timezone
from email.utils import format_datetime
import hashlib
import json

from fastapi import Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel


def _format_http_datetime(dt: datetime) -> str:
    # Ubah datetime (termasuk naive datetime dari MySQL) ke format HTTP-date GMT standar RFC 9110
    aware_dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    return format_datetime(aware_dt, usegmt=True)


def _compute_etag(payload_dict: dict) -> str:
    # Hitung ETag deterministik berbasis SHA-256 dari konten JSON terurut
    canonical = json.dumps(payload_dict, sort_keys=True, separators=(",", ":"), default=str)
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:32]
    return f'"{digest}"'


def build_cached_response(
    request: Request,
    payload: BaseModel,
    cache_control: str,
    cache_status: str | None = None,
    last_modified: datetime | None = None,
    vary: str | None = None,
) -> Response:
    # Bangun HTTP response dengan ETag, Cache-Control, dan dukungan 304 Not Modified
    data = payload.model_dump(mode="json")
    etag = _compute_etag(data)

    headers: dict[str, str] = {
        "Cache-Control": cache_control,
        "ETag": etag,
    }
    if cache_status:
        headers["X-Cache"] = cache_status
    if last_modified is not None:
        headers["Last-Modified"] = _format_http_datetime(last_modified)
    if vary:
        headers["Vary"] = vary

    if_none_match = request.headers.get("if-none-match", "")
    client_etags = {tag.strip() for tag in if_none_match.split(",") if tag.strip()}
    if etag in client_etags or "*" in client_etags:
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=headers)

    return JSONResponse(content=data, status_code=status.HTTP_200_OK, headers=headers)