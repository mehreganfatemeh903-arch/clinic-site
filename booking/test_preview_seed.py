import os
from unittest.mock import patch

from django.core.management import call_command, CommandError
from django.test import SimpleTestCase, TestCase, override_settings

from booking.models import Appointment, Doctor, DoctorSchedule, Slot


class PreviewSeedCommandTests(TestCase):
    @override_settings(DEBUG=True, PAYMENT_TEST_MODE=True)
    @patch.dict(os.environ, {"CLINIC_DEMO_MODE": "1"})
    def test_seed_is_repeatable_and_creates_only_fictional_availability(self):
        call_command("seed_preview_data", days=14)
        first_doctor_count = Doctor.objects.count()
        first_schedule_count = DoctorSchedule.objects.count()
        first_slot_count = Slot.objects.count()

        call_command("seed_preview_data", days=14)

        self.assertEqual(first_doctor_count, 2)
        self.assertEqual(Doctor.objects.count(), first_doctor_count)
        self.assertEqual(DoctorSchedule.objects.count(), first_schedule_count)
        self.assertEqual(Slot.objects.count(), first_slot_count)
        self.assertEqual(Appointment.objects.count(), 0)
        self.assertTrue(all("نمونه" in name for name in Doctor.objects.values_list("name", flat=True)))

    @override_settings(DEBUG=False, PAYMENT_TEST_MODE=True)
    @patch.dict(os.environ, {"CLINIC_DEMO_MODE": "1"})
    def test_refuses_when_debug_is_disabled(self):
        with self.assertRaises(CommandError):
            call_command("seed_preview_data")

    @override_settings(DEBUG=True, PAYMENT_TEST_MODE=False)
    @patch.dict(os.environ, {"CLINIC_DEMO_MODE": "1"})
    def test_refuses_when_mock_payments_are_disabled(self):
        with self.assertRaises(CommandError):
            call_command("seed_preview_data")

    @override_settings(DEBUG=True, PAYMENT_TEST_MODE=True)
    @patch.dict(os.environ, {"CLINIC_DEMO_MODE": "0"})
    def test_requires_explicit_demo_mode_opt_in(self):
        with self.assertRaises(CommandError):
            call_command("seed_preview_data")
