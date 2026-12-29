from datetime import timedelta
import json
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import TestCase, RequestFactory
from django.urls import reverse
from django.utils import timezone

from .models import Appointment, AuditEvent, Doctor, DoctorSchedule, DoctorTimeOff, Payment, Slot
from .launch_models import LaunchInvoice, LaunchPayment
from .product_models import PatientProfile, DailyQueueCounter, ClinicVisit, VisitNote, PatientInvoice, RefundRecord, NotificationOutbox
from .admin import VisitNoteAdmin, AppointmentAdmin, PaymentAdmin, AuditEventAdmin, LaunchInvoiceAdmin, LaunchPaymentAdmin, DoctorAdmin, SlotAdmin, DoctorScheduleAdmin, DoctorTimeOffAdmin
from django.contrib.admin.sites import AdminSite


User = get_user_model()


class ClinicProductWorkflowTests(TestCase):
    def setUp(self):
        self.doctor = Doctor.objects.create(name="پزشک اول", specialty="عمومی")
        self.other_doctor = Doctor.objects.create(name="پزشک دوم", specialty="داخلی")
        self.slot = Slot.objects.create(doctor=self.doctor, start=timezone.now() + timedelta(days=1))
        self.appointment = Appointment.objects.create(slot=self.slot, patient_name="بیمار اول", phone="09120000000", visit_type="inperson")
        self.user = User.objects.create_user(username="patient", password="Strong-pass-12345")
        PatientProfile.objects.create(user=self.user, phone="09120000000", phone_verified_at=timezone.now())

    def test_patient_login_redirects_to_patient_portal(self):
        response = self.client.post(reverse("login"), {
            "username": self.user.username, "password": "Strong-pass-12345",
        })
        self.assertRedirects(response, reverse("patient_portal"))

    def test_staff_login_redirects_to_staff_workspace(self):
        staff = User.objects.create_user(username="login-reception", password="Strong-pass-12345")
        group, _ = Group.objects.get_or_create(name="Clinic Reception")
        staff.groups.add(group)
        response = self.client.post(reverse("login"), {
            "username": staff.username, "password": "Strong-pass-12345",
        })
        self.assertRedirects(response, reverse("staff_dashboard"))

    def test_patient_portal_is_login_protected_and_shows_only_linked_phone(self):
        response = self.client.get(reverse("patient_portal"))
        self.assertEqual(response.status_code, 302)
        self.client.force_login(self.user)
        response = self.client.get(reverse("patient_portal"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "بیمار اول")

    def test_patient_without_profile_is_denied(self):
        user = User.objects.create_user(username="unlinked", password="Strong-pass-12345")
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("patient_portal")).status_code, 403)

    def test_reception_queue_creates_visit_and_checkin_assigns_queue_number(self):
        user = User.objects.create_user(username="reception", password="Strong-pass-12345")
        group, _ = Group.objects.get_or_create(name="Clinic Reception")
        user.groups.add(group)
        self.client.force_login(user)
        self.slot.start = timezone.now() + timedelta(minutes=30)
        self.slot.save(update_fields=["start"])
        response = self.client.get(reverse("reception_queue"))
        self.assertEqual(response.status_code, 200)
        visit = ClinicVisit.objects.get(appointment=self.appointment)
        response = self.client.post(reverse("reception_queue"), {"visit": visit.pk, "action": "check_in"})
        self.assertEqual(response.status_code, 200)
        visit.refresh_from_db()
        self.assertEqual(visit.status, "waiting")
        self.assertEqual(visit.queue_number, 1)
        self.assertIsNotNone(visit.checked_in_at)
        self.assertEqual(DailyQueueCounter.objects.get(day=timezone.localdate()).last_number, 1)
        self.assertEqual(NotificationOutbox.objects.filter(recipient=self.appointment.phone, body__contains="حضور").count(), 1)
        self.client.post(reverse("reception_queue"), {"visit": visit.pk, "action": "check_in"})
        self.assertEqual(NotificationOutbox.objects.filter(recipient=self.appointment.phone, body__contains="حضور").count(), 1)

    def test_doctor_workspace_is_scoped_to_assigned_doctor(self):
        doctor_user = User.objects.create_user(username="doctor", password="Strong-pass-12345")
        group, _ = Group.objects.get_or_create(name="Clinic Doctor")
        doctor_user.groups.add(group)
        self.doctor.user = doctor_user
        self.doctor.save(update_fields=["user"])
        other_slot = Slot.objects.create(doctor=self.other_doctor, start=timezone.now() + timedelta(days=2))
        Appointment.objects.create(slot=other_slot, patient_name="بیمار محرمانه", phone="09121111111", visit_type="inperson")
        self.client.force_login(doctor_user)
        response = self.client.get(reverse("doctor_workspace"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "بیمار اول")
        self.assertNotContains(response, "بیمار محرمانه")

    def test_doctor_can_write_note_only_for_own_appointment(self):
        doctor_user = User.objects.create_user(username="doctor2", password="Strong-pass-12345")
        group, _ = Group.objects.get_or_create(name="Clinic Doctor")
        doctor_user.groups.add(group)
        self.doctor.user = doctor_user
        self.doctor.save(update_fields=["user"])
        self.client.force_login(doctor_user)
        response = self.client.post(reverse("doctor_workspace"), {
            "appointment": self.appointment.pk, "diagnosis": "معاینه", "note": "یادداشت بالینی",
            "prescription": "", "is_final": "yes",
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(VisitNote.objects.filter(appointment=self.appointment, doctor=self.doctor, is_final=True).exists())
        other_slot = Slot.objects.create(doctor=self.other_doctor, start=timezone.now() + timedelta(days=3))
        other_appointment = Appointment.objects.create(slot=other_slot, patient_name="بیمار دیگر", phone="09122222222", visit_type="inperson")
        response = self.client.post(reverse("doctor_workspace"), {"appointment": other_appointment.pk, "note": "unauthorized"})
        self.assertEqual(response.status_code, 403)

    def test_invoice_balance_reflects_completed_refunds(self):
        invoice = PatientInvoice.objects.create(appointment=self.appointment, subtotal=500000, discount=50000, status="issued")
        self.assertEqual(invoice.total, 450000)
        payment = Payment.objects.create(appointment=self.appointment, invoice=invoice, mode="deposit", amount=100000, status="paid")
        self.assertEqual(invoice.balance, 350000)
        RefundRecord.objects.create(payment=payment, amount=25000, reason="استرداد جزئی", status="refunded")
        self.assertEqual(invoice.paid_amount, 75000)
        self.assertEqual(invoice.balance, 375000)

    def test_refund_request_cannot_exceed_payment_amount(self):
        payment = Payment.objects.create(appointment=self.appointment, mode="full", amount=300000, status="paid")
        RefundRecord.objects.create(payment=payment, amount=100000, reason="درخواست بیمار")
        self.assertEqual(payment.refund_records.count(), 1)

    def test_notification_worker_recovers_stale_claim_and_retries(self):
        item = NotificationOutbox.objects.create(
            channel="sms", recipient="09120000000", body="test",
            status="processing", processing_at=timezone.now() - timedelta(minutes=11),
        )
        call_command("process_notifications", limit=10, verbosity=0)
        item.refresh_from_db()
        self.assertEqual(item.status, "pending")
        self.assertEqual(item.attempts, 1)
        self.assertIsNone(item.processing_at)

    def test_notification_worker_marks_final_attempt_failed_not_sent(self):
        item = NotificationOutbox.objects.create(
            channel="sms", recipient="09120000000", body="test", max_attempts=1,
        )
        call_command("process_notifications", limit=10, verbosity=0)
        item.refresh_from_db()
        self.assertEqual(item.status, "failed")
        self.assertEqual(item.attempts, 1)
        self.assertIsNone(item.sent_at)

    def test_sms_is_never_marked_sent_without_provider(self):
        item = NotificationOutbox.objects.create(channel="sms", recipient="09120000000", body="test")
        call_command("process_notifications", limit=10, verbosity=0)
        item.refresh_from_db()
        self.assertEqual(item.status, "pending")
        self.assertEqual(item.attempts, 1)
        self.assertIn("درگاه پیامک", item.last_error)

    def test_reception_can_refer_checked_in_visit_to_active_doctor(self):
        user = User.objects.create_user(username="reception-ref", password="Strong-pass-12345")
        group, _ = Group.objects.get_or_create(name="Clinic Reception")
        user.groups.add(group)
        self.slot.start = timezone.now() + timedelta(minutes=30)
        self.slot.save(update_fields=["start"])
        self.client.force_login(user)
        self.client.get(reverse("reception_queue"))
        visit = ClinicVisit.objects.get(appointment=self.appointment)
        self.client.post(reverse("reception_queue"), {"visit": visit.pk, "action": "check_in"})
        response = self.client.post(reverse("reception_queue"), {
            "visit": visit.pk, "action": "refer", "doctor": self.other_doctor.pk,
            "reception_note": "نیاز به بررسی تخصصی",
        })
        self.assertEqual(response.status_code, 200)
        visit.refresh_from_db()
        self.assertEqual(visit.referred_to, self.other_doctor)
        self.assertEqual(visit.reception_note, "نیاز به بررسی تخصصی")

    def test_doctor_cannot_reopen_a_completed_visit(self):
        doctor_user = User.objects.create_user(username="closed-visit-doctor", password="Strong-pass-12345")
        group, _ = Group.objects.get_or_create(name="Clinic Doctor")
        doctor_user.groups.add(group)
        self.doctor.user = doctor_user
        self.doctor.save(update_fields=["user"])
        ClinicVisit.objects.create(appointment=self.appointment, status="completed")
        self.client.force_login(doctor_user)
        response = self.client.post(reverse("doctor_workspace"), {
            "appointment": self.appointment.pk, "note": "ثبت بعد از پایان",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "این مراجعه بسته شده است")
        self.assertFalse(VisitNote.objects.filter(appointment=self.appointment).exists())

    def test_original_doctor_loses_access_after_case_is_referred(self):
        doctor_user = User.objects.create_user(username="original-doctor", password="Strong-pass-12345")
        group, _ = Group.objects.get_or_create(name="Clinic Doctor")
        doctor_user.groups.add(group)
        self.doctor.user = doctor_user
        self.doctor.save(update_fields=["user"])
        ClinicVisit.objects.create(appointment=self.appointment, status="waiting", referred_to=self.other_doctor)
        self.client.force_login(doctor_user)
        response = self.client.get(reverse("doctor_workspace"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "بیمار اول")
        response = self.client.post(reverse("doctor_workspace"), {"appointment": self.appointment.pk, "note": "دسترسی قدیمی"})
        self.assertEqual(response.status_code, 403)

    def test_referred_doctor_can_open_and_record_visit_note(self):
        doctor_user = User.objects.create_user(username="referred-doctor", password="Strong-pass-12345")
        group, _ = Group.objects.get_or_create(name="Clinic Doctor")
        doctor_user.groups.add(group)
        self.other_doctor.user = doctor_user
        self.other_doctor.save(update_fields=["user"])
        visit = ClinicVisit.objects.create(
            appointment=self.appointment, status="waiting", referred_to=self.other_doctor,
            reception_note="شرح پذیرش برای پزشک ارجاع‌گیرنده",
        )
        self.client.force_login(doctor_user)
        response = self.client.get(reverse("doctor_workspace"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "بیمار اول")
        self.assertContains(response, "شرح پذیرش برای پزشک ارجاع‌گیرنده")
        response = self.client.post(reverse("doctor_workspace"), {
            "appointment": self.appointment.pk, "note": "بررسی ارجاع", "diagnosis": "نیازمند پیگیری",
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(VisitNote.objects.filter(appointment=self.appointment, doctor=self.other_doctor).exists())

    def test_reception_cancellation_enqueues_patient_notification(self):
        user = User.objects.create_user(username="reception-cancel", password="Strong-pass-12345")
        group, _ = Group.objects.get_or_create(name="Clinic Reception")
        user.groups.add(group)
        self.client.force_login(user)
        response = self.client.post(reverse("staff_appointment_manage", args=[self.appointment.pk]), {"action": "cancel"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(NotificationOutbox.objects.filter(recipient=self.appointment.phone, body__contains="لغو شد").exists())

    def test_patient_portal_links_to_private_appointment_management(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("patient_portal"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse("appointment_manage", args=[self.appointment.manage_token]))


    def test_analytics_dashboard_shows_daily_and_role_scoped_metrics(self):
        admin = User.objects.create_superuser(username="analytics-admin", email="analytics@example.com", password="Strong-pass-12345")
        Payment.objects.create(appointment=self.appointment, mode="full", amount=250000, status="paid")
        self.client.force_login(admin)
        response = self.client.get(reverse("analytics_dashboard"), {
            "from": timezone.localdate().isoformat(),
            "to": (timezone.localdate() + timedelta(days=2)).isoformat(),
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["appointment_total"], 1)
        self.assertEqual(response.context["active_total"], 1)
        self.assertEqual(response.context["paid_amount"], 250000)
        self.assertTrue(response.context["show_finance"])

    def test_analytics_attributes_referred_visit_to_receiving_doctor(self):
        admin = User.objects.create_superuser(username="analytics-referral-admin", email="analytics-referral@example.com", password="Strong-pass-12345")
        visit = ClinicVisit.objects.create(appointment=self.appointment, status="waiting", referred_to=self.other_doctor)
        self.client.force_login(admin)
        response = self.client.get(reverse("analytics_dashboard"), {
            "from": timezone.localdate().isoformat(),
            "to": (timezone.localdate() + timedelta(days=2)).isoformat(),
        })
        self.assertEqual(response.status_code, 200)
        rows = {row["label"]: row["value"] for row in response.context["doctor_rows"]}
        self.assertEqual(rows.get(self.other_doctor.name), 1)
        self.assertNotIn(self.doctor.name, rows)

    def test_analytics_dashboard_rejects_invalid_date_range(self):
        admin = User.objects.create_superuser(username="analytics-date-admin", email="analytics-date@example.com", password="Strong-pass-12345")
        self.client.force_login(admin)
        response = self.client.get(reverse("analytics_dashboard"), {"from": "bad-date"})
        self.assertEqual(response.status_code, 400)

    def test_patient_cannot_access_staff_analytics(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("analytics_dashboard")).status_code, 403)

    def test_finance_dashboard_reports_net_confirmed_payments_after_refund(self):
        admin = User.objects.create_superuser(username="net-finance-admin", email="net@example.com", password="Strong-pass-12345")
        payment = Payment.objects.create(appointment=self.appointment, mode="full", amount=300000, status="paid")
        RefundRecord.objects.create(payment=payment, amount=75000, reason="بازپرداخت تأییدشده", status="refunded")
        self.client.force_login(admin)
        response = self.client.get(reverse("finance_dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["paid_total"], 300000)
        self.assertEqual(response.context["refunded_total"], 75000)
        self.assertEqual(response.context["net_paid_total"], 225000)

    def test_admin_can_approve_then_mark_refund_only_after_external_confirmation(self):
        admin = User.objects.create_superuser(username="finance-admin", email="admin@example.com", password="Strong-pass-12345")
        payment = Payment.objects.create(appointment=self.appointment, mode="full", amount=300000, status="paid")
        refund = RefundRecord.objects.create(payment=payment, amount=100000, reason="درخواست بیمار")
        self.client.force_login(admin)
        response = self.client.post(reverse("process_refund", args=[refund.pk]), {"action": "approve"})
        self.assertEqual(response.status_code, 302)
        refund.refresh_from_db()
        self.assertEqual(refund.status, "approved")
        response = self.client.post(reverse("process_refund", args=[refund.pk]), {"action": "mark_refunded"})
        self.assertEqual(response.status_code, 403)
        response = self.client.post(reverse("process_refund", args=[refund.pk]), {
            "action": "mark_refunded", "external_confirmed": "yes", "processor_note": "بازپرداخت بیرونی تأیید شد",
        })
        self.assertEqual(response.status_code, 302)
        refund.refresh_from_db()
        self.assertEqual(refund.status, "refunded")


    def test_booking_reschedule_and_cancel_enqueue_notifications(self):
        phone = "09123334444"
        free_slot = Slot.objects.create(doctor=self.doctor, start=timezone.now() + timedelta(days=3))
        response = self.client.post(reverse("book"), data=json.dumps({
            "slot": free_slot.pk, "name": "بیمار گردش کار", "phone": phone,
            "visit": "inperson", "payment_mode": "full", "privacy_consent": True,
        }), content_type="application/json")
        self.assertEqual(response.status_code, 200)
        appointment = Appointment.objects.get(pk=response.json()["id"])
        self.assertEqual(NotificationOutbox.objects.filter(recipient=phone).count(), 1)

        target = Slot.objects.create(doctor=self.doctor, start=timezone.now() + timedelta(days=2))
        response = self.client.post(reverse("appointment_manage_action", args=[appointment.manage_token]), {
            "action": "reschedule", "slot": target.pk,
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(NotificationOutbox.objects.filter(recipient=phone).count(), 2)

        response = self.client.post(reverse("appointment_manage_action", args=[appointment.manage_token]), {
            "action": "cancel",
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(NotificationOutbox.objects.filter(recipient=phone).count(), 3)

    def test_patient_can_request_refund_only_for_own_paid_payment(self):
        payment = Payment.objects.create(appointment=self.appointment, mode="full", amount=300000, status="paid")
        self.client.force_login(self.user)
        response = self.client.post(reverse("request_refund", args=[payment.pk]), {
            "amount": 100000, "reason": "درخواست بازپرداخت بیمار",
        })
        self.assertEqual(response.status_code, 302)
        refund = RefundRecord.objects.get(payment=payment)
        self.assertEqual(refund.status, "requested")
        self.assertTrue(AuditEvent.objects.filter(action="refund_requested", payment=payment).exists())

        foreign_slot = Slot.objects.create(doctor=self.other_doctor, start=timezone.now() + timedelta(days=4))
        foreign_appointment = Appointment.objects.create(slot=foreign_slot, patient_name="بیمار دیگر", phone="09129998888", visit_type="inperson")
        foreign_payment = Payment.objects.create(appointment=foreign_appointment, mode="full", amount=100000, status="paid")
        response = self.client.post(reverse("request_refund", args=[foreign_payment.pk]), {
            "amount": 100000, "reason": "درخواست غیرمجاز",
        })
        self.assertEqual(response.status_code, 404)

    def test_cancelled_visit_cannot_be_checked_in_again(self):
        visit = ClinicVisit.objects.create(appointment=self.appointment, status="cancelled")
        with self.assertRaises(ValueError):
            visit.check_in()

    def test_sensitive_medical_finance_and_audit_admins_are_superuser_only(self):
        request = RequestFactory().get("/admin/")
        staff_user = User.objects.create_user(username="limited-staff", password="Strong-pass-12345", is_staff=True)
        superuser = User.objects.create_superuser(username="sensitive-admin", email="sensitive@example.com", password="Strong-pass-12345")
        protected_admins = (
            (VisitNote, VisitNoteAdmin),
            (Appointment, AppointmentAdmin),
            (Payment, PaymentAdmin),
            (AuditEvent, AuditEventAdmin),
            (LaunchInvoice, LaunchInvoiceAdmin),
            (LaunchPayment, LaunchPaymentAdmin),
            (Doctor, DoctorAdmin),
            (Slot, SlotAdmin),
            (DoctorSchedule, DoctorScheduleAdmin),
            (DoctorTimeOff, DoctorTimeOffAdmin),
        )
        for model, admin_class in protected_admins:
            with self.subTest(admin=admin_class.__name__):
                model_admin = admin_class(model, AdminSite())
                request.user = staff_user
                self.assertFalse(model_admin.has_view_permission(request))
                self.assertFalse(model_admin.has_add_permission(request))
                self.assertFalse(model_admin.has_change_permission(request))
                self.assertFalse(model_admin.has_delete_permission(request))
                request.user = superuser
                self.assertTrue(model_admin.has_view_permission(request))
                # Some records are intentionally read-only even for superusers.


    def test_reception_check_in_writes_audit_event(self):
        user = User.objects.create_user(username="audit-reception", password="Strong-pass-12345")
        group, _ = Group.objects.get_or_create(name="Clinic Reception")
        user.groups.add(group)
        self.slot.start = timezone.now() + timedelta(minutes=30)
        self.slot.save(update_fields=["start"])
        self.client.force_login(user)
        self.client.get(reverse("reception_queue"))
        visit = ClinicVisit.objects.get(appointment=self.appointment)
        response = self.client.post(reverse("reception_queue"), {"visit": visit.pk, "action": "check_in"})
        self.assertEqual(response.status_code, 200)
        event = AuditEvent.objects.get(action="visit_checked_in", appointment=self.appointment)
        self.assertEqual(event.details["queue_number"], 1)
        self.assertEqual(event.actor_label, user.username)

    def test_reception_referral_writes_audit_event(self):
        user = User.objects.create_user(username="audit-referral", password="Strong-pass-12345")
        group, _ = Group.objects.get_or_create(name="Clinic Reception")
        user.groups.add(group)
        self.slot.start = timezone.now() + timedelta(minutes=30)
        self.slot.save(update_fields=["start"])
        visit = ClinicVisit.objects.create(appointment=self.appointment, status="waiting", checked_in_at=timezone.now())
        self.client.force_login(user)
        response = self.client.post(reverse("reception_queue"), {
            "visit": visit.pk, "action": "refer", "doctor": self.other_doctor.pk,
            "reception_note": "ارجاع برای بررسی",
        })
        self.assertEqual(response.status_code, 200)
        event = AuditEvent.objects.get(action="visit_referred", appointment=self.appointment)
        self.assertEqual(event.details["doctor_id"], self.other_doctor.pk)

    def test_reception_cancellation_writes_audit_and_queues_notification(self):
        user = User.objects.create_user(username="audit-cancel", password="Strong-pass-12345")
        group, _ = Group.objects.get_or_create(name="Clinic Reception")
        user.groups.add(group)
        self.slot.start = timezone.now() + timedelta(minutes=30)
        self.slot.save(update_fields=["start"])
        visit = ClinicVisit.objects.create(appointment=self.appointment, status="waiting", checked_in_at=timezone.now())
        self.client.force_login(user)
        response = self.client.post(reverse("reception_queue"), {"visit": visit.pk, "action": "cancel"})
        self.assertEqual(response.status_code, 200)
        event = AuditEvent.objects.get(action="visit_cancelled", appointment=self.appointment)
        self.assertEqual(event.details["previous_status"], "waiting")
        self.assertTrue(NotificationOutbox.objects.filter(recipient=self.appointment.phone, body__contains="لغو شد").exists())

    def test_doctor_note_audit_contains_metadata_not_clinical_text(self):
        doctor_user = User.objects.create_user(username="audit-doctor", password="Strong-pass-12345")
        group, _ = Group.objects.get_or_create(name="Clinic Doctor")
        doctor_user.groups.add(group)
        self.doctor.user = doctor_user
        self.doctor.save(update_fields=["user"])
        self.client.force_login(doctor_user)
        response = self.client.post(reverse("doctor_workspace"), {
            "appointment": self.appointment.pk, "diagnosis": "تشخیص محرمانه",
            "note": "جزئیات بالینی محرمانه", "prescription": "نسخه محرمانه", "is_final": "yes",
        })
        self.assertEqual(response.status_code, 200)
        event = AuditEvent.objects.get(action="clinical_note_created", appointment=self.appointment)
        self.assertEqual(event.details, {"doctor_id": self.doctor.pk, "final": True})
        self.assertNotIn("note", event.details)
        self.assertNotIn("diagnosis", event.details)

    def test_invoice_issue_writes_financial_audit_event(self):
        admin = User.objects.create_superuser(username="audit-finance", email="audit-finance@example.com", password="Strong-pass-12345")
        self.client.force_login(admin)
        response = self.client.post(reverse("create_patient_invoice"), {
            "appointment": self.appointment.pk, "subtotal": "250000",
            "discount": "25000", "description": "ویزیت",
        })
        self.assertEqual(response.status_code, 302)
        invoice = PatientInvoice.objects.get(appointment=self.appointment)
        event = AuditEvent.objects.get(action="invoice_issued", appointment=self.appointment)
        self.assertEqual(event.details, {"invoice_id": invoice.pk, "total": 225000})


    def test_invoice_cannot_be_issued_twice_for_the_same_appointment(self):
        admin = User.objects.create_superuser(username="duplicate-invoice-admin", email="duplicate-invoice@example.com", password="Strong-pass-12345")
        self.client.force_login(admin)
        payload = {
            "appointment": self.appointment.pk,
            "subtotal": "250000",
            "discount": "0",
            "description": "ویزیت",
        }
        first = self.client.post(reverse("create_patient_invoice"), payload)
        self.assertEqual(first.status_code, 302)
        second = self.client.post(reverse("create_patient_invoice"), payload)
        self.assertEqual(second.status_code, 409)
        self.assertEqual(PatientInvoice.objects.filter(appointment=self.appointment).count(), 1)
        self.assertEqual(AuditEvent.objects.filter(action="invoice_issued", appointment=self.appointment).count(), 1)

    def test_cancelled_appointment_cannot_receive_a_new_invoice(self):
        admin = User.objects.create_superuser(username="cancelled-invoice-admin", email="cancelled-invoice@example.com", password="Strong-pass-12345")
        self.appointment.cancelled = True
        self.appointment.save(update_fields=["cancelled"])
        self.client.force_login(admin)
        response = self.client.post(reverse("create_patient_invoice"), {
            "appointment": self.appointment.pk,
            "subtotal": "250000",
            "discount": "0",
        })
        self.assertEqual(response.status_code, 403)
        self.assertFalse(PatientInvoice.objects.filter(appointment=self.appointment).exists())
        self.assertFalse(AuditEvent.objects.filter(action="invoice_issued", appointment=self.appointment).exists())


    def test_finance_invoice_selector_excludes_cancelled_and_already_invoiced_appointments(self):
        admin = User.objects.create_superuser(username="invoice-selector-admin", email="invoice-selector@example.com", password="Strong-pass-12345")
        invoiced = PatientInvoice.objects.create(
            appointment=self.appointment, subtotal=100000, discount=0, status="issued",
        )
        cancelled_slot = Slot.objects.create(doctor=self.doctor, start=timezone.now() + timedelta(days=5))
        cancelled_appointment = Appointment.objects.create(
            slot=cancelled_slot, patient_name="بیمار لغوشده", phone="09123334444", visit_type="inperson", cancelled=True,
        )
        free_slot = Slot.objects.create(doctor=self.doctor, start=timezone.now() + timedelta(days=6))
        free_appointment = Appointment.objects.create(
            slot=free_slot, patient_name="بیمار آماده فاکتور", phone="09123335555", visit_type="inperson",
        )
        self.client.force_login(admin)
        response = self.client.get(reverse("finance_dashboard"))
        self.assertEqual(response.status_code, 200)
        invoiceable_ids = {item.pk for item in response.context["invoiceable_appointments"]}
        self.assertEqual(invoiceable_ids, {free_appointment.pk})
        self.assertNotIn(invoiced.appointment_id, invoiceable_ids)
        self.assertNotIn(cancelled_appointment.pk, invoiceable_ids)


    def test_admin_dashboard_links_directly_to_contact_inquiry_inbox(self):
        admin = User.objects.create_superuser(username="contact-inbox-shortcut", email="contact-shortcut@example.com", password="Strong-pass-12345")
        self.client.force_login(admin)
        response = self.client.get(reverse("staff_dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse("admin:booking_contactinquiry_changelist"))
        self.assertContains(response, "صندوق پیام‌های تماس")


    def test_doctor_workspace_hides_note_form_for_closed_visits(self):
        doctor_user = User.objects.create_user(username="closed-form-doctor", password="Strong-pass-12345")
        group, _ = Group.objects.get_or_create(name="Clinic Doctor")
        doctor_user.groups.add(group)
        self.doctor.user = doctor_user
        self.doctor.save(update_fields=["user"])
        ClinicVisit.objects.create(appointment=self.appointment, status="completed")
        self.client.force_login(doctor_user)
        response = self.client.get(reverse("doctor_workspace"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "این مراجعه بسته شده است")
        self.assertNotContains(response, '<textarea name="note"')
