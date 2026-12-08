"""Normalise line endings to CRLF, the convention this repository uses.

``core.autocrlf`` is true and there is no ``.gitattributes``, so every file
in the working copy is expected to end its lines with CRLF. Editing a file
with a script that reads it as text and writes it back with ``\\n`` quietly
changes every line in it, which makes a diff unreadable.

Run:  python .hallmark/normalise_endings.py
"""

import io
import os
import sys

ROOT = r"D:\Projects\MessForecast"

#: Files to normalise. Each is a file this task has touched.
TARGETS = [
    "apps/reporting/services.py",
    "apps/demand/services.py",
    "apps/waste/services.py",
    "apps/reporting/console_views.py",
    "apps/reporting/views.py",
    "apps/accounts/people_views.py",
    "apps/core/caching.py",
    "apps/attendance/strength.py",
    "apps/menu/services.py",
    "apps/catalog/services.py",
    "apps/catalog/views.py",
    "apps/api/views.py",
    "apps/attendance/services.py",
    "apps/attendance/console_views.py",
    "apps/accounts/models.py",
    "apps/accounts/registration.py",
    "apps/accounts/views.py",
    "apps/reporting/console_urls.py",
    "templates/console/people.html",
    "templates/console/strength.html",
    "templates/console/settings.html",
    "templates/base.html",
    "templates/kitchen/dashboard.html",
    "templates/kitchen/screen.html",
    "templates/landing/index.html",
    "templates/registration/auth_base.html",
    "static/css/app.css",
    "static/css/auth.css",
    "static/css/kitchen.css",
    "static/css/landing.css",
    "apps/accounts/migrations/0005_user_academic_year_user_fee_category.py",
    "apps/accounts/migrations/0006_registrationcode_issued_by.py",
    "tests/test_people_and_strength.py",
    "tests/test_caching.py",
]


def normalise(path: str) -> str | None:
    with io.open(path, "rb") as handle:
        data = handle.read()

    if b"\x00" in data[:2048]:
        return "binary, skipped"

    crlf = data.count(b"\r\n")
    lf = data.count(b"\n") - crlf
    if lf == 0:
        return "already CRLF"

    fixed = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    with io.open(path, "wb") as handle:
        handle.write(fixed)
    return f"converted {lf} LF lines ({crlf} were already CRLF)"


def main() -> None:
    for name in TARGETS:
        path = os.path.join(ROOT, name)
        if not os.path.exists(path):
            continue
        result = normalise(path)
        if result and "skipped" not in result:
            print(f"{name:<44} {result}")


if __name__ == "__main__":
    main()
