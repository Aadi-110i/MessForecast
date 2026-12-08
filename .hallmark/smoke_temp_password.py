"""The one-time password must be shown once, and never in the URL."""

import os
import sys

sys.path.insert(0, r"D:\Projects\MessForecast")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402

settings.ALLOWED_HOSTS = list(settings.ALLOWED_HOSTS) + ["testserver"]

from django.test import Client  # noqa: E402
from django.urls import reverse  # noqa: E402

from apps.accounts.models import User  # noqa: E402

FAILURES = []


def check(label, condition, detail=""):
    print(f"  [{'ok  ' if condition else 'FAIL'}] {label}" + (f"  {detail}" if detail and not condition else ""))
    if not condition:
        FAILURES.append(label)


def main() -> None:
    admin = User.objects.filter(role=User.Role.MESS_ADMIN).first()
    client = Client()
    client.force_login(admin)

    User.objects.filter(username="tempcheck").delete()

    response = client.post(
        reverse("console-people-create"),
        {"role": "STUDENT", "username": "tempcheck", "first_name": "Temp"},
    )
    check("the create redirects", response.status_code == 302)
    location = response.get("Location", "")
    check("the password is not in the URL", "password" not in location.lower(), location)

    body = client.get(reverse("console-people")).content.decode()
    check("the password is shown on the screen", "temporary password" in body)
    check("the username is on the screen", "tempcheck" in body)

    # Reading it again must not show it: it is shown once.
    body2 = client.get(reverse("console-people")).content.decode()
    check("it is not shown a second time", "temporary password" not in body2)

    User.objects.filter(username="tempcheck").delete()

    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILURES: {FAILURES}")
        sys.exit(1)
    print("all good")


if __name__ == "__main__":
    main()
