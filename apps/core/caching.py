"""Short-lived caching for the figures the screens read.

The platform is often run against a remote PostgreSQL - a managed instance
in another region, or a pooler in front of one. Every query then costs a
network round trip, and a screen that runs eight queries pays eight round
trips before the first pixel is drawn. The arithmetic itself is fast; the
waiting is not.

The figures cached here are derived from recorded services and from menus
the office changes a few times a week. A service is written up once, by one
person, and then does not move until the next meal; a menu cycle is edited
a handful of times a term. So a short cache is not a staleness bug, it is
the difference between a screen that takes four seconds and one that takes
four hundred milliseconds.

Two things keep this honest:

* Every key carries a **generation**. When a write lands that would change
  a figure - a scan synced, an actual saved, a menu republished - the
  generation is bumped and every cached figure becomes unreachable in one
  operation. No stale number survives a write, and no key scan is needed to
  expire them.
* The cache is **best effort**. If the cache is unavailable or the value
  cannot be pickled, the figure is recomputed. A cache problem must never
  turn into a broken screen.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from functools import wraps
from typing import Any, Callable

from django.core.cache import cache

logger = logging.getLogger(__name__)

#: How long a report figure is held. Long enough that a manager moving
#: between two screens pays for the figures once; short enough that a
#: number on screen is never more than a minute out of date.
DEFAULT_TTL = 60

#: The key that carries the current generation.
GENERATION_KEY = "mf:report-generation"

#: How long the generation counter itself is kept. It outlives every
#: figure key by a long way, so it is never missing while a figure is
#: still alive.
GENERATION_TTL = 60 * 60 * 24 * 30

#: Marker for "nothing in the cache", so a cached ``None`` is still a hit.
_MISSING = object()


def _seed_generation() -> int:
    """A fresh generation number.

    The clock is used rather than a fixed one so that a counter which has
    expired and been rebuilt never reuses a number that older figures were
    written under. A reused number would make an old figure reachable
    again, which is exactly what the generation is there to prevent.
    """
    return int(time.time())


def report_generation() -> int:
    """The current generation of the report cache.

    If the cache cannot be reached the generation is taken from the clock
    instead. Nothing is being cached in that case, so the number only has
    to be different from the last one.
    """
    try:
        generation = cache.get(GENERATION_KEY)
        if generation is None:
            cache.add(GENERATION_KEY, _seed_generation(), GENERATION_TTL)
            generation = cache.get(GENERATION_KEY)
    except Exception:  # pragma: no cover - the cache is best effort
        logger.warning("The report cache could not be read.", exc_info=True)
        return _seed_generation()
    try:
        return int(generation)
    except (TypeError, ValueError):
        return _seed_generation()


def bump_reports() -> int:
    """Invalidate every cached figure.

    Called when something is written that a figure would show - a scan
    synced, an actual saved, a menu republished. The next read of any figure
    recomputes it. This is the only invalidation path, which is what keeps a
    stale figure impossible.
    """
    try:
        return cache.incr(GENERATION_KEY)
    except ValueError:
        # The counter was never written, or it expired. Start it again with
        # a number no figure has been written under.
        seed = _seed_generation()
        cache.set(GENERATION_KEY, seed, GENERATION_TTL)
        return seed


def _key(namespace: str, parts: tuple) -> str:
    raw = json.dumps([namespace, [str(part) for part in parts]], sort_keys=True)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
    return f"mf:report:{report_generation()}:{namespace}:{digest}"


def cached_report(
    namespace: str,
    producer: Callable[[], Any],
    *parts: Any,
    ttl: int = DEFAULT_TTL,
) -> Any:
    """Return ``producer()``, from the cache when it is warm.

    ``parts`` are the inputs the figure depends on - the window, the hall,
    the limit. They are folded into the cache key, so two different windows
    never read each other's figures.
    """
    key = _key(namespace, parts)
    try:
        value = cache.get(key, _MISSING)
    except Exception:  # pragma: no cover - the cache is best effort
        logger.warning("The report cache could not be read.", exc_info=True)
        return producer()

    if value is not _MISSING:
        return value

    value = producer()
    try:
        cache.set(key, value, ttl)
    except Exception:  # pragma: no cover - the cache is best effort
        logger.warning("The report cache could not be written.", exc_info=True)
    return value


def hall_key(hall) -> str:
    """The cache-key fragment for a hall, or for "every hall"."""
    if hall is None:
        return "all"
    return str(getattr(hall, "pk", hall))


def _part(value) -> str:
    """A stable cache-key fragment for one argument.

    A model instance is reduced to its primary key, so the key does not
    carry a repr that might change with a rename.
    """
    pk = getattr(value, "pk", None)
    if pk is not None and hasattr(value, "_meta"):
        return f"{value.__class__.__name__}:{pk}"
    return str(value)


def report_cached(namespace: str, ttl: int = DEFAULT_TTL):
    """Cache a report function's result under ``namespace``.

    The decorated function keeps its signature. Its arguments are folded
    into the cache key, so ``waste_totals(a, b)`` and ``waste_totals(a, c)``
    never read each other's figures.
    """

    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs):
            parts = [_part(arg) for arg in args]
            parts += [f"{name}={_part(value)}" for name, value in sorted(kwargs.items())]
            return cached_report(namespace, lambda: func(*args, **kwargs), *parts, ttl=ttl)

        wrapper.__wrapped__ = func
        return wrapper

    return decorator
