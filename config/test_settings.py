"""Test settings that run the suite against a local SQLite database.

The project's database is PostgreSQL on Supabase, which makes the suite slow
enough to be impractical: every test opens a connection across the network.
The models use no PostgreSQL-specific features, so the same suite runs
unchanged against SQLite for a fast local check.

Usage::

    python manage.py test --settings=config.test_settings

This is a development aid only. It is never used by the deployed app.
"""

from .settings import *  # noqa: F401,F403

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
        "TEST": {"NAME": ":memory:"},
    }
}
