"""Session and token revocation.

Changing a password has to end the old credentials everywhere, not just in
the browser that asked for the change. Two things have to be dealt with:

* the API's refresh tokens, which are self-contained JWTs and keep working
  until something refuses them, and
* the browser sessions, which Django invalidates on its own because the
  session stores a hash of the password it was opened with.

The refresh tokens are the part that needs care. Deleting the outstanding
rows is *not* enough: ``simplejwt`` refuses a token only when a blacklisted
row points at it, so a token whose outstanding row has been deleted is still
accepted. The tokens have to be blacklisted, one by one.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def revoke_refresh_tokens(user) -> int:
    """Blacklist every refresh token the account holds.

    Returns the number of tokens that were revoked. Tokens that have already
    been blacklisted, and tokens that have expired, are left alone: neither
    can be used, and an expired token cannot be blacklisted at all.
    """
    from rest_framework_simplejwt.exceptions import TokenError
    from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
    from rest_framework_simplejwt.tokens import RefreshToken

    revoked = 0
    for outstanding in OutstandingToken.objects.filter(user=user).only("token"):
        try:
            RefreshToken(outstanding.token).blacklist()
        except TokenError:
            # Already blacklisted, or past its expiry. Either way it is dead.
            continue
        except Exception:  # pragma: no cover - defensive
            logger.exception(
                "Could not blacklist a refresh token for %s.", getattr(user, "username", user)
            )
            continue
        revoked += 1

    if revoked:
        logger.info(
            "Revoked %s refresh token(s) for %s.", revoked, getattr(user, "username", user)
        )
    return revoked
