import json
from typing import Any

import redis
from redis.exceptions import RedisError

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class RedisClient:
    def __init__(self, url: str, default_ttl: int) -> None:
        # Inisialisasi koneksi Redis dengan timeout singkat untuk mencegah blocking
        self._default_ttl = default_ttl
        self._client = redis.Redis.from_url(
            url,
            decode_responses=True,
            socket_connect_timeout=2,
            socket_timeout=2,
        )

    def ping(self) -> bool:
        # Periksa ketersediaan layanan Redis
        try:
            return bool(self._client.ping())
        except RedisError as exc:
            logger.warning("Redis unavailable during ping: %s", exc)
            return False

    def get_json(self, key: str) -> Any | None:
        # Ambil data JSON dari cache dengan fallback aman saat Redis gagal
        try:
            raw_value = self._client.get(key)
            return json.loads(raw_value) if raw_value is not None else None
        except (RedisError, json.JSONDecodeError) as exc:
            logger.warning("Redis GET fallback for key '%s': %s", key, exc)
            return None

    def set_json(self, key: str, value: Any, ttl: int | None = None) -> bool:
        # Simpan data JSON ke cache dengan TTL default atau kustom
        try:
            serialized = json.dumps(value, default=str)
            self._client.setex(key, ttl or self._default_ttl, serialized)
            return True
        except (RedisError, TypeError) as exc:
            logger.warning("Redis SET skipped for key '%s': %s", key, exc)
            return False

    def increment_with_ttl(self, key: str, window_seconds: int) -> int | None:
        # Naikkan counter atomik untuk rate limiting dan pasang TTL pada hit pertama
        try:
            count = int(self._client.incr(key))
            if count == 1:
                self._client.expire(key, window_seconds)
            return count
        except RedisError as exc:
            logger.warning("Redis rate-limit fallback for key '%s': %s", key, exc)
            return None

    def delete(self, *keys: str) -> bool:
        # Hapus satu atau lebih key untuk invalidasi cache
        if not keys:
            return True
        try:
            self._client.delete(*keys)
            return True
        except RedisError as exc:
            logger.warning("Redis DELETE skipped for keys %s: %s", keys, exc)
            return False

    def delete_pattern(self, pattern: str) -> bool:
        # Hapus key berdasarkan pola prefix menggunakan SCAN agar tidak memblokir Redis
        try:
            keys = list(self._client.scan_iter(match=pattern, count=100))
            if keys:
                self._client.delete(*keys)
            return True
        except RedisError as exc:
            logger.warning("Redis pattern delete skipped for '%s': %s", pattern, exc)
            return False

    def close(self) -> None:
        # Tutup connection pool Redis saat aplikasi dimatikan
        try:
            self._client.close()
        except RedisError:
            pass


redis_client = RedisClient(
    url=settings.redis_url,
    default_ttl=settings.redis_default_ttl,
)