"""The password reset flow, end to end.

The reset flow is the one way a locked-out person gets back into their
account, so it is held to a strict standard: one message per outcome, no
leak about which addresses are registered, a mail that really goes out, and
old credentials that really stop working.
"""

from __future__ import annotations

import re
from unittest.mock import patch

from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import PasswordResetToken, User
from apps.accounts.registration import RegistrationCode

from .factories import make_user

NEW_PASSWORD = "brandnewpass1234"


def _link_from(html: str) -> str:
    """The reset link inside the mail that was sent."""
    match = re.search(r'href="(http[^"]+/accounts/password-reset/confirm/[^"]+)"', html)
    assert match, "no reset link in the mail"
    return match.group(1)


class PasswordResetFlowTests(TestCase):
    """The flow a locked-out person actually walks through."""

    def setUp(self):
        # The rate-limit counters live in the cache and would otherwise
        # carry over from one test to the next.
        cache.clear()
        self.client = Client()
        self.user = make_user("resetperson", User.Role.STUDENT, identifier="S900")
        self.user.set_password("oldpass1234")
        self.user.email = "resetperson@mess.example"
        self.user.save()

    # ------------------------------------------------------------------
    # The three outcomes, each on its own page
    # ------------------------------------------------------------------

    def test_the_link_sent_page_does_not_claim_the_password_was_changed(self):
        """The page that says "check your email" must not also say the
        password was changed. That was the bug on the screen."""
        with patch("apps.accounts.views.send_mail") as send_mail:
            response = self.client.post(
                reverse("password-reset-request"),
                {"email": "resetperson@mess.example"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "If an account matches")
        self.assertNotContains(response, "Your password was changed")
        self.assertNotContains(response, "signed in")
        self.assertTrue(send_mail.called)

    def test_the_changed_page_says_the_password_was_changed(self):
        token = PasswordResetToken.create_for_user(self.user)
        response = self.client.post(
            reverse("password-reset-complete", args=[token.token]),
            {"new_password": NEW_PASSWORD, "new_password_confirm": NEW_PASSWORD},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Your password was changed")
        self.assertNotContains(response, "If an account matches")
        self.assertContains(response, reverse("dashboard-home"))

    def test_an_invalid_link_offers_a_new_one(self):
        response = self.client.get(reverse("password-reset-confirm", args=["not-a-token"]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "invalid or has expired")
        self.assertContains(response, reverse("password-reset"))

    def test_the_forgotten_page_asks_for_the_address_when_none_is_given(self):
        response = self.client.post(reverse("password-reset-request"), {"email": ""})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Enter the email address")
        self.assertNotContains(response, "Too many requests")

    # ------------------------------------------------------------------
    # The mail
    # ------------------------------------------------------------------

    @override_settings(
        PASSWORD_RESET_FROM_EMAIL="reset@mess.example",
        DEFAULT_FROM_EMAIL="noreply@mess.example",
    )
    def test_the_mail_carries_the_reset_link_and_the_right_sender(self):
        with patch("apps.accounts.views.send_mail") as send_mail:
            self.client.post(
                reverse("password-reset-request"),
                {"email": "ResetPerson@Mess.Example"},
            )

        self.assertTrue(send_mail.called)
        args, kwargs = send_mail.call_args
        # The reset address is used, not the general one.
        self.assertEqual(args[2], "reset@mess.example")
        self.assertEqual(args[3], ["resetperson@mess.example"])
        link = _link_from(kwargs["html_message"])
        self.assertIn("/accounts/password-reset/confirm/", link)

    def test_the_link_in_the_mail_opens_the_form(self):
        with patch("apps.accounts.views.send_mail") as send_mail:
            self.client.post(
                reverse("password-reset-request"),
                {"email": "resetperson@mess.example"},
            )
        link = _link_from(send_mail.call_args.kwargs["html_message"])

        response = self.client.get(link)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Reset password")
        self.assertContains(response, "resetperson@mess.example")

    def test_a_broken_mail_server_does_not_break_the_page(self):
        with patch("apps.accounts.views.send_mail", side_effect=OSError("no mail server")):
            response = self.client.post(
                reverse("password-reset-request"),
                {"email": "resetperson@mess.example"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "If an account matches")
        # A token nobody was given is not a live token.
        self.assertEqual(
            PasswordResetToken.objects.filter(user=self.user, used_at__isnull=True).count(), 0
        )

    def test_a_username_can_be_used_instead_of_an_address(self):
        with patch("apps.accounts.views.send_mail") as send_mail:
            self.client.post(reverse("password-reset-request"), {"email": "resetperson"})

        self.assertTrue(send_mail.called)
        self.assertEqual(send_mail.call_args.args[3], ["resetperson@mess.example"])

    def test_an_address_with_no_account_says_the_same_thing(self):
        with patch("apps.accounts.views.send_mail") as send_mail:
            response = self.client.post(
                reverse("password-reset-request"),
                {"email": "nobody@mess.example"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "If an account matches")
        self.assertFalse(send_mail.called)

    def test_an_account_with_no_address_on_file_is_not_told_too_much(self):
        user = make_user("noaddress", User.Role.STUDENT, identifier="S901")
        with patch("apps.accounts.views.send_mail") as send_mail:
            response = self.client.post(
                reverse("password-reset-request"), {"email": "noaddress"}
            )

        self.assertContains(response, "If an account matches")
        self.assertFalse(send_mail.called)
        self.assertEqual(
            PasswordResetToken.objects.filter(user=user, used_at__isnull=True).count(), 0
        )

    # ------------------------------------------------------------------
    # The limits
    # ------------------------------------------------------------------

    @override_settings(PASSWORD_RESET_EMAIL_LIMIT=2, PASSWORD_RESET_IP_LIMIT=50)
    def test_too_much_mail_for_one_address_stops_but_says_nothing(self):
        sent = 0
        for _ in range(4):
            with patch("apps.accounts.views.send_mail") as send_mail:
                response = self.client.post(
                    reverse("password-reset-request"),
                    {"email": "resetperson@mess.example"},
                )
                if send_mail.called:
                    sent += 1
            # Every answer looks the same, whatever actually happened.
            self.assertContains(response, "If an account matches")
            self.assertNotContains(response, "Too many requests")

        # Two mails go out, and no more, however many times it is asked for.
        self.assertEqual(sent, 2)

    @override_settings(PASSWORD_RESET_IP_LIMIT=1)
    def test_too_many_requests_from_one_caller_are_refused(self):
        with patch("apps.accounts.views.send_mail"):
            first = self.client.post(
                reverse("password-reset-request"), {"email": "resetperson@mess.example"}
            )
            second = self.client.post(
                reverse("password-reset-request"), {"email": "resetperson@mess.example"}
            )

        self.assertContains(first, "If an account matches")
        self.assertContains(second, "Too many requests")

    # ------------------------------------------------------------------
    # The token
    # ------------------------------------------------------------------

    def test_only_the_newest_link_works(self):
        with patch("apps.accounts.views.send_mail") as send_mail:
            self.client.post(
                reverse("password-reset-request"),
                {"email": "resetperson@mess.example"},
            )
            first_link = _link_from(send_mail.call_args.kwargs["html_message"])

            self.client.post(
                reverse("password-reset-request"),
                {"email": "resetperson@mess.example"},
            )
            second_link = _link_from(send_mail.call_args.kwargs["html_message"])

        first_token = first_link.rstrip("/").split("/")[-1]
        second_token = second_link.rstrip("/").split("/")[-1]

        stale = self.client.get(reverse("password-reset-confirm", args=[first_token]))
        self.assertContains(stale, "invalid or has expired")

        live = self.client.get(reverse("password-reset-confirm", args=[second_token]))
        self.assertContains(live, "Reset password")

    def test_the_reset_signs_the_person_in(self):
        token = PasswordResetToken.create_for_user(self.user)
        self.client.post(
            reverse("password-reset-complete", args=[token.token]),
            {"new_password": NEW_PASSWORD, "new_password_confirm": NEW_PASSWORD},
        )

        dashboard = self.client.get(reverse("dashboard-student"))

        self.assertEqual(dashboard.status_code, 200)
        self.assertTrue(dashboard.context["user"].is_authenticated)

    def test_the_old_refresh_token_stops_working(self):
        """A refresh token taken before the reset must not work after it."""
        refresh = RefreshToken.for_user(self.user)

        token = PasswordResetToken.create_for_user(self.user)
        self.client.post(
            reverse("password-reset-complete", args=[token.token]),
            {"new_password": NEW_PASSWORD, "new_password_confirm": NEW_PASSWORD},
        )

        response = self.client.post(
            reverse("auth-token-refresh"), {"refresh": str(refresh)}
        )

        self.assertEqual(response.status_code, 401)

    def test_the_other_browser_sessions_end(self):
        """A password change signs the other devices out."""
        other = Client()
        self.assertTrue(other.login(username="resetperson", password="oldpass1234"))

        token = PasswordResetToken.create_for_user(self.user)
        self.client.post(
            reverse("password-reset-complete", args=[token.token]),
            {"new_password": NEW_PASSWORD, "new_password_confirm": NEW_PASSWORD},
        )

        response = other.get(reverse("dashboard-student"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])

    def test_the_new_password_works_and_the_old_one_does_not(self):
        token = PasswordResetToken.create_for_user(self.user)
        self.client.post(
            reverse("password-reset-complete", args=[token.token]),
            {"new_password": NEW_PASSWORD, "new_password_confirm": NEW_PASSWORD},
        )

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(NEW_PASSWORD))
        self.assertFalse(self.user.check_password("oldpass1234"))

    def test_a_weak_password_is_refused_and_the_link_stays_open(self):
        token = PasswordResetToken.create_for_user(self.user)
        response = self.client.post(
            reverse("password-reset-complete", args=[token.token]),
            {"new_password": "weak", "new_password_confirm": "weak"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "characters")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("oldpass1234"))
        self.assertIsNone(token.__class__.objects.get(pk=token.pk).used_at)


class RegistrationEmailTests(TestCase):
    """An account has to carry an address, or a reset can never reach it."""

    def setUp(self):
        cache.clear()
        self.client = Client()

    def test_the_code_carries_the_address_into_the_account(self):
        code = RegistrationCode.issue(
            User.Role.STUDENT, full_name="Asha Rao", email="asha@mess.example"
        )

        response = self.client.post(
            reverse("register-submit"),
            {
                "code": code.code,
                "username": "asha",
                "password": "asha-pass-1234",
                "password_confirm": "asha-pass-1234",
            },
        )

        self.assertEqual(response.status_code, 200)
        user = User.objects.get(username="asha")
        self.assertEqual(user.email, "asha@mess.example")

    def test_the_person_can_give_the_address_when_registering(self):
        code = RegistrationCode.issue(User.Role.STUDENT, full_name="Asha Rao")

        response = self.client.post(
            reverse("register-submit"),
            {
                "code": code.code,
                "username": "asha",
                "email": "asha@mess.example",
                "password": "asha-pass-1234",
                "password_confirm": "asha-pass-1234",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.get(username="asha").email, "asha@mess.example")

    def test_an_address_already_in_use_is_refused(self):
        someone = make_user("someone", User.Role.STUDENT, identifier="S910")
        someone.email = "taken@mess.example"
        someone.save()
        code = RegistrationCode.issue(User.Role.STUDENT, full_name="Asha Rao")

        response = self.client.post(
            reverse("register-submit"),
            {
                "code": code.code,
                "username": "asha",
                "email": "TAKEN@mess.example",
                "password": "asha-pass-1234",
                "password_confirm": "asha-pass-1234",
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.filter(username="asha").exists())

    def test_an_address_that_does_not_look_right_is_refused(self):
        code = RegistrationCode.issue(User.Role.STUDENT, full_name="Asha Rao")

        response = self.client.post(
            reverse("register-submit"),
            {
                "code": code.code,
                "username": "asha",
                "email": "not-an-address",
                "password": "asha-pass-1234",
                "password_confirm": "asha-pass-1234",
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.filter(username="asha").exists())

    def test_a_new_account_can_be_reset_right_away(self):
        code = RegistrationCode.issue(
            User.Role.STUDENT, full_name="Asha Rao", email="asha@mess.example"
        )
        self.client.post(
            reverse("register-submit"),
            {
                "code": code.code,
                "username": "asha",
                "password": "asha-pass-1234",
                "password_confirm": "asha-pass-1234",
            },
        )

        with patch("apps.accounts.views.send_mail") as send_mail:
            self.client.post(
                reverse("password-reset-request"), {"email": "asha@mess.example"}
            )

        self.assertTrue(send_mail.called)
        self.assertEqual(send_mail.call_args.args[3], ["asha@mess.example"])
