from datetime import datetime, timedelta, time
from django.test import TestCase, override_settings
from django.utils import timezone
from .models import Appointment, AuditEvent, Doctor, DoctorSchedule, DoctorTimeOff, Payment, Slot


@override_settings(PAYMENT_TEST_MODE=True, PAYMENT_DEPOSIT_AMOUNT=150000, PAYMENT_FULL_AMOUNT=500000)
class PatientSelfServiceTests(TestCase):
    def setUp(self):
        self.doctor = Doctor.objects.create(name="Doctor", specialty="General")
        self.slot = Slot.objects.create(doctor=self.doctor, start=timezone.now() + timedelta(days=2))
        self.appointment = Appointment.objects.create(
            slot=self.slot, patient_name="Patient", phone="09120000000", visit_type="video"
        )

    def test_manage_page_requires_unpredictable_token(self):
        response = self.client.get(f"/appointment/manage/{self.appointment.manage_token}/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/appointment/manage/00000000-0000-0000-0000-000000000000/").status_code, 404)

    def test_patient_can_cancel_and_audit_is_written(self):
        payment = Payment.objects.create(
            appointment=self.appointment, mode="full", amount=500000, status="pending"
        )
        response = self.client.post(
            f"/appointment/manage/{self.appointment.manage_token}/action/", {"action": "cancel"}
        )
        self.assertEqual(response.status_code, 200)
        self.appointment.refresh_from_db()
        self.assertTrue(self.appointment.cancelled)
        self.assertTrue(AuditEvent.objects.filter(action="booking_cancelled", appointment=self.appointment).exists())
        payment.refresh_from_db()
        self.assertEqual(payment.status, "failed")
        self.assertTrue(AuditEvent.objects.filter(
            action="payment_failed", payment=payment, details__source="patient_cancellation"
        ).exists())

    def test_patient_can_reschedule_only_to_free_slot_of_same_doctor(self):
        target = Slot.objects.create(doctor=self.doctor, start=timezone.now() + timedelta(days=3))
        response = self.client.post(
            f"/appointment/manage/{self.appointment.manage_token}/action/",
            {"action": "reschedule", "slot": target.id},
        )
        self.assertEqual(response.status_code, 200)
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.slot_id, target.id)
        self.assertTrue(AuditEvent.objects.filter(action="booking_rescheduled").exists())

    def test_paid_appointment_cannot_be_changed_by_patient(self):
        Payment.objects.create(appointment=self.appointment, mode="full", amount=500000, status="paid")
        response = self.client.post(
            f"/appointment/manage/{self.appointment.manage_token}/action/", {"action": "cancel"}
        )
        self.assertEqual(response.status_code, 409)
        self.appointment.refresh_from_db()
        self.assertFalse(self.appointment.cancelled)

    def test_schedule_and_timeoff_constraints_and_generation(self):
        day = (timezone.localdate() + timedelta(days=1))
        weekday = day.weekday()
        DoctorSchedule.objects.create(
            doctor=self.doctor, weekday=weekday, start_time=time(9, 0),
            end_time=time(10, 0), slot_minutes=30,
        )
        from django.core.management import call_command
        call_command("generate_slots", days=7)
        self.assertTrue(Slot.objects.filter(doctor=self.doctor, start__date=day).exists())
        start = timezone.make_aware(datetime.combine(day, time(9, 0)))
        DoctorTimeOff.objects.create(doctor=self.doctor, start=start, end=start + timedelta(hours=1))
