from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Appointment, Doctor, Slot, book


class BookingTests(TestCase):
    def setUp(self):
        self.doctor = Doctor.objects.create(name="a", specialty="b")
        self.slot = Slot.objects.create(doctor=self.doctor, start=timezone.now() + timedelta(days=1))

    def test_no_double_booking(self):
        book(self.slot, "x", "09120000000", "video")
        with self.assertRaises(ValidationError):
            book(self.slot, "y", "09120000001", "text")

    def test_cancel_frees_slot(self):
        first = book(self.slot, "x", "09120000000", "video")
        first.cancelled = True
        first.save()
        book(self.slot, "y", "09120000001", "inperson")

    def test_bad_phone(self):
        with self.assertRaises(ValidationError):
            book(self.slot, "x", "123", "video")

    def test_past_slot(self):
        self.slot.start = timezone.now() - timedelta(hours=1)
        with self.assertRaises(ValidationError):
            book(self.slot, "x", "09120000000", "video")

    def test_rejects_slots_outside_public_booking_horizon(self):
        future_slot = Slot.objects.create(
            doctor=self.doctor,
            start=timezone.now() + timedelta(days=15),
        )
        with self.assertRaises(ValidationError):
            book(future_slot, "x", "09120000000", "video")

    def test_rejects_inactive_doctor(self):
        self.doctor.is_active = False
        self.doctor.save(update_fields=["is_active"])
        with self.assertRaises(ValidationError):
            book(self.slot, "x", "09120000000", "video")


class AppointmentManageSecurityTests(TestCase):
    def setUp(self):
        self.doctor = Doctor.objects.create(name="پزشک آزمایشی", specialty="عمومی")
        self.original_slot = Slot.objects.create(
            doctor=self.doctor,
            start=timezone.now() + timedelta(days=2),
        )
        self.appointment = book(self.original_slot, "بیمار آزمایشی", "09120000000", "inperson")
        self.client = Client(enforce_csrf_checks=False)

    def test_manage_page_is_not_cacheable_and_does_not_leak_token_as_referrer(self):
        response = self.client.get(reverse("appointment_manage", args=[self.appointment.manage_token]))
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(response["Referrer-Policy"], "no-referrer")

    def test_manage_page_only_offers_slots_inside_public_booking_window(self):
        allowed = Slot.objects.create(
            doctor=self.doctor,
            start=timezone.now() + timedelta(days=10),
        )
        too_far = Slot.objects.create(
            doctor=self.doctor,
            start=timezone.now() + timedelta(days=15),
        )
        response = self.client.get(reverse("appointment_manage", args=[self.appointment.manage_token]))
        self.assertContains(response, f'value="{allowed.id}"')
        self.assertNotContains(response, f'value="{too_far.id}"')

    def test_reschedule_rejects_slot_outside_public_booking_window(self):
        too_far = Slot.objects.create(
            doctor=self.doctor,
            start=timezone.now() + timedelta(days=15),
        )
        response = self.client.post(
            reverse("appointment_manage_action", args=[self.appointment.manage_token]),
            {"action": "reschedule", "slot": too_far.id},
        )
        self.assertEqual(response.status_code, 400)
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.slot_id, self.original_slot.id)

    def test_reschedule_rejects_inactive_doctor(self):
        target = Slot.objects.create(
            doctor=self.doctor,
            start=timezone.now() + timedelta(days=5),
        )
        self.doctor.is_active = False
        self.doctor.save(update_fields=["is_active"])
        response = self.client.post(
            reverse("appointment_manage_action", args=[self.appointment.manage_token]),
            {"action": "reschedule", "slot": target.id},
        )
        self.assertEqual(response.status_code, 400)
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.slot_id, self.original_slot.id)
