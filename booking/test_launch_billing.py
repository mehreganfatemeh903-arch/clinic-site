from unittest.mock import patch
from django.test import TestCase, override_settings
from django.urls import reverse

from .launch_models import LaunchInvoice, LaunchPayment


class LaunchInvoiceTests(TestCase):
    def setUp(self):
        self.invoice = LaunchInvoice.objects.create(
            customer_name="مشتری آزمایشی",
            customer_phone="09120000000",
            domain_name="example.ir",
            domain_amount=500000,
            hosting_amount=1200000,
            ssl_amount=100000,
            setup_amount=800000,
        )

    def test_invoice_total_is_sum_of_cost_items(self):
        self.assertEqual(self.invoice.total_amount, 2600000)

    def test_public_invoice_shows_itemized_setup_costs(self):
        response = self.client.get(reverse("launch_invoice", args=[self.invoice.public_token]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "ثبت یا تمدید دامنه")
        self.assertContains(response, "خرید هاست و فضای میزبانی")
        self.assertContains(response, "2600000")

    def test_draft_invoice_is_not_publicly_accessible(self):
        self.invoice.status = "draft"
        self.invoice.save(update_fields=["status"])
        response = self.client.get(reverse("launch_invoice", args=[self.invoice.public_token]))
        self.assertEqual(response.status_code, 404)

    def test_cancelled_invoice_cannot_be_paid(self):
        self.invoice.status = "cancelled"
        self.invoice.save(update_fields=["status"])
        response = self.client.post(reverse("launch_invoice_pay", args=[self.invoice.public_token]))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.invoice.payments.count(), 0)

    def test_repeated_pay_request_reuses_existing_gateway_authority(self):
        LaunchPayment.objects.create(invoice=self.invoice, amount=self.invoice.total_amount, authority="A000REUSE")
        response = self.client.post(reverse("launch_invoice_pay", args=[self.invoice.public_token]))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].endswith("/pg/StartPay/A000REUSE"))
        self.assertEqual(self.invoice.payments.count(), 1)

    def test_parallel_payment_initialization_is_not_duplicated(self):
        LaunchPayment.objects.create(invoice=self.invoice, amount=self.invoice.total_amount)
        response = self.client.post(reverse("launch_invoice_pay", args=[self.invoice.public_token]))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.invoice.payments.count(), 1)

    @override_settings(ZARINPAL_MERCHANT_ID="")
    def test_missing_gateway_credentials_fail_closed_without_marking_invoice_paid(self):
        response = self.client.post(reverse("launch_invoice_pay", args=[self.invoice.public_token]))
        self.assertEqual(response.status_code, 503)
        payment = self.invoice.payments.get()
        self.assertEqual(payment.status, "failed")
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, "issued")

    def test_gateway_callback_failure_does_not_mark_invoice_paid(self):
        payment = LaunchPayment.objects.create(invoice=self.invoice, amount=self.invoice.total_amount, authority="A000TEST")
        response = self.client.get(reverse("launch_invoice_callback", args=[self.invoice.public_token]), {"Authority": "A000TEST", "Status": "NOK"})
        self.assertEqual(response.status_code, 200)
        payment.refresh_from_db()
        self.invoice.refresh_from_db()
        self.assertEqual(payment.status, "failed")
        self.assertEqual(self.invoice.status, "issued")

    @patch("booking.launch_views.verify_payment", return_value={"paid": True, "code": 100, "ref_id": "987654321"})
    def test_successful_callback_verifies_gateway_then_marks_invoice_paid(self, verify):
        payment = LaunchPayment.objects.create(invoice=self.invoice, amount=self.invoice.total_amount, authority="A000SUCCESS")
        response = self.client.get(reverse("launch_invoice_callback", args=[self.invoice.public_token]), {"Authority": "A000SUCCESS", "Status": "OK"})
        self.assertEqual(response.status_code, 200)
        verify.assert_called_once()
        payment.refresh_from_db()
        self.invoice.refresh_from_db()
        self.assertEqual(payment.status, "paid")
        self.assertEqual(payment.ref_id, "987654321")
        self.assertEqual(self.invoice.status, "paid")
        self.assertIsNotNone(self.invoice.paid_at)
