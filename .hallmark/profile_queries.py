"""Per-query timings for the pages a user visits."""

import os
import sys
import time

sys.path.insert(0, r"D:\Projects\MessForecast")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402

settings.ALLOWED_HOSTS = list(settings.ALLOWED_HOSTS) + ["testserver"]

from django.core.cache import cache  # noqa: E402
from django.db import connection  # noqa: E402
from django.test import Client  # noqa: E402
from django.test.utils import CaptureQueriesContext  # noqa: E402

from apps.accounts.models import User  # noqa: E402

PATHS = [
    "/console/settings/",
    "/dashboard/",
    "/dashboard/waste/",
    "/console/dishes/",
    "/console/menus/",
    "/console/reports/",
    "/console/attendance/",
    "/accounts/login/",
    "/accounts/register/",
    "/",
]


def main() -> None:
    user = User.objects.filter(role=User.Role.MESS_ADMIN).first()
    client = Client()
    client.force_login(user)

    for path in PATHS:
        cache.clear()
        client.get(path)
        with CaptureQueriesContext(connection) as ctx:
            started = time.perf_counter()
            response = client.get(path)
            elapsed = (time.perf_counter() - started) * 1000
        print(f"=== {path}  {len(ctx.captured_queries)}q  {elapsed:.0f}ms  {response.status_code}")
        for query in ctx.captured_queries:
            print(f"   {float(query['time']) * 1000:>7.0f}ms  {query['sql'][:92]}")


if __name__ == "__main__":
    main()
