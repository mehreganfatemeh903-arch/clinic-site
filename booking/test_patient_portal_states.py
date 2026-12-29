from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Appointment, Doctor, Slot
from .product_models import ClinicVisit, NotificationOutbox, PatientProfile


class PatientPortalVisitStateTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="portal-status-patient",
            password="Strong-test-password-2026!",
        )
        PatientProfile.objects.create(user=self.user, phone="09127770000", phone_verified_at=timezone.now())
        self.doctor = Doctor.objects.create(name="پزشک وضعیت مراجعه", specialty="عمومی")

    def test_patient_portal_distinguishes_completed_and_cancelled_visits(self):
        completed_slot = Slot.objects.create(
            doctor=self.doctor,
            start=timezone.now() - timedelta(days=2),
        )
        completed = Appointment.objects.create(
            slot=completed_slot,
            patient_name="بیمار تکمیل‌شده",
            phone="09127770000",
            visit_type="inperson",
        )
        ClinicVisit.objects.create(appointment=completed, status="completed")

        cancelled_slot = Slot.objects.create(
            doctor=self.doctor,
            start=timezone.now() + timedelta(days=1),
        )
        cancelled = Appointment.objects.create(
            slot=cancelled_slot,
            patient_name="بیمار مراجعه لغوشده",
            phone="09127770000",
            visit_type="inperson",
        )
        ClinicVisit.objects.create(appointment=cancelled, status="cancelled")

        self.client.force_login(self.user)
        response = self.client.get(reverse("patient_portal"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "ویزیت انجام‌شده")
        self.assertContains(response, "مراجعه لغوشده")
        self.assertNotContains(response, reverse("appointment_manage", args=[completed.manage_token]))
        self.assertNotContains(response, reverse("appointment_manage", args=[cancelled.manage_token]))

    def test_reception_visit_cancellation_sends_accurate_notification_without_cancelling_appointment(self):
        slot = Slot.objects.create(
            doctor=self.doctor,
            start=timezone.now() + timedelta(minutes=30),
        )
        appointment = Appointment.objects.create(
            slot=slot,
            patient_name="بیمار صف پذیرش",
            phone="09127770000",
            visit_type="inperson",
        )
        visit = ClinicVisit.objects.create(appointment=appointment, status="waiting")

        receptionist = get_user_model().objects.create_user(
            username="portal-status-reception",
            password="Strong-test-password-2026!",
        )
        group, _ = Group.objects.get_or_create(name="Clinic Reception")
        receptionist.groups.add(group)
        self.client.force_login(receptionist)

        response = self.client.post(reverse("reception_queue"), {
            "action": "cancel",
            "visit": visit.pk,
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(NotificationOutbox.objects.filter(
            recipient=appointment.phone,
            body__contains="مراجعه امروز شما در مرکز لغو شد",
        ).exists())
        appointment.refresh_from_db()
        self.assertFalse(appointment.cancelled)
        visit.refresh_from_db()
        self.assertEqual(visit.status, "cancelled")
