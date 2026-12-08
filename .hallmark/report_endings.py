"""Report the line endings of the files this task touched."""

import io
import os

ROOT = r"D:\Projects\MessForecast"

FILES = [
    "static/css/kitchen.css",
    "static/css/app.css",
    "static/css/auth.css",
    "static/css/landing.css",
    "templates/kitchen/dashboard.html",
    "templates/kitchen/screen.html",
    "templates/console/people.html",
    "templates/console/strength.html",
    "templates/console/settings.html",
    "templates/base.html",
    "templates/landing/index.html",
    "templates/registration/auth_base.html",
    "apps/reporting/views.py",
    "apps/reporting/console_views.py",
    "apps/reporting/console_urls.py",
    "apps/accounts/people_views.py",
    "apps/accounts/models.py",
    "apps/accounts/registration.py",
    "apps/accounts/views.py",
    "apps/attendance/strength.py",
    "apps/attendance/services.py",
    "apps/attendance/console_views.py",
    "apps/core/caching.py",
    "apps/menu/services.py",
    "apps/catalog/services.py",
    "apps/catalog/views.py",
    "apps/api/views.py",
    "apps/waste/services.py",
    "apps/demand/services.py",
    "apps/reporting/services.py",
    "apps/accounts/migrations/0005_user_academic_year_user_fee_category.py",
    "apps/accounts/migrations/0006_registrationcode_issued_by.py",
    "tests/test_people_and_strength.py",
    "tests/test_caching.py",
]

bad = []
for name in FILES:
    path = os.path.join(ROOT, name)
    if not os.path.exists(path):
        print(f"{name:<64} missing")
        continue
    with io.open(path, "rb") as handle:
        data = handle.read()
    crlf = data.count(b"\r\n")
    lf = data.count(b"\n") - crlf
    if crlf and not lf:
        style = "CRLF"
    elif lf and not crlf:
        style = "LF"
    else:
        style = "mixed"
    if style != "CRLF":
        bad.append(name)
    print(f"{name:<64} {style}")

print()
if bad:
    print("not CRLF:", bad)
else:
    print("every file uses CRLF, the convention in this repository")
