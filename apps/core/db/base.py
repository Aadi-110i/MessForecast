"""The database wrapper, with a retry when the pooler says no.

The platform is often run against a managed PostgreSQL - a managed instance
in another region, or a pooler in front of one. Those poolers have a limit
on how many sessions they will hand out, and the refusal looks like this:

    FATAL: (EMAXCONNSESSION) max clients reached in session mode -
           max clients are limited to pool_size: 15

That is a **transient** condition, not a broken database. Every session is
held by a process that is busy, idle, or has just been restarted and has
not yet been noticed. Refusing the request outright turns a few seconds of
waiting into a 500 in front of the reader.

So the connection is retried, a few times, with a growing pause. The retry
only applies to the pool-exhaustion case; a genuine failure - bad
credentials, a missing database - is raised at once, because retrying that
would only make the error arrive later.

How long to wait is a deployment question, so it is read from the
environment rather than written into the code.
"""

from __future__ import annotations

import os
import time

from django.db.backends.postgresql import base as postgresql_base
from django.db.utils import OperationalError

#: The parts of the driver's message that mean "try again in a moment",
#: rather than "the database is broken".
#:
#: The first group is a pool that is full. The second is a session the
#: server has closed under us - which a pooled database does routinely when
#: it reclaims an idle session. The third is the network between here and
#: there, which blips.
POOL_EXHAUSTED = (
    "max clients reached",
    "too many clients",
    "sorry, too many clients already",
    "remaining connection slots",
    "no more connections allowed",
)

CONNECTION_CLOSED = (
    "the connection is closed",
    "connection not open",
    "server closed the connection",
    "connection already closed",
    "terminating connection",
)

NETWORK_BLEEP = (
    "failed to resolve host",
    "name or service not known",
    "getaddrinfo",
    "could not translate host name",
    "temporary failure in name resolution",
    "network is unreachable",
    "connection timed out",
)


def _is_pool_exhausted(exc: Exception) -> bool:
    """True when the error means the pool is full."""
    message = str(exc).lower()
    return any(phrase in message for phrase in POOL_EXHAUSTED)


def _is_closed_connection(exc: Exception) -> bool:
    """True when the error means the session was closed under us."""
    message = str(exc).lower()
    return any(phrase in message for phrase in CONNECTION_CLOSED)


def _is_network_blip(exc: Exception) -> bool:
    """True when the error is the network between here and the database."""
    message = str(exc).lower()
    return any(phrase in message for phrase in NETWORK_BLEEP)


def _is_transient(exc: Exception) -> bool:
    """True when the error is worth waiting out."""
    return (
        _is_pool_exhausted(exc)
        or _is_closed_connection(exc)
        or _is_network_blip(exc)
    )


def _setting(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


class DatabaseWrapper(postgresql_base.DatabaseWrapper):
    """PostgreSQL, with patience.

    A connection that is refused because the pool is full is asked for
    again, a few times, rather than being turned into an error in front of
    the person using the product.
    """

    #: How many extra attempts to make.
    pool_retry_attempts = _setting("POSTGRES_POOL_RETRY_ATTEMPTS", 3)
    #: The first pause, in seconds. It grows with each attempt.
    pool_retry_delay = _setting("POSTGRES_POOL_RETRY_DELAY", 0.5)

    def ensure_connection(self):
        attempts = max(0, int(self.pool_retry_attempts)) + 1
        for attempt in range(attempts):
            try:
                # A session the server closed under us is of no use. It is
                # dropped here so that Django opens a new one, rather than
                # handing a closed connection to the cursor.
                if getattr(self, "connection", None) is not None and getattr(
                    self.connection, "closed", False
                ):
                    self.connection = None
                return super().ensure_connection()
            except OperationalError as exc:
                if attempt == attempts - 1 or not _is_transient(exc):
                    raise
                pause = self.pool_retry_delay * (attempt + 1)
                time.sleep(pause)
