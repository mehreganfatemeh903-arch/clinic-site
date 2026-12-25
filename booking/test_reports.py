import csv
import io
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import TestCase
from django.utils import timezone

from .models import Appointment, Doctor, Slot


class AppointmentReportTests(TestCase):
    def setUp(self):
        doctor = Doctor.objects.create(name="Clinic Doctor", specialty="General")
        slot = Slot.objects.create(doctor=doctor, start=timezone.now() + timedelta(days=1))
        Appointment.objects.create(
            slot=slot,
            patient_name='=HYPERLINK("https://bad.invalid")',
            phone="09120000000",
            visit_type="video",
        )

    def make_report_user(self, username):
        user = get_user_model().objects.create_user(
            username=username, password="test-pass", is_staff=True
        )
        permission = Permission.objects.get(
            codename="view_appointment", content_type__app_label="booking"
        )
        user.user_permissions.add(permission)
        reception, _ = Group.objects.get_or_create(name="Clinic Reception")
        user.groups.add(reception)
        self.client.force_login(user)
        return user

    def test_report_is_staff_and_permission_protected_and_sanitized(self):
        self.assertEqual(self.client.get("/reports/appointments.csv").status_code, 302)
        staff_without_permission = get_user_model().objects.create_user(
            username="staff-no-permission", password="test-pass", is_staff=True
        )
        self.client.force_login(staff_without_permission)
        self.assertEqual(self.client.get("/reports/appointments.csv").status_code, 403)

        self.make_report_user("staff-authorized")
        response = self.client.get("/reports/appointments.csv")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response["Content-Type"])
        rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
        self.assertEqual(rows[1][1], '\'=HYPERLINK("https://bad.invalid")')

    def test_report_rejects_invalid_date_range(self):
        self.make_report_user("staff-date-filter")
        response = self.client.get(
            "/reports/appointments.csv?from=2026-12-31&to=2026-01-01"
        )
        self.assertEqual(response.status_code, 400)

    def test_doctor_role_cannot_export_other_patients_even_with_model_permission(self):
        doctor = Doctor.objects.get(name="Clinic Doctor")
        user = get_user_model().objects.create_user(
            username="doctor-export", password="test-pass", is_staff=True
        )
        group, _ = Group.objects.get_or_create(name="Clinic Doctor")
        permission = Permission.objects.get(
            codename="view_appointment", content_type__app_label="booking"
        )
        user.groups.add(group)
        user.user_permissions.add(permission)
        doctor.user = user
        doctor.save(update_fields=["user"])
        self.client.force_login(user)
        self.assertEqual(self.client.get("/reports/appointments.csv").status_code, 403)
