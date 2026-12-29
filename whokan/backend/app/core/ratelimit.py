"""
Limits on how often one visitor or account can do something.

Counts live in Redis when REDIS_URL is set, so replicas share them, and in
memory otherwise. If Redis is down, requests are allowed.
"""
import logging
import os
import time
from typing import Dict, Tuple

import redis
from fastapi import Depends, HTTPException, Request

from app.core.config import settings
from app.db.models import User
from app.deps import get_current_user

log = logging.getLogger("whokan.ratelimit")
_redis = redis.Redis.from_url(os.environ["REDIS_URL"], socket_timeout=1, socket_connect_timeout=1) \
    if os.environ.get("REDIS_URL") else None
_memory: Dict[str, Tuple[int, float]] = {}


def allow(name: str, who: str, times: int, seconds: int) -> bool:
    """Count one use by `who`; False once there were `times` in this window."""
    if not settings.RATE_LIMITS:
        return True
    window = int(time.time() // seconds)
    key = f"limit:{name}:{who}:{window}"
    if _redis:
        try:
            count, _ = _redis.pipeline().incr(key).expire(key, seconds).execute()
        except redis.RedisError as error:
            log.warning("Rate limits are off: %s", error)
            return True
        return count <= times
    now = time.time()
    if len(_memory) > 10000:
        for old in [k for k, (_, ends) in _memory.items() if ends < now]:
            del _memory[old]
    count = _memory.get(key, (0, 0))[0] + 1
    _memory[key] = (count, now + seconds)
    return count <= times


def check(name: str, who: str, times: int, seconds: int) -> None:
    if not allow(name, who, times, seconds):
        raise HTTPException(status_code=429, detail="Too many tries. Please wait a while and try again.")


def client_ip(request: Request) -> str:
    # The header is only trustworthy because the proxy sets it.
    return (settings.CLIENT_IP_HEADER and request.headers.get(settings.CLIENT_IP_HEADER)) or (
        request.client.host if request.client else "unknown")


def per_visitor(name: str, times: int, seconds: int):
    def dependency(request: Request) -> None:
        check(name, client_ip(request), times, seconds)
    return Depends(dependency)


def per_user(name: str, times: int, seconds: int):
    def dependency(user: User = Depends(get_current_user)) -> None:
        check(name, str(user.id), times, seconds)
    return Depends(dependency)
