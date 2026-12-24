"""Use Redis server time and one atomic token-bucket operation per admission decision."""

import hashlib
from dataclasses import dataclass

from redis.asyncio import Redis
from redis.exceptions import RedisError

from relay.api.errors import APIError

_SCRIPT = """
local clock = redis.call('TIME')
local now = tonumber(clock[1]) + tonumber(clock[2]) / 1000000
local states = {}
local retry = 0
for i, key in ipairs(KEYS) do
  local rate = tonumber(ARGV[(i-1)*2+1]) / 60
  local capacity = tonumber(ARGV[(i-1)*2+2])
  local previous = redis.call('HMGET', key, 'tokens', 'at')
  local tokens = tonumber(previous[1]) or capacity
  local at = tonumber(previous[2]) or now
  tokens = math.min(capacity, tokens + math.max(0, now-at) * rate)
  if tokens < 1 then retry = math.max(retry, math.ceil((1-tokens)/rate)) end
  states[i] = {tokens, math.ceil(capacity/rate)+60}
end
if retry > 0 then return retry end
for i, key in ipairs(KEYS) do
  redis.call('HSET', key, 'tokens', states[i][1]-1, 'at', now)
  redis.call('EXPIRE', key, states[i][2])
end
return 0
"""


@dataclass(frozen=True)
class Bucket:
    """Describe a separately scoped admission budget."""

    subject: str
    per_minute: int
    burst: int


class RateLimiter:
    """Share limits across API instances; a failed dependency cannot disable admission controls."""

    def __init__(self, redis: Redis, namespace: str) -> None:
        """Use an application namespace instead of flushing unrelated Redis data."""
        self.redis, self.namespace = redis, namespace

    async def check(self, *buckets: Bucket) -> None:
        """Consume all requested buckets together or reject without consuming any."""
        keys = [
            self.namespace + ":" + hashlib.sha256(b.subject.encode()).hexdigest() for b in buckets
        ]
        arguments = [value for b in buckets for value in (b.per_minute, b.burst)]
        try:
            result = await self.redis.eval(_SCRIPT, len(keys), *keys, *arguments)
            delay = int(result)
        except RedisError:
            raise APIError(
                503,
                "rate_limit_unavailable",
                "Request admission is temporarily unavailable",
                retry_after=1,
            ) from None
        if delay:
            raise APIError(
                429, "rate_limited", "Please wait before trying again", retry_after=delay
            )
