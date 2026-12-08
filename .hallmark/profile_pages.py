"""Measure query counts and wall-clock time for the pages a user actually visits.

Run with:  python .hallmark/profile_pages.py
"""

import os
import sys
import time

sys.path.insert(0, r"D:\Projects\MessForecast")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from django.db import connection  # noqa: E402
from django.test import Client  # noqa: E402
from django.test.utils import CaptureQueriesContext  # noqa: E402

from django.conf import settings  # noqa: E402

settings.ALLOWED_HOSTS = list(settings.ALLOWED_HOSTS) + ["testserver"]

from apps.accounts.models import User  # noqa: E402

PAGES = [
    ("landing", "/"),
    ("login", "/accounts/login/"),
    ("register", "/accounts/register/"),
    ("dashboard", "/dashboard/"),
    ("dashboard-waste", "/dashboard/waste/"),
    ("dashboard-accuracy", "/dashboard/accuracy/"),
    ("dashboard-planning", "/dashboard/planning/"),
    ("console-settings", "/console/settings/"),
    ("console-menus", "/console/menus/"),
    ("console-forecast", "/console/forecast/"),
    ("console-recipes", "/console/recipes/"),
    ("console-dishes", "/console/dishes/"),
    ("console-attendance", "/console/attendance/"),
    ("console-reports", "/console/reports/"),
    ("kitchen", "/kitchen/"),
    ("scan", "/scan/"),
    ("student", "/dashboard/student/"),
]


def main() -> None:
    manager = User.objects.filter(role=User.Role.MESS_ADMIN).first() or User.objects.filter(
        role=User.Role.MESS_MANAGER
    ).first()
    if manager is None:
        print("no manager account found")
        return

    print(f"account: {manager.username} ({manager.get_role_display()})")
    print(f"{'page':<22} {'queries':>8} {'sql ms':>9} {'total ms':>9}  status")
    print("-" * 70)

    for label, path in PAGES:
        client = Client()
        client.force_login(manager)
        # warm the connection / session
        client.get(path)
        with CaptureQueriesContext(connection) as ctx:
            started = time.perf_counter()
            response = client.get(path)
            elapsed = (time.perf_counter() - started) * 1000
        sql_ms = sum(float(q.get("time", 0)) * 1000 for q in ctx.captured_queries)
        status = response.status_code
        print(f"{label:<22} {len(ctx.captured_queries):>8} {sql_ms:>9.0f} {elapsed:>9.0f}  {status}")


if __name__ == "__main__":
    main()
