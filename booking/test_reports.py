import csv
import io
from datetime import timedelta
from django.contrib.auth import get_user_model\nfrom django.contrib.auth.models import Permission\nfrom django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.utils import timezone
from .models import Appointment, Doctor, Slot


class AppointmentReportTests(TestCase):
    def setUp(self):
        doctor = Doctor.objects.create(name="Clinic Doctor", specialty="General")
        slot = Slot.objects.create(doctor=doctor, start=timezone.now() + timedelta(days=1))
        Appointment.objects.create(
            slot=slot, patient_name="=HYPERLINK(\"https://bad.invalid\")",
            phone="09120000000", visit_type="video",
        )

    def test_report_is_staff_only(self):
        self.assertEqual(self.client.get("/admin/reports/appointments.csv").status_code, 302)
        user = get_user_model().objects.create_user(username="staff", password="test-pass", is_staff=True)
        permission = Permission.objects.get(codename="view_appointment", content_type__app_label="booking")
        user.user_permissions.add(permission)
        self.client.force_login(user)
        response = self.client.get("/admin/reports/appointments.csv")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response["Content-Type"])
        rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
        self.assertEqual(rows[1][1], '\'=HYPERLINK("https://bad.invalid")')

    def test_report_rejects_invalid_date_range(self):
        user = get_user_model().objects.create_user(username="staff2", password="test-pass", is_staff=True)
        permission = Permission.objects.get(codename="view_appointment", content_type__app_label="booking")
        user.user_permissions.add(permission)
        self.client.force_login(user)
        response = self.client.get("/admin/reports/appointments.csv?from=2026-12-31&to=2026-01-01")
        self.assertEqual(response.status_code, 400)
