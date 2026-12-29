import json
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .launch_payments import GatewayError, request_appointment_payment
from .models import Appointment, AuditEvent, Doctor, Payment, Slot


class AppointmentZarinpalPaymentTests(TestCase):
    def setUp(self):
        doctor = Doctor.objects.create(name="پزشک پرداخت", specialty="عمومی")
        self.slot = Slot.objects.create(
            doctor=doctor,
            start=timezone.now() + timedelta(days=1),
        )

    def booking_payload(self):
        return json.dumps({
            "slot": self.slot.pk,
            "name": "بیمار پرداخت",
            "phone": "09120000000",
            "visit": "inperson",
            "payment_mode": "full",
            "privacy_consent": True,
        })

    @override_settings(PAYMENT_TEST_MODE=False, ZARINPAL_MERCHANT_ID="merchant-test")
    @patch("booking.views.request_appointment_payment", return_value="https://www.zarinpal.com/pg/StartPay/A000START")
    def test_booking_starts_zarinpal_checkout_when_configured(self, start_payment):
        response = self.client.post(
            reverse("book"),
            self.booking_payload(),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["checkout_url"], "https://www.zarinpal.com/pg/StartPay/A000START")
        payment = Payment.objects.get(appointment_id=response.json()["id"])
        self.assertEqual(payment.provider, "zarinpal")
        self.assertEqual(payment.status, "pending")
        start_payment.assert_called_once()
        self.assertIn("payment_zarinpal_callback", start_payment.call_args.args[1])

    @override_settings(PAYMENT_TEST_MODE=False, ZARINPAL_MERCHANT_ID="merchant-test")
    @patch("booking.views.request_appointment_payment", side_effect=GatewayError("gateway unavailable"))
    def test_gateway_initialization_failure_fails_payment_and_releases_slot(self, start_payment):
        response = self.client.post(
            reverse("book"),
            self.booking_payload(),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 503)
        appointment = Appointment.objects.get(phone="09120000000")
        payment = Payment.objects.get(appointment=appointment)
        self.assertTrue(appointment.cancelled)
        self.assertEqual(payment.provider, "zarinpal")
        self.assertEqual(payment.status, "failed")
        self.assertTrue(AuditEvent.objects.filter(action="payment_failed", payment=payment).exists())

    @override_settings(PAYMENT_TEST_MODE=False, ZARINPAL_MERCHANT_ID="")
    def test_missing_gateway_credentials_keeps_explicit_manual_payment_flow(self):
        response = self.client.post(
            reverse("book"),
            self.booking_payload(),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["checkout_url"])
        payment = Payment.objects.get(appointment_id=response.json()["id"])
        self.assertEqual(payment.provider, "manual")
        self.assertEqual(payment.status, "pending")

    @override_settings(PAYMENT_TEST_MODE=False, ZARINPAL_MERCHANT_ID="merchant-test")
    @patch("booking.views.verify_payment", return_value={"paid": True, "code": 100, "ref_id": "987654321"})
    def test_callback_marks_payment_paid_only_after_server_verification(self, verify):
        appointment = Appointment.objects.create(
            slot=self.slot,
            patient_name="بیمار پرداخت",
            phone="09120000000",
            visit_type="inperson",
        )
        payment = Payment.objects.create(
            appointment=appointment,
            mode="full",
            amount=500000,
            provider="zarinpal",
            authority="A000SUCCESS",
        )
        response = self.client.get(
            reverse("payment_zarinpal_callback", args=[payment.reference]),
            {"Authority": "A000SUCCESS", "Status": "OK"},
        )
        self.assertEqual(response.status_code, 200)
        verify.assert_called_once()
        payment.refresh_from_db()
        self.assertEqual(payment.status, "paid")
        self.assertEqual(payment.gateway_ref, "987654321")
        self.assertIsNotNone(payment.gateway_verified_at)
        self.assertTrue(AuditEvent.objects.filter(action="payment_paid", payment=payment).exists())
        self.assertEqual(response["Referrer-Policy"], "no-referrer")
        self.assertIn("no-store", response["Cache-Control"])

    def test_callback_rejects_mismatched_authority_without_changing_payment(self):
        appointment = Appointment.objects.create(
            slot=self.slot,
            patient_name="بیمار پرداخت",
            phone="09120000000",
            visit_type="inperson",
        )
        payment = Payment.objects.create(
            appointment=appointment,
            mode="full",
            amount=500000,
            provider="zarinpal",
            authority="A000EXPECTED",
        )
        response = self.client.get(
            reverse("payment_zarinpal_callback", args=[payment.reference]),
            {"Authority": "A000OTHER", "Status": "OK"},
        )
        self.assertEqual(response.status_code, 400)
        payment.refresh_from_db()
        appointment.refresh_from_db()
        self.assertEqual(payment.status, "pending")
        self.assertFalse(appointment.cancelled)

    def test_non_success_callback_fails_payment_and_cancels_booking(self):
        appointment = Appointment.objects.create(
            slot=self.slot,
            patient_name="بیمار پرداخت",
            phone="09120000000",
            visit_type="inperson",
        )
        payment = Payment.objects.create(
            appointment=appointment,
            mode="full",
            amount=500000,
            provider="zarinpal",
            authority="A000DECLINED",
        )
        response = self.client.get(
            reverse("payment_zarinpal_callback", args=[payment.reference]),
            {"Authority": "A000DECLINED", "Status": "NOK"},
        )
        self.assertEqual(response.status_code, 200)
        payment.refresh_from_db()
        appointment.refresh_from_db()
        self.assertEqual(payment.status, "failed")
        self.assertTrue(appointment.cancelled)

    @patch("booking.views.verify_payment", side_effect=GatewayError("verification unavailable"))
    def test_verification_outage_keeps_payment_pending_for_reconciliation(self, verify):
        appointment = Appointment.objects.create(
            slot=self.slot,
            patient_name="بیمار پرداخت",
            phone="09120000000",
            visit_type="inperson",
        )
        payment = Payment.objects.create(
            appointment=appointment,
            mode="full",
            amount=500000,
            provider="zarinpal",
            authority="A000VERIFY",
        )
        response = self.client.get(
            reverse("payment_zarinpal_callback", args=[payment.reference]),
            {"Authority": "A000VERIFY", "Status": "OK"},
        )
        self.assertEqual(response.status_code, 503)
        verify.assert_called_once()
        payment.refresh_from_db()
        appointment.refresh_from_db()
        self.assertEqual(payment.status, "pending")
        self.assertFalse(appointment.cancelled)

    @override_settings(ZARINPAL_MERCHANT_ID="merchant-test", ZARINPAL_SANDBOX=True)
    @patch("booking.launch_payments._post_json", return_value={"data": {"code": 100, "authority": "A000REQUEST"}})
    def test_gateway_helper_saves_authority_and_uses_sandbox_checkout(self, post_json):
        appointment = Appointment.objects.create(
            slot=self.slot,
            patient_name="بیمار پرداخت",
            phone="09120000000",
            visit_type="inperson",
        )
        payment = Payment.objects.create(
            appointment=appointment,
            mode="full",
            amount=500000,
        )
        url = request_appointment_payment(
            payment,
            "https://clinic.example.test/payment/callback/",
            appointment,
        )
        self.assertEqual(url, "https://sandbox.zarinpal.com/pg/StartPay/A000REQUEST")
        payment.refresh_from_db()
        self.assertEqual(payment.provider, "zarinpal")
        self.assertEqual(payment.authority, "A000REQUEST")
        payload = post_json.call_args.args[1]
        self.assertEqual(payload["amount"], 500000)
        self.assertEqual(payload["metadata"]["mobile"], "09120000000")
