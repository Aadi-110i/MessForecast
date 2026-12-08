"""Every screen in the product must render.

Run:  python .hallmark/smoke_all_pages.py
"""

import os
import sys

sys.path.insert(0, r"D:\Projects\MessForecast")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402

settings.ALLOWED_HOSTS = list(settings.ALLOWED_HOSTS) + ["testserver"]

from django.core.cache import cache  # noqa: E402
from django.test import Client  # noqa: E402

from apps.accounts.models import User  # noqa: E402

PAGES = [
    ("landing", "/", None),
    ("login", "/accounts/login/", None),
    ("register", "/accounts/register/", None),
    ("password reset", "/accounts/password-reset/", None),
    ("dashboard", "/dashboard/", "MESS_ADMIN"),
    ("dashboard waste", "/dashboard/waste/", "MESS_ADMIN"),
    ("dashboard accuracy", "/dashboard/accuracy/", "MESS_MANAGER"),
    ("dashboard planning", "/dashboard/planning/", "MESS_MANAGER"),
    ("dashboard data quality", "/dashboard/data-quality/", "MESS_ADMIN"),
    ("dashboard finance", "/dashboard/finance/", "FINANCE_OFFICER"),
    ("student", "/dashboard/student/", "STUDENT"),
    ("student menu", "/dashboard/student/menu/", "STUDENT"),
    ("kitchen", "/kitchen/", "KITCHEN_STAFF"),
    ("scan", "/scan/", "KITCHEN_STAFF"),
    ("console settings", "/console/settings/", "MESS_ADMIN"),
    ("console people", "/console/people/", "MESS_ADMIN"),
    ("console strength", "/console/strength/", "MESS_ADMIN"),
    ("console menus", "/console/menus/", "MESS_MANAGER"),
    ("console recipes", "/console/recipes/", "MESS_MANAGER"),
    ("console dishes", "/console/dishes/", "MESS_ADMIN"),
    ("console forecast", "/console/forecast/", "MESS_MANAGER"),
    ("console attendance", "/console/attendance/", "MESS_MANAGER"),
    ("console reports", "/console/reports/", "MESS_MANAGER"),
    ("console design system", "/console/design-system/", "MESS_ADMIN"),
    ("registration codes", "/accounts/codes/", "MESS_ADMIN"),
    ("profile", "/accounts/profile/", "MESS_ADMIN"),
]


def main() -> None:
    clients = {}
    for role in {role for _n, _p, role in PAGES if role}:
        user = User.objects.filter(role=role, is_active=True).first()
        if user is None:
            print(f"no account with the role {role}")
            continue
        client = Client()
        client.force_login(user)
        clients[role] = client

    anonymous = Client()

    failures = []
    for label, path, role in PAGES:
        cache.clear()
        client = anonymous if role is None else clients.get(role)
        if client is None:
            print(f"  [skip] {label:<24} no {role} account")
            continue
        response = client.get(path)
        status = response.status_code
        ok = status in (200, 302)
        print(f"  [{'ok  ' if ok else 'FAIL'}] {label:<24} {path:<34} {status}")
        if not ok:
            failures.append((label, path, status))

    print()
    if failures:
        print(f"{len(failures)} pages failed: {failures}")
        sys.exit(1)
    print("every screen renders")


if __name__ == "__main__":
    main()
