"""Sign in and registration.

Registration is by code. The mess office issues a code to the person who
will use the account, and the code carries the role. That keeps a student
from registering themselves as an administrator, and it means the platform
knows who vouched for an account before it was created.
"""

from __future__ import annotations

import datetime as dt
import logging

from django.conf import settings
from django.contrib.auth import login, password_validation, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from apps.accounts.models import User, PasswordResetToken
from apps.accounts.permissions import has_capability
from apps.accounts.registration import RegistrationCode
from apps.accounts.security import revoke_refresh_tokens

logger = logging.getLogger(__name__)


@login_required
@require_GET
def registration_console(request):
    """Issue and revoke registration codes.

    Only the roles that manage people may issue them. The rule is the
    ``MANAGE_USERS`` capability, so the console, the navigation and the
    API all read the same table.
    """
    if not has_capability(request.user, "MANAGE_USERS"):
        return JsonResponse({"detail": "Not permitted"}, status=403)

    from apps.catalog.models import DiningHall

    codes = RegistrationCode.objects.select_related("hall", "redeemed_by", "issued_by").order_by(
        "-created_at"
    )[:100]

    context = {
        "codes": codes,
        "roles": User.Role.choices,
        "halls": DiningHall.objects.all().order_by("name"),
        "open_count": sum(1 for c in codes if c.is_usable),
        "today": dt.date.today(),
        "figures": [
            {
                "label": "Codes issued",
                "value": len(codes),
                "note": "The 100 most recent",
            },
            {
                "label": "Still open",
                "value": sum(1 for c in codes if c.is_usable),
                "note": "Not yet redeemed, not expired",
            },
            {
                "label": "Redeemed",
                "value": sum(1 for c in codes if c.status == RegistrationCode.Status.REDEEMED),
                "note": "Each one created exactly one account",
            },
            {
                "label": "Revoked",
                "value": sum(1 for c in codes if c.status == RegistrationCode.Status.REVOKED),
                "note": "Withdrawn before use",
            },
        ],
    }
    return render(request, "console/registration_codes.html", context)


@login_required
@require_POST
def registration_code_issue(request):
    """Issue a code."""
    if not has_capability(request.user, "MANAGE_USERS"):
        return JsonResponse({"detail": "Not permitted"}, status=403)

    role = request.POST.get("role") or ""
    hall_id = request.POST.get("hall") or None
    full_name = (request.POST.get("full_name") or "").strip()
    student_identifier = (request.POST.get("student_identifier") or "").strip()
    email = (request.POST.get("email") or "").strip()
    notes = (request.POST.get("notes") or "").strip()

    try:
        code = RegistrationCode.issue(
            role,
            hall_id=hall_id,
            full_name=full_name,
            student_identifier=student_identifier,
            email=email,
            notes=notes,
            issued_by=request.user,
        )
    except ValueError:
        return JsonResponse({"detail": "That role cannot be granted"}, status=400)

    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"ok": True, "code": code.code, "id": code.id})
    return redirect("registration-console")


@login_required
@require_POST
def registration_code_revoke(request, code_id: int):
    """Revoke a code that has not been used."""
    if not has_capability(request.user, "MANAGE_USERS"):
        return JsonResponse({"detail": "Not permitted"}, status=403)

    code = RegistrationCode.objects.get(pk=code_id)
    if code.status != RegistrationCode.Status.OPEN:
        return JsonResponse({"detail": "That code is not open"}, status=400)

    code.status = RegistrationCode.Status.REVOKED
    code.save(update_fields=["status", "updated_at"])
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"ok": True})
    return redirect("registration-console")


@require_GET
def register(request):
    """The registration screen."""
    if request.user.is_authenticated:
        return redirect("dashboard-home")

    context = {
        "role_labels": dict(User.Role.choices),
        "today": dt.date.today(),
    }
    return render(request, "registration/register.html", context)


@require_POST
def register_submit(request):
    """Redeem a registration code and create the account."""
    code_text = (request.POST.get("code") or "").strip().upper()
    username = (request.POST.get("username") or "").strip()
    password = request.POST.get("password") or ""
    confirm = request.POST.get("password_confirm") or ""
    email = (request.POST.get("email") or "").strip()

    if not code_text:
        return JsonResponse({"detail": "Enter the code from the mess office", "field": "code"}, status=400)
    if not username:
        return JsonResponse({"detail": "Choose a username", "field": "username"}, status=400)
    if len(password) < 8:
        return JsonResponse({"detail": "Use at least 8 characters", "field": "password"}, status=400)
    if password != confirm:
        return JsonResponse({"detail": "The two passwords do not match", "field": "password_confirm"}, status=400)
    if User.objects.filter(username__iexact=username).exists():
        return JsonResponse({"detail": "That username is taken", "field": "username"}, status=400)

    try:
        code = RegistrationCode.objects.get(code=code_text)
    except RegistrationCode.DoesNotExist:
        return JsonResponse({"detail": "That code was not recognised", "field": "code"}, status=400)

    if not code.is_usable:
        if code.status == RegistrationCode.Status.REDEEMED:
            return JsonResponse({"detail": "That code has already been used", "field": "code"}, status=400)
        if code.status == RegistrationCode.Status.REVOKED:
            return JsonResponse({"detail": "That code was revoked", "field": "code"}, status=400)
        return JsonResponse({"detail": "That code has expired", "field": "code"}, status=400)

    # The address on the account is what a reset link is sent to, so it is
    # kept to one account: two accounts on one address would mean a reset
    # link reaching the wrong person.
    account_email = email or (code.email or "")
    if account_email:
        account_email = account_email.strip()
        try:
            validate_email(account_email)
        except ValidationError:
            return JsonResponse(
                {"detail": "That email address does not look right", "field": "email"},
                status=400,
            )
        if User.objects.filter(email__iexact=account_email).exists():
            return JsonResponse(
                {"detail": "That email is already in use", "field": "email"}, status=400
            )

    name_parts = (code.full_name or "").strip().split(None, 1)
    first_name = name_parts[0] if name_parts else ""
    last_name = name_parts[1] if len(name_parts) > 1 else ""

    user = User.objects.create_user(
        username=username,
        password=password,
        email=account_email,
        first_name=first_name,
        last_name=last_name,
        role=code.role,
        hall=code.hall,
        student_identifier=code.student_identifier or None,
    )
    code.redeem(user)

    login(request, user)
    return JsonResponse({"ok": True, "redirect": "/dashboard/"})


@login_required
@require_GET
def profile_page(request):
    """The user-friendly profile page integrated into the interface."""
    return render(request, "accounts/profile.html")


# ---------------------------------------------------------------------------
# Password reset
# ---------------------------------------------------------------------------

#: The three outcomes of the reset flow. Each one is rendered on its own, so
#: the screen never says one thing while showing another.
RESET_SENT = "sent"
RESET_CHANGED = "changed"
RESET_INVALID = "invalid"


def _rate_limit_hit(key: str, limit: int, window: int) -> bool:
    """Count one use of ``key`` and say whether it has gone over ``limit``.

    The count is kept in the cache and incremented atomically, so two
    requests arriving together cannot both read the same number and slip
    past the limit. The window is set when the counter is created, which
    makes it a fixed window measured from the first attempt.
    """
    if limit <= 0:
        return True
    try:
        # ``add`` only writes when the counter is not there yet, and the
        # increment is what counts the attempt, so the first use of the key
        # counts as one and not as two.
        cache.add(key, 0, window)
        count = cache.incr(key)
    except ValueError:
        # The counter expired between the add and the increment.
        cache.set(key, 1, window)
        count = 1
    return count > limit


def _find_account(identifier: str):
    """The account behind an email address or a username, if there is one.

    The email is looked for first and the username second, because a
    username is allowed to contain an ``@`` and so the two cannot be told
    apart by looking at the text.
    """
    if "@" in identifier:
        user = User.objects.filter(email__iexact=identifier).order_by("id").first()
        if user is not None:
            return user
    return User.objects.filter(username__iexact=identifier).order_by("id").first()


def _send_reset_link(request, user) -> bool:
    """Mail a fresh reset link to ``user``.

    Returns True when the mail went out. It never raises: a broken mail
    server must not turn the request into a server error, and the person
    asking for a reset must not be able to tell that the mail failed.
    """
    email = (user.email or "").strip()
    if not email:
        logger.warning(
            "A password reset was asked for on %s, which has no email address on file.",
            user.username,
        )
        return False

    # The limit on how much mail one address may ask for. Going over it is
    # not reported: the page still says the same thing it says for
    # everybody, because saying otherwise would tell a stranger that the
    # address is registered here.
    if _rate_limit_hit(
        f"pwreset:send:{email.lower()}",
        settings.PASSWORD_RESET_EMAIL_LIMIT,
        settings.PASSWORD_RESET_RATE_WINDOW,
    ):
        logger.warning("No reset mail was sent to %s: too many requests.", email)
        return False

    # The newest token is made first; the older ones are spent only once the
    # mail is away, so a failed mail does not take away a link that was
    # already working.
    reset = PasswordResetToken.create_for_user(user)

    link = request.build_absolute_uri(
        reverse("password-reset-confirm", args=[reset.token])
    )
    context = {
        "user": user,
        "link": link,
        "timeout_minutes": settings.PASSWORD_RESET_TIMEOUT // 60,
    }
    subject = render_to_string(
        "accounts/email/password_reset_subject.txt", context
    ).strip()
    body = render_to_string("accounts/email/password_reset_body.txt", context)
    html_body = render_to_string("accounts/email/password_reset_body.html", context)

    try:
        sent = send_mail(
            subject,
            body,
            settings.PASSWORD_RESET_FROM_EMAIL or settings.DEFAULT_FROM_EMAIL,
            [email],
            html_message=html_body,
            fail_silently=False,
        )
    except Exception:
        logger.exception("The reset mail to %s could not be sent.", email)
        # A token nobody was given is not a live token.
        reset.delete()
        return False

    if not sent:
        logger.error("The reset mail to %s was accepted but not sent.", email)
        reset.delete()
        return False

    # Only the newest link works; the older unredeemed tokens are spent.
    PasswordResetToken.objects.filter(user=user, used_at__isnull=True).exclude(
        pk=reset.pk
    ).delete()

    return True


@require_GET
def password_reset_forgot(request):
    """The forgot-password screen."""
    if request.user.is_authenticated:
        return redirect("dashboard-home")
    return render(request, "accounts/password_reset_forgot.html")


@require_POST
def password_reset_request(request):
    """Accept an email address or a username and, if it matches an account,
    send a reset link.

    Whether the address is registered is never confirmed or denied. Every
    outcome that is not a mistake on the reader's part ends on the same
    "check your email" page.
    """
    identifier = (request.POST.get("email") or "").strip()

    if not identifier:
        return render(
            request,
            "accounts/password_reset_forgot.html",
            {"error": "Enter the email address on your account.", "email": ""},
        )

    ip = request.META.get("REMOTE_ADDR", "unknown")
    if _rate_limit_hit(
        f"pwreset:ip:{ip}",
        settings.PASSWORD_RESET_IP_LIMIT,
        settings.PASSWORD_RESET_RATE_WINDOW,
    ):
        return render(
            request,
            "accounts/password_reset_forgot.html",
            {
                "notice": "Too many requests. Try again later.",
                "email": identifier,
            },
        )

    user = _find_account(identifier)
    if user is not None:
        _send_reset_link(request, user)

    return render(
        request,
        "accounts/password_reset_done.html",
        {
            "state": RESET_SENT,
            "timeout_minutes": settings.PASSWORD_RESET_TIMEOUT // 60,
        },
    )


@require_GET
def password_reset_confirm(request, token: str):
    """Show the reset-password form for a valid, unused, unexpired token."""
    reset = PasswordResetToken.objects.select_related("user").filter(token=token).first()

    if reset is None or reset.used_at is not None or reset.is_expired:
        return render(request, "accounts/password_reset_done.html", {"state": RESET_INVALID})

    return render(
        request,
        "accounts/password_reset_confirm.html",
        {
            "token": token,
            "email": reset.user.email,
            "timeout_minutes": settings.PASSWORD_RESET_TIMEOUT // 60,
        },
    )


@require_POST
def password_reset_complete(request, token: str):
    """Validate the token and set a new password, then invalidate the token."""
    reset = PasswordResetToken.objects.select_related("user").filter(token=token).first()

    if reset is None or reset.used_at is not None or reset.is_expired:
        return render(request, "accounts/password_reset_done.html", {"state": RESET_INVALID})

    new_password = request.POST.get("new_password") or ""
    confirm = request.POST.get("new_password_confirm") or ""
    user = reset.user

    errors = []
    if not new_password:
        errors.append("Choose a new password.")
    else:
        try:
            password_validation.validate_password(new_password, user=user)
        except ValidationError as exc:
            errors.extend(exc.messages)
    if new_password != confirm:
        errors.append("The two passwords do not match.")
    if new_password and user.check_password(new_password):
        errors.append("The new password must differ from the current one.")
    if errors:
        return render(
            request,
            "accounts/password_reset_confirm.html",
            {
                "token": token,
                "email": user.email,
                "errors": errors,
                "timeout_minutes": settings.PASSWORD_RESET_TIMEOUT // 60,
            },
        )

    user.set_password(new_password)
    user.save(update_fields=["password"])
    reset.used_at = timezone.now()
    reset.save(update_fields=["used_at"])

    # Any other outstanding tokens for this user are spent too.
    PasswordResetToken.objects.filter(user=user, used_at__isnull=True).exclude(
        pk=reset.pk
    ).delete()

    # The API's refresh tokens are revoked as well, so a token taken before
    # the reset cannot be used afterwards.
    revoke_refresh_tokens(user)

    # The browser sessions on the other devices end by themselves: a
    # session carries a hash of the password it was opened with, and that
    # hash no longer matches the new one.
    login(request, user)
    update_session_auth_hash(request, user)

    return render(request, "accounts/password_reset_done.html", {"state": RESET_CHANGED})

