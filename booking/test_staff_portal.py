import json
from datetime import datetime, timedelta, time
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from .models import Appointment, AuditEvent, Doctor, DoctorSchedule, DoctorTimeOff, Payment, Slot
from .product_models import ClinicVisit


class StaffPortalTests(TestCase):
    def setUp(self):
        self.User = get_user_model()
        self.reception_group, _ = Group.objects.get_or_create(name="Clinic Reception")
        self.doctor_group, _ = Group.objects.get_or_create(name="Clinic Doctor")
        self.reception = self.User.objects.create_user(username="reception", password="safe-pass")
        self.reception.groups.add(self.reception_group)
        self.doctor_user = self.User.objects.create_user(username="doctor", password="safe-pass")
        self.doctor_user.groups.add(self.doctor_group)
        self.doctor = Doctor.objects.create(name="Doctor One", specialty="General", user=self.doctor_user)
        self.other_doctor = Doctor.objects.create(name="Doctor Two", specialty="Dental")
        self.own_slot = Slot.objects.create(doctor=self.doctor, start=timezone.now() + timedelta(days=1))
        self.other_slot = Slot.objects.create(doctor=self.other_doctor, start=timezone.now() + timedelta(days=2))
        self.own_appointment = Appointment.objects.create(slot=self.own_slot, patient_name="Own Patient", phone="09120000000", visit_type="inperson")
        self.other_appointment = Appointment.objects.create(slot=self.other_slot, patient_name="Other Patient", phone="09120000001", visit_type="video")

    def test_anonymous_staff_redirected_to_login(self):
        self.assertEqual(self.client.get("/staff/").status_code, 302)

    def test_reception_sees_clinic_appointments(self):
        self.client.force_login(self.reception)
        response = self.client.get("/staff/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Own Patient")
        self.assertContains(response, "Other Patient")

    def test_doctor_sees_only_linked_doctors_appointments(self):
        self.client.force_login(self.doctor_user)
        response = self.client.get("/staff/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Own Patient")
        self.assertNotContains(response, "Other Patient")
        self.assertNotContains(response, "مدیریت نوبت")
        self.assertContains(
            response,
            '<div class="staff-links"><a class="btn" href="/reports/analytics/">گزارش‌ها و نمودارهای مدیریتی</a></div>',
            html=True,
        )

    def test_referred_appointments_appear_only_for_receiving_doctor_in_dashboard_and_analytics(self):
        ClinicVisit.objects.create(
            appointment=self.other_appointment, status="waiting", referred_to=self.doctor
        )
        original_user = self.User.objects.create_user(username="original-doctor", password="safe-pass")
        original_user.groups.add(self.doctor_group)
        self.other_doctor.user = original_user
        self.other_doctor.save(update_fields=["user"])

        self.client.force_login(self.doctor_user)
        dashboard = self.client.get("/staff/")
        self.assertEqual(dashboard.status_code, 200)
        self.assertContains(dashboard, "Other Patient")
        start_day = timezone.localdate().isoformat()
        end_day = (timezone.localdate() + timedelta(days=7)).isoformat()
        analytics = self.client.get(f"/reports/analytics/?from={start_day}&to={end_day}")
        self.assertEqual(analytics.status_code, 200)
        self.assertEqual(analytics.context["appointment_total"], 2)

        self.client.force_login(original_user)
        dashboard = self.client.get("/staff/")
        self.assertEqual(dashboard.status_code, 200)
        self.assertNotContains(dashboard, "Other Patient")

    def test_unlinked_doctor_is_denied(self):
        self.doctor.user = None
        self.doctor.save(update_fields=["user"])
        self.client.force_login(self.doctor_user)
        self.assertEqual(self.client.get("/staff/").status_code, 403)

    def test_unprivileged_user_is_denied(self):
        user = self.User.objects.create_user(username="visitor", password="safe-pass")
        self.client.force_login(user)
        self.assertEqual(self.client.get("/staff/").status_code, 403)

    def test_reception_can_manage_weekly_schedule_without_admin_access(self):
        self.client.force_login(self.reception)
        response = self.client.get("/staff/schedule/")
        self.assertEqual(response.status_code, 200)
        response = self.client.post("/staff/schedule/", {
            "action": "add_schedule", "doctor": self.doctor.id, "weekday": 0,
            "start_time": "09:00", "end_time": "12:00", "slot_minutes": 30,
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(DoctorSchedule.objects.filter(doctor=self.doctor, weekday=0).exists())
        self.assertTrue(AuditEvent.objects.filter(
            action="schedule_created", actor_label="reception",
            details__doctor_id=self.doctor.id,
        ).exists())

    def test_reception_can_record_time_off_and_public_slots_are_blocked(self):
        self.client.force_login(self.reception)
        start = timezone.localtime(timezone.now() + timedelta(days=4)).replace(hour=9, minute=0, second=0, microsecond=0)
        end = start + timedelta(hours=2)
        DoctorSchedule.objects.create(
            doctor=self.doctor, weekday=start.weekday(), start_time=time(9, 0),
            end_time=time(12, 0), slot_minutes=30,
        )
        blocked_slot = Slot.objects.create(doctor=self.doctor, start=start)
        timeoff_start = start + timedelta(minutes=15)
        timeoff_end = start + timedelta(minutes=45)
        response = self.client.post("/staff/schedule/", {
            "action": "add_timeoff", "doctor": self.doctor.id,
            "start": timeoff_start.strftime("%Y-%m-%dT%H:%M"),
            "end": timeoff_end.strftime("%Y-%m-%dT%H:%M"), "reason": "مرخصی آزمایشی",
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(DoctorTimeOff.objects.filter(doctor=self.doctor).exists())
        self.assertTrue(AuditEvent.objects.filter(
            action="timeoff_created", actor_label="reception",
            details__doctor_id=self.doctor.id,
        ).exists())
        public_slots = self.client.get(f"/api/slots/?doctor={self.doctor.id}").json()["slots"]
        self.assertNotIn(blocked_slot.id, [item["id"] for item in public_slots])
        booking = self.client.post("/api/book/", json.dumps({
            "slot": blocked_slot.id, "name": "Patient", "phone": "09120000000", "visit": "video", "privacy_consent": True,
        }), content_type="application/json")
        self.assertEqual(booking.status_code, 400)

    def test_reception_can_cancel_time_off_with_audit(self):
        start = timezone.now() + timedelta(days=8)
        timeoff = DoctorTimeOff.objects.create(
            doctor=self.doctor, start=start, end=start + timedelta(hours=2),
            reason="mistaken entry",
        )
        self.client.force_login(self.reception)
        response = self.client.post("/staff/schedule/", {
            "action": "cancel_timeoff", "timeoff": timeoff.id,
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(DoctorTimeOff.objects.filter(pk=timeoff.pk).exists())
        self.assertTrue(AuditEvent.objects.filter(
            action="timeoff_cancelled", actor_label="reception",
            details__timeoff_id=timeoff.id,
        ).exists())

    def test_time_off_warning_counts_legacy_slots_without_weekly_schedule(self):
        self.client.force_login(self.reception)
        start = self.own_slot.start
        response = self.client.post("/staff/schedule/", {
            "action": "add_timeoff",
            "doctor": self.doctor.id,
            "start": timezone.localtime(start + timedelta(minutes=15)).strftime("%Y-%m-%dT%H:%M"),
            "end": timezone.localtime(start + timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M"),
            "reason": "partial legacy slot overlap",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "هشدار: 1 نوبت فعال")

    def test_deactivated_schedule_hides_previously_generated_slots(self):
        local_start = timezone.localtime(timezone.now() + timedelta(days=5)).replace(
            hour=9, minute=0, second=0, microsecond=0
        )
        slot = Slot.objects.create(doctor=self.doctor, start=local_start)
        schedule = DoctorSchedule.objects.create(
            doctor=self.doctor, weekday=local_start.weekday(),
            start_time=time(9, 0), end_time=time(12, 0), slot_minutes=30,
        )
        self.client.force_login(self.reception)
        response = self.client.post("/staff/schedule/", {
            "action": "deactivate_schedule", "schedule": schedule.id,
        })
        self.assertEqual(response.status_code, 200)
        public_slots = self.client.get(f"/api/slots/?doctor={self.doctor.id}").json()["slots"]
        self.assertNotIn(slot.id, [item["id"] for item in public_slots])

    def test_doctor_cannot_manage_clinic_schedule(self):
        self.client.force_login(self.doctor_user)
        self.assertEqual(self.client.get("/staff/schedule/").status_code, 403)

    def test_overlapping_weekly_schedule_is_rejected(self):
        DoctorSchedule.objects.create(
            doctor=self.doctor, weekday=0, start_time=time(9, 0),
            end_time=time(11, 0), slot_minutes=30,
        )
        self.client.force_login(self.reception)
        response = self.client.post("/staff/schedule/", {
            "action": "add_schedule", "doctor": self.doctor.id, "weekday": 0,
            "start_time": "10:00", "end_time": "12:00", "slot_minutes": 30,
        })
        self.assertEqual(response.status_code, 400)
        self.assertEqual(DoctorSchedule.objects.filter(doctor=self.doctor).count(), 1)


    def test_reception_can_reactivate_deactivated_schedule(self):
        schedule = DoctorSchedule.objects.create(
            doctor=self.doctor, weekday=0, start_time=time(9, 0),
            end_time=time(12, 0), slot_minutes=30, is_active=False,
        )
        self.client.force_login(self.reception)
        response = self.client.post("/staff/schedule/", {
            "action": "activate_schedule", "schedule": schedule.id,
        })
        self.assertEqual(response.status_code, 200)
        schedule.refresh_from_db()
        self.assertTrue(schedule.is_active)



    def test_overlapping_inactive_schedule_cannot_be_reactivated(self):
        DoctorSchedule.objects.create(
            doctor=self.doctor, weekday=0, start_time=time(9, 0),
            end_time=time(11, 0), slot_minutes=30, is_active=True,
        )
        inactive = DoctorSchedule.objects.create(
            doctor=self.doctor, weekday=0, start_time=time(10, 0),
            end_time=time(12, 0), slot_minutes=30, is_active=False,
        )
        self.client.force_login(self.reception)
        response = self.client.post("/staff/schedule/", {
            "action": "activate_schedule", "schedule": inactive.id,
        })
        self.assertEqual(response.status_code, 400)
        inactive.refresh_from_db()
        self.assertFalse(inactive.is_active)

    def test_reception_can_cancel_pending_appointment_with_audit(self):
        payment = Payment.objects.create(
            appointment=self.own_appointment, mode="full", amount=500000, status="pending"
        )
        self.client.force_login(self.reception)
        response = self.client.post(f"/staff/appointments/{self.own_appointment.id}/", {"action": "cancel"})
        self.assertEqual(response.status_code, 200)
        self.own_appointment.refresh_from_db()
        self.assertTrue(self.own_appointment.cancelled)
        self.assertTrue(AuditEvent.objects.filter(
            appointment=self.own_appointment, action="booking_cancelled", actor_label="reception"
        ).exists())
        payment.refresh_from_db()
        self.assertEqual(payment.status, "failed")
        self.assertTrue(AuditEvent.objects.filter(
            action="payment_failed", payment=payment, details__source="staff_cancellation"
        ).exists())

    def test_reception_can_reschedule_to_free_slot_of_same_doctor(self):
        target = Slot.objects.create(doctor=self.doctor, start=timezone.now() + timedelta(days=6))
        self.client.force_login(self.reception)
        response = self.client.post(
            f"/staff/appointments/{self.own_appointment.id}/",
            {"action": "reschedule", "slot": target.id},
        )
        self.assertEqual(response.status_code, 200)
        self.own_appointment.refresh_from_db()
        self.assertEqual(self.own_appointment.slot_id, target.id)

    def test_reception_can_confirm_a_manually_verified_pending_payment(self):
        payment = Payment.objects.create(
            appointment=self.own_appointment, mode="deposit", amount=150000, status="pending"
        )
        self.client.force_login(self.reception)
        response = self.client.post(
            f"/staff/appointments/{self.own_appointment.id}/",
            {"action": "confirm_manual_payment", "verified": "yes"},
        )
        self.assertEqual(response.status_code, 200)
        payment.refresh_from_db()
        self.assertEqual(payment.status, "paid")
        self.assertIsNotNone(payment.paid_at)
        self.assertTrue(AuditEvent.objects.filter(
            action="payment_paid", payment=payment,
            details__source="manual_offline_verification", actor_label="reception",
        ).exists())

    def test_manual_payment_requires_explicit_staff_verification(self):
        payment = Payment.objects.create(
            appointment=self.own_appointment, mode="full", amount=500000, status="pending"
        )
        self.client.force_login(self.reception)
        response = self.client.post(
            f"/staff/appointments/{self.own_appointment.id}/",
            {"action": "confirm_manual_payment"},
        )
        self.assertEqual(response.status_code, 400)
        payment.refresh_from_db()
        self.assertEqual(payment.status, "pending")

    def test_staff_cannot_change_paid_appointment(self):
        Payment.objects.create(
            appointment=self.own_appointment, mode="full", amount=500000, status="paid"
        )
        self.client.force_login(self.reception)
        response = self.client.post(
            f"/staff/appointments/{self.own_appointment.id}/", {"action": "cancel"}
        )
        self.assertEqual(response.status_code, 409)
        target = Slot.objects.create(doctor=self.doctor, start=timezone.now() + timedelta(days=7))
        response = self.client.post(
            f"/staff/appointments/{self.own_appointment.id}/",
            {"action": "reschedule", "slot": target.id},
        )
        self.assertEqual(response.status_code, 409)
        self.own_appointment.refresh_from_db()
        self.assertFalse(self.own_appointment.cancelled)
        self.assertEqual(self.own_appointment.slot_id, self.own_slot.id)

    def test_doctor_cannot_open_staff_appointment_management(self):
        self.client.force_login(self.doctor_user)
        self.assertEqual(
            self.client.get(f"/staff/appointments/{self.own_appointment.id}/").status_code, 403
        )

    def test_staff_sensitive_forms_require_browser_confirmation(self):
        self.client.force_login(self.reception)
        schedule = DoctorSchedule.objects.create(
            doctor=self.doctor, weekday=0, start_time=time(9, 0),
            end_time=time(12, 0), slot_minutes=30,
        )
        timeoff_start = timezone.now() + timedelta(days=9)
        DoctorTimeOff.objects.create(
            doctor=self.doctor, start=timeoff_start,
            end=timeoff_start + timedelta(hours=2), reason="confirmation test",
        )
        schedule_response = self.client.get("/staff/schedule/")
        self.assertContains(schedule_response, "data-confirm=")
        self.assertContains(schedule_response, "مرخصی لغو شود؟")
        self.assertContains(schedule_response, "staff.js")

        appointment_response = self.client.get(
            f"/staff/appointments/{self.own_appointment.id}/"
        )
        self.assertContains(appointment_response, "زمان نوبت به ظرفیت انتخاب‌شده منتقل شود؟")
        self.assertContains(appointment_response, "از لغو این نوبت اطمینان دارید؟")
        self.assertContains(appointment_response, "staff.js")

    def test_role_setup_is_repeatable(self):
        call_command("setup_clinic_roles")
        call_command("setup_clinic_roles")
        self.assertTrue(Group.objects.filter(name="Clinic Reception").exists())
        self.assertTrue(Group.objects.filter(name="Clinic Doctor").exists())
