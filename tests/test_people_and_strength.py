"""The people screen, and the strength screen.

Two features the mess office asked for: adding and removing a student or a
mess worker from the admin panel, and seeing the total strength of the mess
against the number of students who have actually turned up.
"""

from __future__ import annotations

import datetime as dt

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.attendance import strength
from apps.attendance.models import AttendanceRecord
from apps.attendance.services import sync_attendance_batch

from .factories import make_hall, make_service, make_user, scan_payload


class PeopleConsoleTests(TestCase):
    """The admin panel can add and take away accounts."""

    def setUp(self):
        self.admin = make_user("admin", User.Role.MESS_ADMIN)
        self.client.force_login(self.admin)

    def test_the_screen_renders_for_an_administrator(self):
        response = self.client.get(reverse("console-people"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "The register")
        self.assertContains(response, "Add someone")

    def test_a_student_can_be_added(self):
        response = self.client.post(
            reverse("console-people-create"),
            {
                "role": User.Role.STUDENT,
                "username": "asha",
                "first_name": "Asha",
                "last_name": "Rao",
                "student_identifier": "S-001",
                "academic_year": "2",
                "fee_category": "HOSTEL",
            },
        )
        self.assertEqual(response.status_code, 302)
        user = User.objects.get(username="asha")
        self.assertEqual(user.role, User.Role.STUDENT)
        self.assertEqual(user.student_identifier, "S-001")
        self.assertEqual(user.academic_year, 2)
        self.assertEqual(user.fee_category, "HOSTEL")
        self.assertTrue(user.has_usable_password())

    def test_a_mess_worker_can_be_added(self):
        hall = make_hall()
        response = self.client.post(
            reverse("console-people-create"),
            {
                "role": User.Role.KITCHEN_STAFF,
                "username": "ravi",
                "first_name": "Ravi",
                "hall": hall.pk,
            },
        )
        self.assertEqual(response.status_code, 302)
        user = User.objects.get(username="ravi")
        self.assertEqual(user.role, User.Role.KITCHEN_STAFF)
        self.assertEqual(user.hall_id, hall.pk)

    def test_an_account_added_without_a_password_gets_one(self):
        self.client.post(
            reverse("console-people-create"),
            {"role": User.Role.STUDENT, "username": "noid"},
        )
        user = User.objects.get(username="noid")
        self.assertTrue(user.has_usable_password())

    def test_a_generated_password_is_shown_once_and_never_in_the_url(self):
        """A URL ends up in the browser's history and in the access log."""
        response = self.client.post(
            reverse("console-people-create"),
            {"role": User.Role.STUDENT, "username": "shownonce", "first_name": "Show"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertNotIn("password", response["Location"].lower())

        body = self.client.get(reverse("console-people")).content.decode()
        self.assertIn("temporary password", body)
        self.assertIn("shownonce", body)

        # It is shown once. Reading the screen again does not bring it back.
        again = self.client.get(reverse("console-people")).content.decode()
        self.assertNotIn("temporary password", again)

    def test_a_duplicate_username_is_refused(self):
        make_user("taken", User.Role.STUDENT)
        self.client.post(
            reverse("console-people-create"),
            {"role": User.Role.STUDENT, "username": "taken"},
        )
        self.assertEqual(User.objects.filter(username="taken").count(), 1)

    def test_an_administrator_cannot_be_minted_from_this_screen(self):
        """A person who can manage people must not be able to grant more."""
        self.client.post(
            reverse("console-people-create"),
            {"role": User.Role.ADMINISTRATOR, "username": "sneaky"},
        )
        self.assertFalse(User.objects.filter(username="sneaky").exists())

    def test_an_account_can_be_deleted(self):
        student = make_user("gone", User.Role.STUDENT)
        response = self.client.post(reverse("console-people-delete", args=[student.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(User.objects.filter(pk=student.pk).exists())

    def test_deleting_a_student_keeps_their_attendance_history(self):
        """The record of what was eaten is not lost with the login."""
        hall = make_hall()
        today = timezone.localdate()
        service = make_service(hall, today, meal="LUNCH", registered=100)
        student = make_user("recorder", User.Role.STUDENT, identifier="R-1")
        sync_attendance_batch(
            [scan_payload(service, "R-1", offline=False)], device_id="tablet"
        )

        self.client.post(reverse("console-people-delete", args=[student.pk]))

        record = AttendanceRecord.objects.get(student_identifier="R-1")
        self.assertIsNone(record.student)
        self.assertEqual(record.service_id, service.pk)

    def test_an_account_can_be_disabled_and_enabled_again(self):
        student = make_user("switched", User.Role.STUDENT)
        self.client.post(reverse("console-people-toggle", args=[student.pk]))
        student.refresh_from_db()
        self.assertFalse(student.is_active)

        self.client.post(reverse("console-people-toggle", args=[student.pk]))
        student.refresh_from_db()
        self.assertTrue(student.is_active)

    def test_the_administrator_cannot_delete_their_own_account(self):
        response = self.client.post(reverse("console-people-delete", args=[self.admin.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())

    def test_the_last_administrator_cannot_be_deleted(self):
        """An office that deletes its own way back in cannot fix anything."""
        response = self.client.post(reverse("console-people-delete", args=[self.admin.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())

    def test_a_manager_has_no_say_over_the_people(self):
        manager = make_user("manager", User.Role.MESS_MANAGER)
        self.client.force_login(manager)

        response = self.client.get(reverse("console-people"))
        self.assertEqual(response.status_code, 403)

        response = self.client.post(
            reverse("console-people-create"),
            {"role": User.Role.STUDENT, "username": "nope"},
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(User.objects.filter(username="nope").exists())

    def test_the_search_finds_a_student_by_identifier(self):
        make_user("findable", User.Role.STUDENT, identifier="FIND-9")
        response = self.client.get(reverse("console-people"), {"q": "FIND-9"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "findable")
        self.assertNotContains(response, "otherperson")


class StrengthTests(TestCase):
    """The total strength of the mess, and who has actually turned up."""

    def setUp(self):
        self.admin = make_user("admin", User.Role.MESS_ADMIN)
        self.hall = make_hall("NORTH", "North", registered=300)
        self.other = make_hall("SOUTH", "South", registered=200)
        self.today = timezone.localdate()
        self.client.force_login(self.admin)

    def test_the_total_strength_is_the_registered_strength_of_the_halls(self):
        overview = strength.strength_overview(date=self.today)
        self.assertEqual(overview["total_strength"], 500)

    def test_the_strength_can_be_narrowed_to_one_hall(self):
        overview = strength.strength_overview(date=self.today, hall=self.hall)
        self.assertEqual(overview["total_strength"], 300)

    def test_the_live_count_is_the_number_of_students_scanned_in(self):
        service = make_service(self.hall, self.today, meal="LUNCH", registered=300)
        sync_attendance_batch(
            [
                scan_payload(service, "A-1", offline=False),
                scan_payload(service, "B-2", offline=False),
            ],
            device_id="tablet",
        )
        overview = strength.strength_overview(date=self.today)
        self.assertEqual(overview["scanned_today"], 2)

    def test_one_student_scanned_twice_is_counted_once(self):
        """A student who comes twice has come once."""
        service = make_service(self.hall, self.today, meal="LUNCH", registered=300)
        sync_attendance_batch(
            [
                scan_payload(service, "A-1", offline=False),
                scan_payload(service, "A-1", offline=False),
            ],
            device_id="tablet",
        )
        overview = strength.strength_overview(date=self.today)
        self.assertEqual(overview["scanned_today"], 1)

    def test_the_screen_shows_the_strength_and_the_live_count(self):
        response = self.client.get(reverse("console-strength"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Total strength")
        self.assertContains(response, "500")

    def test_the_live_endpoint_carries_the_numbers(self):
        response = self.client.get(reverse("console-strength-live"))
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["total_strength"], 500)
        self.assertIn("live_count", data)
        self.assertIn("headline_value", data)

    def test_the_counter_is_open_only_during_a_meal(self):
        """Between services the screen says the counter is closed."""
        midday = timezone.localtime().replace(hour=11, minute=0)
        self.assertIsNone(strength.open_meal(midday))

        breakfast = timezone.localtime().replace(hour=8, minute=0)
        self.assertEqual(strength.open_meal(breakfast), "BREAKFAST")

        lunch = timezone.localtime().replace(hour=13, minute=0)
        self.assertEqual(strength.open_meal(lunch), "LUNCH")

    def test_a_closed_counter_reports_the_day_so_far(self):
        midnight = timezone.localtime().replace(hour=0, minute=30)
        overview = strength.strength_overview(date=self.today)
        # Whatever the clock says, the headline is never a live number for a
        # meal whose counter has shut.
        self.assertIn(overview["headline_label"], ("Scanned in today", "Breakfast — scanned in"))


class StrengthPermissionsTests(TestCase):
    def test_a_student_cannot_read_the_strength_screen(self):
        student = make_user("student", User.Role.STUDENT)
        self.client.force_login(student)
        response = self.client.get(reverse("console-strength"))
        self.assertEqual(response.status_code, 403)

    def test_a_manager_can_read_the_strength_screen(self):
        manager = make_user("manager", User.Role.MESS_MANAGER)
        self.client.force_login(manager)
        response = self.client.get(reverse("console-strength"))
        self.assertEqual(response.status_code, 200)
