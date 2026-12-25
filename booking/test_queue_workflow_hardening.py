from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.utils import timezone

from .models import Appointment, Doctor, Slot
from .product_models import ClinicVisit


class ReceptionQueueHardeningTests(TestCase):
    def test_cancelled_appointments_are_not_shown_in_reception_queue(self):
        doctor = Doctor.objects.create(name="پزشک صف", specialty="عمومی")
        slot = Slot.objects.create(doctor=doctor, start=timezone.now() + timedelta(minutes=30))
        appointment = Appointment.objects.create(
            slot=slot,
            patient_name="بیمار لغوشده محرمانه",
            phone="09123334444",
            visit_type="inperson",
            cancelled=True,
        )
        ClinicVisit.objects.create(appointment=appointment, status="scheduled")

        receptionist = get_user_model().objects.create_user(
            username="queue-reception",
            password="Strong-test-password-2026!",
        )
        group, _ = Group.objects.get_or_create(name="Clinic Reception")
        receptionist.groups.add(group)
        self.client.force_login(receptionist)

        response = self.client.get("/staff/queue/")
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "بیمار لغوشده محرمانه")
