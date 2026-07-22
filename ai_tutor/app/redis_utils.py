"""Redis utilities for distributed rate limiting and caching."""

from __future__ import annotations

import logging
import uuid
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import redis.asyncio as redis_async

logger = logging.getLogger("ai_tutor.redis")

# Global Redis client (initialized lazily)
_redis_client: redis_async.Redis | None = None


async def get_redis_client(redis_url: str) -> redis_async.Redis | None:
    """Get or create a Redis client. Returns None on connection errors."""
    global _redis_client

    if not redis_url:
        return None

    if _redis_client is not None:
        return _redis_client

    try:
        import redis.asyncio as redis_async
        _redis_client = redis_async.from_url(redis_url, decode_responses=True)
        # Test the connection
        await _redis_client.ping()
        logger.info("Redis client initialized successfully")
        return _redis_client
    except ImportError as exc:
        logger.warning("redis package not installed, falling back to in-memory: %s", exc)
        return None
    except Exception as exc:
        logger.warning("Failed to connect to Redis, falling back to in-memory: %s", exc)
        _redis_client = None
        return None


async def check_rate_limit(
    redis_client: redis_async.Redis | None,
    ip: str,
    limit: int,
    window: float,
    ttl: int,
) -> bool:
    """Check if the IP is within rate limits using Redis sorted sets.

    Args:
        redis_client: Redis client (None = skip rate limiting)
        ip: Client IP address
        limit: Max requests per window
        window: Window size in seconds
        ttl: Key TTL in seconds (should be >= window)

    Returns:
        True if within limit, False if rate limited
    """
    if redis_client is None:
        return True  # No Redis = no rate limiting

    key = f"ratelimit:{ip}"
    min_score = 0.0  # Will be calculated as (server_time - window)

    try:
        # Remove entries older than the window
        # ZREMRANGEBYSCORE key min max
        min_score = (await redis_client.time())[0] - window
        await redis_client.zremrangebyscore(key, 0, min_score)

        # Count remaining entries in the window
        count = await redis_client.zcard(key)

        if count >= limit:
            logger.warning("Rate limit exceeded", extra={"ip": ip, "count": count, "limit": limit})
            return False

        # Add the new request with current timestamp as score
        request_id = str(uuid.uuid4())
        timestamp = (await redis_client.time())[0]
        await redis_client.zadd(key, {request_id: timestamp})

        # Set TTL on the key
        await redis_client.expire(key, ttl)

        return True
    except Exception as exc:
        logger.warning("Redis rate limiting failed, allowing request: %s", exc)
        return True  # Fail open: allow request if Redis fails


async def cache_get(
    redis_client: redis_async.Redis | None,
    key: str,
) -> str | None:
    """Get a value from Redis cache.

    Args:
        redis_client: Redis client (None = cache miss)
        key: Cache key

    Returns:
        Cached value or None if not found
    """
    if redis_client is None:
        return None

    try:
        return await redis_client.get(key)
    except Exception as exc:
        logger.warning("Redis cache get failed: %s", exc)
        return None


async def cache_set(
    redis_client: redis_async.Redis | None,
    key: str,
    value: str,
    ttl: int,
) -> None:
    """Set a value in Redis cache with TTL.

    Args:
        redis_client: Redis client (None = no-op)
        key: Cache key
        value: Value to cache
        ttl: TTL in seconds
    """
    if redis_client is None:
        return

    try:
        await redis_client.setex(key, ttl, value)
    except Exception as exc:
        logger.warning("Redis cache set failed: %s", exc)


async def cache_delete(
    redis_client: redis_async.Redis | None,
    pattern: str,
) -> None:
    """Delete all cache keys matching a pattern.

    Args:
        redis_client: Redis client (None = no-op)
        pattern: Key pattern (e.g., "revision:topic123:*")
    """
    if redis_client is None:
        return

    try:
        keys = []
        async for key in redis_client.scan_iter(match=pattern):
            keys.append(key)
        if keys:
            await redis_client.delete(*keys)
    except Exception as exc:
        logger.warning("Redis cache delete failed: %s", exc)


async def close_redis() -> None:
    """Close the global Redis client."""
    global _redis_client

    if _redis_client is not None:
        try:
            await _redis_client.close()
            logger.info("Redis client closed")
        except Exception as exc:
            logger.warning("Failed to close Redis client: %s", exc)
        finally:
            _redis_client = None