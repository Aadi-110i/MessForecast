"""Managing the people who use the platform.

The mess office needs to add a student or a mess worker, and take one away
again, without asking a developer. The registration codes were built for
people who sign themselves up; this is for the office that hands out the
accounts.

Two rules shape what is allowed here:

* Only the two low roles can be created. A person who can manage people
  cannot mint a new administrator, because a role that can grant access
  should not be able to grant itself.
* The last administrator cannot be removed. An office that deletes its own
  way back in is an office that cannot fix anything afterwards.
"""

from __future__ import annotations

import datetime as dt
import secrets
import string

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from apps.accounts.models import User
from apps.accounts.permissions import has_capability
from apps.catalog.models import DiningHall

#: The roles this screen may create. Anything above these would be a way of
#: handing out more access than the office needs.
CREATABLE_ROLES = (User.Role.STUDENT, User.Role.KITCHEN_STAFF)

#: How many people one page of the list holds.
PAGE_SIZE = 25

#: Roles the office manages as "their people". The other roles are the
#: platform's own administration and are listed separately.
MANAGED_ROLES = (User.Role.STUDENT, User.Role.KITCHEN_STAFF)


def _temporary_password() -> str:
    """A password nobody chose, for an account that has to work right now."""
    alphabet = string.ascii_letters + string.digits
    body = "".join(secrets.choice(alphabet) for _ in range(8))
    return f"Mf{body}!7"


def _back(**params) -> str:
    """The people screen, carrying a message."""
    query = {key: value for key, value in params.items() if value}
    url = reverse("console-people")
    if query:
        from urllib.parse import urlencode

        url = f"{url}?{urlencode(query)}"
    return url


#: Where the one-time password waits between the form and the screen that
#: shows it. It is held in the session rather than the URL, because a URL
#: ends up in the browser's history and in the server's access log.
TEMP_PASSWORD_KEY = "mf:people:temp-password"


@login_required
@require_GET
def people_console(request):
    """The people list, with the form to add one."""
    if not has_capability(request.user, "MANAGE_USERS"):
        return JsonResponse({"detail": "Not permitted"}, status=403)

    query = (request.GET.get("q") or "").strip()
    role = request.GET.get("role") or ""
    try:
        page = max(1, int(request.GET.get("page") or 1))
    except (TypeError, ValueError):
        page = 1

    people = User.objects.select_related("hall").order_by("role", "username")

    if query:
        people = people.filter(
            Q(username__icontains=query)
            | Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(email__icontains=query)
            | Q(student_identifier__icontains=query)
        )
    if role in dict(User.Role.choices):
        people = people.filter(role=role)
    elif role == "managed":
        people = people.filter(role__in=MANAGED_ROLES)

    total = people.count()
    offset = (page - 1) * PAGE_SIZE
    rows = list(people[offset : offset + PAGE_SIZE])

    # The one-time password, if an account was added without one. It is taken
    # out of the session as it is read, so it is shown once and never again.
    temp_password = request.session.pop(TEMP_PASSWORD_KEY, None)

    # The counts, for the figures along the top of the screen.
    by_role = {
        row["role"]: row["total"]
        for row in User.objects.values("role").annotate(total=Count("id"))
    }

    context = {
        "today": timezone.localdate(),
        "rows": rows,
        "query": query,
        "role": role,
        "page": page,
        "page_size": PAGE_SIZE,
        "total": total,
        "pages": max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE),
        "halls": DiningHall.objects.filter(is_active=True).order_by("name"),
        "creatable_roles": [
            (User.Role.STUDENT, "Student"),
            (User.Role.KITCHEN_STAFF, "Mess worker"),
        ],
        "role_choices": User.Role.choices,
        "figures": [
            {
                "label": "Students",
                "value": by_role.get(User.Role.STUDENT, 0),
                "note": "Accounts with the student role",
            },
            {
                "label": "Mess workers",
                "value": by_role.get(User.Role.KITCHEN_STAFF, 0),
                "note": "Kitchen staff on the tablet",
            },
            {
                "label": "Total accounts",
                "value": sum(by_role.values()),
                "note": "Everyone of every role",
            },
            {
                "label": "Showing",
                "value": len(rows),
                "note": "On this page",
            },
        ],
        "notice": request.GET.get("notice", ""),
        "form_error": request.GET.get("error", ""),
        "temp_password": temp_password,
    }
    return render(request, "console/people.html", context)


@login_required
@require_POST
def people_create(request):
    """Add a student or a mess worker."""
    if not has_capability(request.user, "MANAGE_USERS"):
        return JsonResponse({"detail": "Not permitted"}, status=403)

    username = (request.POST.get("username") or "").strip()
    first_name = (request.POST.get("first_name") or "").strip()
    last_name = (request.POST.get("last_name") or "").strip()
    email = (request.POST.get("email") or "").strip()
    identifier = (request.POST.get("student_identifier") or "").strip()
    hall_id = request.POST.get("hall") or ""
    role = (request.POST.get("role") or "").strip()
    password = request.POST.get("password") or ""
    fee_category = (request.POST.get("fee_category") or "").strip()
    academic_year_raw = (request.POST.get("academic_year") or "").strip()

    errors = {}

    academic_year = None
    if academic_year_raw:
        try:
            academic_year = int(academic_year_raw)
        except (TypeError, ValueError):
            errors["academic_year"] = "The year of study has to be a number."
        else:
            if academic_year < 1 or academic_year > 5:
                errors["academic_year"] = "The year of study is between one and five."

    if role not in CREATABLE_ROLES:
        errors["role"] = "Choose a student or a mess worker."

    if not username:
        errors["username"] = "Give the person a username."
    elif User.objects.filter(username__iexact=username).exists():
        errors["username"] = "That username is taken."

    if not password:
        password = _temporary_password()
        generated = True
    else:
        generated = False
        if len(password) < 8:
            errors["password"] = "Use at least 8 characters."

    if email and User.objects.filter(email__iexact=email).exists():
        errors["email"] = "That email is already in use."

    if identifier and User.objects.filter(student_identifier=identifier).exists():
        errors["student_identifier"] = "That identifier is already on an account."

    hall = None
    if hall_id:
        hall = DiningHall.objects.filter(pk=hall_id).first()
        if hall is None:
            errors["hall"] = "That hall is not one of ours."

    if errors:
        first = next(iter(errors.values()))
        return redirect(_back(error=first))

    user = User.objects.create_user(
        username=username,
        password=password,
        email=email,
        first_name=first_name,
        last_name=last_name,
        role=role,
        hall=hall,
        student_identifier=identifier or None,
        academic_year=academic_year,
        fee_category=fee_category,
    )

    if generated:
        # The password is shown once, on the next screen, and never again: it
        # is not stored anywhere in a readable form and it is not emailed.
        # It waits in the session rather than in the URL, because a URL ends
        # up in the browser's history and in the server's access log.
        request.session[TEMP_PASSWORD_KEY] = {
            "username": user.username,
            "password": password,
        }
        notice = f"{user.get_full_name() or user.username} added."
    else:
        notice = f"{user.get_full_name() or user.username} added."

    return redirect(_back(notice=notice))


@login_required
@require_POST
def people_delete(request, user_id: int):
    """Take an account off the platform.

    The attendance a student recorded is not deleted with them. Every
    attendance record carries the identifier it was scanned under, so the
    history of the mess stays readable after the account is gone.
    """
    if not has_capability(request.user, "MANAGE_USERS"):
        return JsonResponse({"detail": "Not permitted"}, status=403)

    user = get_object_or_404(User, pk=user_id)

    if user.pk == request.user.pk:
        return redirect(_back(error="You cannot delete the account you are signed in with."))

    if user.role == User.Role.ADMINISTRATOR:
        remaining = (
            User.objects.filter(role=User.Role.ADMINISTRATOR, is_active=True)
            .exclude(pk=user.pk)
            .count()
        )
        if remaining == 0:
            return redirect(
                _back(error="This is the last administrator. Promote someone else first.")
            )

    name = user.get_full_name() or user.username
    user.delete()
    return redirect(_back(notice=f"{name} deleted."))


@login_required
@require_POST
def people_toggle(request, user_id: int):
    """Disable an account, or enable it again.

    Disabling keeps the account and everything it has done, and takes away
    its access. It is the reversible half of deleting.
    """
    if not has_capability(request.user, "MANAGE_USERS"):
        return JsonResponse({"detail": "Not permitted"}, status=403)

    user = get_object_or_404(User, pk=user_id)

    if user.pk == request.user.pk:
        return redirect(_back(error="You cannot disable the account you are signed in with."))

    if user.role == User.Role.ADMINISTRATOR and user.is_active:
        remaining = (
            User.objects.filter(role=User.Role.ADMINISTRATOR, is_active=True)
            .exclude(pk=user.pk)
            .count()
        )
        if remaining == 0:
            return redirect(
                _back(error="This is the last administrator. Promote someone else first.")
            )

    user.is_active = not user.is_active
    user.save(update_fields=["is_active"])

    name = user.get_full_name() or user.username
    if user.is_active:
        return redirect(_back(notice=f"{name} enabled."))
    return redirect(_back(notice=f"{name} disabled. Their history is kept."))
