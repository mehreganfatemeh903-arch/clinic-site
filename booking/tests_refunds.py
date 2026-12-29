from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from booking.models import Appointment, Doctor, Payment, Slot
from booking.product_models import PatientInvoice, RefundRecord


class RefundProcessingTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            username="refund-admin",
            email="refund-admin@example.test",
            password="Strong-refund-admin-password-2026!",
        )
        self.client.force_login(self.admin)
        doctor = Doctor.objects.create(name="پزشک مالی", specialty="آزمون")
        slot = Slot.objects.create(
            doctor=doctor,
            start=timezone.now() + timedelta(days=2),
        )
        appointment = Appointment.objects.create(
            slot=slot,
            patient_name="بیمار مالی",
            phone="09120000000",
            visit_type="inperson",
        )
        self.invoice = PatientInvoice.objects.create(
            appointment=appointment,
            subtotal=1000,
            discount=0,
            status="issued",
        )
        self.payment = Payment.objects.create(
            appointment=appointment,
            invoice=self.invoice,
            mode="full",
            amount=1000,
            status="paid",
            paid_at=timezone.now(),
        )
        self.first = RefundRecord.objects.create(
            payment=self.payment,
            amount=400,
            reason="درخواست اول",
        )
        self.second = RefundRecord.objects.create(
            payment=self.payment,
            amount=600,
            reason="درخواست دوم",
        )

    def process(self, refund, action, **extra):
        return self.client.post(
            reverse("process_refund", args=[refund.pk]),
            {"action": action, **extra},
        )

    def test_partial_and_full_refunds_recalculate_invoice_net_paid_amount(self):
        self.assertEqual(self.invoice.paid_amount, 1000)
        self.assertEqual(self.invoice.status, "issued")

        self.assertEqual(self.process(self.first, "approve").status_code, 302)
        self.assertEqual(self.process(self.second, "approve").status_code, 302)

        # An approval is not proof that money was transferred.
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.paid_amount, 1000)

        self.assertEqual(
            self.process(self.first, "mark_refunded", external_confirmed="yes").status_code,
            302,
        )
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.paid_amount, 600)
        self.assertEqual(self.invoice.status, "part_paid")

        self.assertEqual(
            self.process(self.second, "mark_refunded", external_confirmed="yes").status_code,
            302,
        )
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.paid_amount, 0)
        self.assertEqual(self.invoice.status, "issued")

    def test_refund_cannot_be_marked_complete_before_approval_and_confirmation(self):
        response = self.process(self.first, "mark_refunded", external_confirmed="yes")
        self.assertEqual(response.status_code, 403)
        self.first.refresh_from_db()
        self.assertEqual(self.first.status, "requested")

        response = self.process(self.first, "approve")
        self.assertEqual(response.status_code, 302)
        response = self.process(self.first, "mark_refunded")
        self.assertEqual(response.status_code, 403)
        self.first.refresh_from_db()
        self.assertEqual(self.first.status, "approved")

    def test_non_admin_cannot_process_refunds(self):
        User = get_user_model()
        patient = User.objects.create_user(
            username="refund-patient",
            password="Strong-refund-patient-password-2026!",
        )
        self.client.force_login(patient)
        response = self.process(self.first, "approve")
        self.assertEqual(response.status_code, 403)
        self.first.refresh_from_db()
        self.assertEqual(self.first.status, "requested")
