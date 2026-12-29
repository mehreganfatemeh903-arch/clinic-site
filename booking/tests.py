from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Appointment, Doctor, DoctorSchedule, DoctorTimeOff, Slot, book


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
        self.slot.save(update_fields=["start"])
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

    def test_configured_weekly_schedule_blocks_days_without_an_active_rule(self):
        local_start = timezone.localtime(timezone.now() + timedelta(days=5)).replace(
            hour=10, minute=0, second=0, microsecond=0
        )
        Slot.objects.filter(pk=self.slot.pk).delete()
        slot = Slot.objects.create(doctor=self.doctor, start=local_start)
        DoctorSchedule.objects.create(
            doctor=self.doctor,
            weekday=(local_start.weekday() + 1) % 7,
            start_time=local_start.replace(hour=9, minute=0).time(),
            end_time=local_start.replace(hour=12, minute=0).time(),
            slot_minutes=30,
        )
        with self.assertRaises(ValidationError):
            book(slot, "x", "09120000000", "video")

    def test_slot_must_fit_completely_inside_weekly_schedule(self):
        local_start = timezone.localtime(timezone.now() + timedelta(days=5)).replace(
            hour=11, minute=45, second=0, microsecond=0
        )
        slot = Slot.objects.create(doctor=self.doctor, start=local_start)
        DoctorSchedule.objects.create(
            doctor=self.doctor,
            weekday=local_start.weekday(),
            start_time=local_start.replace(hour=9, minute=0).time(),
            end_time=local_start.replace(hour=12, minute=0).time(),
            slot_minutes=30,
        )
        with self.assertRaises(ValidationError):
            book(slot, "x", "09120000000", "video")

    def test_slot_must_align_with_configured_schedule_interval(self):
        local_start = timezone.localtime(timezone.now() + timedelta(days=5)).replace(
            hour=9, minute=15, second=0, microsecond=0
        )
        slot = Slot.objects.create(doctor=self.doctor, start=local_start)
        DoctorSchedule.objects.create(
            doctor=self.doctor,
            weekday=local_start.weekday(),
            start_time=local_start.replace(hour=9, minute=0).time(),
            end_time=local_start.replace(hour=12, minute=0).time(),
            slot_minutes=30,
        )
        with self.assertRaises(ValidationError):
            book(slot, "x", "09120000000", "video")

    def test_model_rejects_overlapping_active_schedule_for_admin_forms(self):
        local_day = timezone.localtime(timezone.now() + timedelta(days=5))
        DoctorSchedule.objects.create(
            doctor=self.doctor,
            weekday=local_day.weekday(),
            start_time=local_day.replace(hour=9, minute=0).time(),
            end_time=local_day.replace(hour=11, minute=0).time(),
            slot_minutes=30,
        )
        overlapping = DoctorSchedule(
            doctor=self.doctor,
            weekday=local_day.weekday(),
            start_time=local_day.replace(hour=10, minute=0).time(),
            end_time=local_day.replace(hour=12, minute=0).time(),
            slot_minutes=30,
        )
        with self.assertRaises(ValidationError):
            overlapping.full_clean()

    def test_partial_time_off_overlap_blocks_legacy_thirty_minute_slot(self):
        local_start = timezone.localtime(timezone.now() + timedelta(days=5)).replace(
            hour=9, minute=0, second=0, microsecond=0
        )
        slot = Slot.objects.create(doctor=self.doctor, start=local_start)
        DoctorTimeOff.objects.create(
            doctor=self.doctor,
            start=local_start + timedelta(minutes=15),
            end=local_start + timedelta(minutes=45),
            reason="partial overlap",
        )
        with self.assertRaises(ValidationError):
            book(slot, "x", "09120000000", "video")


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



class PublicDoctorDetailTests(TestCase):
    def setUp(self):
        self.doctor = Doctor.objects.create(name="پزشک صفحه عمومی", specialty="پزشکی عمومی")
        self.url = reverse("doctor_detail", args=[self.doctor.pk])

    def test_active_doctor_has_public_profile_and_booking_deep_link(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.doctor.name)
        self.assertContains(response, self.doctor.specialty)
        self.assertContains(response, f"/?doctor={self.doctor.pk}#book")

    def test_profile_lists_only_slots_that_pass_public_booking_rules(self):
        from .models import DoctorSchedule
        from datetime import time

        local_day = timezone.localtime(timezone.now() + timedelta(days=4))
        valid_start = local_day.replace(hour=9, minute=0, second=0, microsecond=0)
        outside_schedule = local_day.replace(hour=10, minute=0, second=0, microsecond=0)
        valid_slot = Slot.objects.create(doctor=self.doctor, start=valid_start)
        Slot.objects.create(doctor=self.doctor, start=outside_schedule)
        DoctorSchedule.objects.create(
            doctor=self.doctor,
            weekday=valid_start.weekday(),
            start_time=time(9, 0),
            end_time=time(9, 30),
            slot_minutes=30,
        )
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, valid_start.strftime("%H:%M"))
        self.assertNotContains(response, outside_schedule.strftime("%H:%M"))

    def test_profile_hides_slots_overlapping_doctor_time_off(self):
        from .models import DoctorTimeOff

        local_start = timezone.localtime(timezone.now() + timedelta(days=5)).replace(
            hour=11, minute=0, second=0, microsecond=0
        )
        Slot.objects.create(doctor=self.doctor, start=local_start)
        DoctorTimeOff.objects.create(
            doctor=self.doctor,
            start=local_start + timedelta(minutes=10),
            end=local_start + timedelta(minutes=40),
            reason="مرخصی ثبت‌شده",
        )
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, local_start.strftime("%H:%M"))

    def test_inactive_or_missing_doctor_profile_is_not_public(self):
        self.doctor.is_active = False
        self.doctor.save(update_fields=["is_active"])
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.client.get(reverse("doctor_detail", args=[999999])).status_code, 404)
