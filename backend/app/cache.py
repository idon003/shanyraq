import json
import logging

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import settings

TTL_SECONDS = 300

logger = logging.getLogger(__name__)

# Short timeouts: a slow or missing Redis must not slow the API down much.
redis = Redis.from_url(
    settings.redis_url,
    decode_responses=True,
    socket_timeout=0.2,
    socket_connect_timeout=0.2,
)


def _version_key(tenant_id: int, name: str) -> str:
    return f"tenant:{tenant_id}:{name}:version"


async def cached(tenant_id: int, name: str, load):
    """Return the cached value, or call load() and cache what it returns.

    The key contains a version number that invalidate() raises. If data changes
    while we are loading it, our old result is saved under the old version,
    where nobody will read it.

    If Redis is down we just load from the database.
    """
    try:
        version = await redis.get(_version_key(tenant_id, name)) or "0"
        key = f"tenant:{tenant_id}:{name}:v{version}"
        value = await redis.get(key)
    except RedisError:
        logger.warning("Redis is unavailable, reading from the database")
        return await load()

    if value is not None:
        return json.loads(value)

    data = await load()
    try:
        await redis.set(key, json.dumps(data), ex=TTL_SECONDS)
    except RedisError:
        logger.warning("Redis is unavailable, result not cached")
    return data


async def invalidate(tenant_id: int, name: str):
    """Call after the change is committed."""
    try:
        await redis.incr(_version_key(tenant_id, name))
    except RedisError:
        # The old value expires by itself after TTL_SECONDS.
        logger.warning("Redis is unavailable, cache not invalidated")
