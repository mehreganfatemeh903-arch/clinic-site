from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.utils import timezone

from booking.models import Appointment, Doctor, Payment, Slot
from booking.product_models import PatientInvoice, RefundRecord


class FinanceLedgerTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser(username="finance-admin", email="finance@example.test", password="Strong-Test-Password-123!")
        self.client = Client()
        self.client.force_login(self.admin)
        self.doctor = Doctor.objects.create(name="پزشک مالی", specialty="آزمون")
        self.slot = Slot.objects.create(doctor=self.doctor, start=timezone.now() + timedelta(days=2))
        self.appointment = Appointment.objects.create(
            slot=self.slot, patient_name="بیمار آزمایشی", phone="09120000001", visit_type="inperson"
        )

    def test_invoice_paid_amount_uses_only_allocated_payments(self):
        invoice = PatientInvoice.objects.create(
            appointment=self.appointment, subtotal=900000, discount=0, status="issued"
        )
        linked = Payment.objects.create(
            appointment=self.appointment, invoice=invoice, mode="full", amount=300000, status="paid"
        )
        Payment.objects.create(
            appointment=self.appointment, mode="full", amount=200000, status="paid"
        )
        self.assertEqual(invoice.paid_amount, 300000)
        self.assertEqual(invoice.balance, 600000)

    def test_refund_reduces_only_its_invoice_balance_after_completion(self):
        invoice = PatientInvoice.objects.create(
            appointment=self.appointment, subtotal=500000, discount=0, status="issued"
        )
        payment = Payment.objects.create(
            appointment=self.appointment, invoice=invoice, mode="full", amount=500000, status="paid"
        )
        refund = RefundRecord.objects.create(payment=payment, amount=100000, reason="درخواست آزمون")
        response = self.client.post(
            f"/finance/refunds/{refund.pk}/process/",
            {"action": "approve", "processor_note": "تأیید آزمون"},
        )
        self.assertEqual(response.status_code, 302)
        response = self.client.post(
            f"/finance/refunds/{refund.pk}/process/",
            {"action": "mark_refunded", "external_confirmed": "yes", "processor_note": "رسید تست"},
        )
        self.assertEqual(response.status_code, 302)
        invoice.refresh_from_db()
        self.assertEqual(invoice.paid_amount, 400000)
        self.assertEqual(invoice.balance, 100000)
        self.assertEqual(invoice.status, "part_paid")

    def test_finance_csv_requires_admin_and_escapes_formula_cells(self):
        Payment.objects.create(
            appointment=self.appointment, mode="full", amount=250000, status="paid"
        )
        response = self.client.get("/finance/export.csv")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response["Content-Type"])
        self.assertIn(b"\xef\xbb\xbf", response.content)
        self.assertIn("بیمار آزمایشی".encode(), response.content)

    def test_dashboard_filters_doctor_and_date_range(self):
        Payment.objects.create(
            appointment=self.appointment, mode="full", amount=123456, status="paid"
        )
        response = self.client.get("/finance/?doctor=%s&date_from=%s" % (
            self.doctor.pk, timezone.localdate().isoformat()
        ))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["paid_total"], 123456)
        self.assertEqual(response.context["unallocated_total"], 123456)

    def test_invoice_creation_allocates_only_when_all_payments_fit(self):
        Payment.objects.create(
            appointment=self.appointment, mode="full", amount=300000, status="paid"
        )
        response = self.client.post("/finance/invoices/create/", {
            "appointment": self.appointment.pk, "subtotal": 400000, "discount": 0,
        })
        self.assertEqual(response.status_code, 302)
        invoice = PatientInvoice.objects.get(appointment=self.appointment)
        self.assertEqual(invoice.paid_amount, 300000)
        self.assertEqual(invoice.balance, 100000)

    def test_invoice_creation_leaves_ambiguous_overpayment_unallocated(self):
        Payment.objects.create(
            appointment=self.appointment, mode="full", amount=600000, status="paid"
        )
        response = self.client.post("/finance/invoices/create/", {
            "appointment": self.appointment.pk, "subtotal": 400000, "discount": 0,
        })
        self.assertEqual(response.status_code, 302)
        invoice = PatientInvoice.objects.get(appointment=self.appointment)
        self.assertEqual(invoice.paid_amount, 0)
        self.assertEqual(invoice.balance, 400000)


    def test_refund_request_is_post_only_and_limited_to_verified_owner(self):
        from booking.product_models import PatientProfile

        patient = get_user_model().objects.create_user(
            username="refund-owner", email="refund-owner@example.test",
            password="Strong-Test-Password-123!"
        )
        PatientProfile.objects.create(
            user=patient, phone=self.appointment.phone, phone_verified_at=timezone.now()
        )
        payment = Payment.objects.create(
            appointment=self.appointment, mode="full", amount=500000, status="paid"
        )
        self.client.force_login(patient)
        url = f"/finance/payments/{payment.pk}/refund/"
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url, {"amount": 200000, "reason": "درخواست آزمایشی"}).status_code, 302)
        self.assertEqual(RefundRecord.objects.filter(payment=payment, status="requested").count(), 1)

    def test_refund_requests_cannot_exceed_paid_amount_or_access_another_patient_payment(self):
        from booking.product_models import PatientProfile

        payment = Payment.objects.create(
            appointment=self.appointment, mode="full", amount=500000, status="paid"
        )
        patient = get_user_model().objects.create_user(
            username="refund-other", email="refund-other@example.test",
            password="Strong-Test-Password-123!"
        )
        PatientProfile.objects.create(
            user=patient, phone="09129999999", phone_verified_at=timezone.now()
        )
        self.client.force_login(patient)
        url = f"/finance/payments/{payment.pk}/refund/"
        self.assertEqual(self.client.post(url, {"amount": 100000, "reason": "درخواست"}).status_code, 404)

        owner = get_user_model().objects.create_user(
            username="refund-real-owner", email="refund-real-owner@example.test",
            password="Strong-Test-Password-123!"
        )
        PatientProfile.objects.create(
            user=owner, phone=self.appointment.phone, phone_verified_at=timezone.now()
        )
        self.client.force_login(owner)
        self.assertEqual(self.client.post(url, {"amount": 300000, "reason": "بخش اول"}).status_code, 302)
        self.assertEqual(self.client.post(url, {"amount": 250000, "reason": "بخش دوم"}).status_code, 403)
        self.assertEqual(
            sum(RefundRecord.objects.filter(payment=payment).values_list("amount", flat=True)),
            300000,
        )

    def test_refund_processing_requires_admin_and_explicit_external_confirmation(self):
        payment = Payment.objects.create(
            appointment=self.appointment, mode="full", amount=250000, status="paid"
        )
        refund = RefundRecord.objects.create(payment=payment, amount=100000, reason="درخواست آزمون")
        patient = get_user_model().objects.create_user(
            username="refund-unauthorized", email="refund-unauthorized@example.test",
            password="Strong-Test-Password-123!"
        )
        self.client.force_login(patient)
        self.assertEqual(self.client.post(
            f"/finance/refunds/{refund.pk}/process/", {"action": "approve"}
        ).status_code, 403)

        self.client.force_login(self.admin)
        url = f"/finance/refunds/{refund.pk}/process/"
        self.assertEqual(self.client.post(url, {"action": "mark_refunded"}).status_code, 403)
        self.assertEqual(self.client.post(url, {
            "action": "approve", "processor_note": "تأیید مدیر"
        }).status_code, 302)
        refund.refresh_from_db()
        self.assertEqual(refund.status, "approved")
        self.assertEqual(self.client.post(url, {
            "action": "mark_refunded", "external_confirmed": "yes",
            "processor_note": "تأیید انتقال بیرونی"
        }).status_code, 302)
        refund.refresh_from_db()
        self.assertEqual(refund.status, "refunded")


class ClinicalNoteAccessTests(TestCase):
    def setUp(self):
        from django.contrib.auth.models import Group
        from booking.product_models import ClinicVisit

        User = get_user_model()
        doctor_group, _ = Group.objects.get_or_create(name="Clinic Doctor")
        reception_group, _ = Group.objects.get_or_create(name="Clinic Reception")
        self.doctor_user = User.objects.create_user(
            username="record-doctor", password="Strong-Test-Password-123!"
        )
        self.doctor_user.groups.add(doctor_group)
        self.doctor = Doctor.objects.create(
            name="پزشک پرونده", specialty="آزمون", user=self.doctor_user
        )
        self.other_user = User.objects.create_user(
            username="record-other-doctor", password="Strong-Test-Password-123!"
        )
        self.other_user.groups.add(doctor_group)
        self.other_doctor = Doctor.objects.create(
            name="پزشک ارجاع‌گیرنده", specialty="آزمون", user=self.other_user
        )
        self.reception = User.objects.create_user(
            username="record-reception", password="Strong-Test-Password-123!"
        )
        self.reception.groups.add(reception_group)
        self.patient = User.objects.create_user(
            username="record-patient", password="Strong-Test-Password-123!"
        )
        slot = Slot.objects.create(
            doctor=self.doctor, start=timezone.now() + timedelta(days=1)
        )
        self.appointment = Appointment.objects.create(
            slot=slot, patient_name="بیمار آزمایشی", phone="09121112222"
        )
        self.client = Client()

    def test_only_assigned_doctor_can_create_and_read_notes(self):
        from booking.product_models import VisitNote

        self.client.force_login(self.doctor_user)
        response = self.client.post("/doctor/", {
            "appointment": self.appointment.pk,
            "diagnosis": "یادداشت آزمون",
            "note": "محتوای محرمانه آزمون",
        })
        self.assertEqual(response.status_code, 200)
        note = VisitNote.objects.get(appointment=self.appointment)
        self.assertEqual(note.doctor, self.doctor)
        self.assertEqual(note.author, self.doctor_user)
        self.assertContains(response, "محتوای محرمانه آزمون")

        self.client.force_login(self.other_user)
        response = self.client.get("/doctor/")
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "بیمار آزمایشی")
        self.assertNotContains(response, "محتوای محرمانه آزمون")

    def test_reception_and_patient_cannot_open_doctor_workspace(self):
        for user in (self.reception, self.patient):
            self.client.force_login(user)
            self.assertEqual(self.client.get("/doctor/").status_code, 403)

    def test_referral_moves_note_access_to_receiving_doctor(self):
        from booking.product_models import ClinicVisit, VisitNote

        ClinicVisit.objects.create(
            appointment=self.appointment, referred_to=self.other_doctor
        )
        self.client.force_login(self.doctor_user)
        denied = self.client.post("/doctor/", {
            "appointment": self.appointment.pk, "note": "نباید ثبت شود",
        })
        self.assertEqual(denied.status_code, 403)
        self.assertFalse(VisitNote.objects.filter(appointment=self.appointment).exists())

        self.client.force_login(self.other_user)
        allowed = self.client.post("/doctor/", {
            "appointment": self.appointment.pk, "note": "یادداشت پزشک ارجاع‌گیرنده",
        })
        self.assertEqual(allowed.status_code, 200)
        note = VisitNote.objects.get(appointment=self.appointment)
        self.assertEqual(note.doctor, self.other_doctor)

    def test_finalized_visit_rejects_another_note(self):
        from booking.product_models import ClinicVisit, VisitNote

        self.client.force_login(self.doctor_user)
        response = self.client.post("/doctor/", {
            "appointment": self.appointment.pk,
            "note": "یادداشت نهایی",
            "is_final": "yes",
        })
        self.assertEqual(response.status_code, 200)
        visit = ClinicVisit.objects.get(appointment=self.appointment)
        self.assertEqual(visit.status, "completed")
        self.assertEqual(VisitNote.objects.filter(appointment=self.appointment).count(), 1)

        self.client.post("/doctor/", {
            "appointment": self.appointment.pk, "note": "تلاش برای ثبت دوباره",
        })
        self.assertEqual(VisitNote.objects.filter(appointment=self.appointment).count(), 1)
