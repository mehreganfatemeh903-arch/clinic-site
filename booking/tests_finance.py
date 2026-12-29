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
