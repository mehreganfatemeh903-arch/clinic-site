import json
from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from .models import Appointment, Doctor, Payment, Slot
from .product_models import NotificationOutbox


@override_settings(
    PAYMENT_TEST_MODE=True,
    PAYMENT_DEPOSIT_AMOUNT=150000,
    PAYMENT_FULL_AMOUNT=500000,
    JITSI_ENABLED=True,
)
class TestPaymentFlow(TestCase):
    def setUp(self):
        cache.clear()
        # Give each test method an isolated client IP so shared rate-limit
        # state from other test classes cannot affect payment assertions.
        test_ip = (sum(ord(ch) for ch in self._testMethodName) % 200) + 1
        self.client.defaults["REMOTE_ADDR"] = f"198.51.100.{test_ip}"
        doctor = Doctor.objects.create(name="Test Doctor", specialty="General")
        self.slot = Slot.objects.create(
            doctor=doctor,
            start=timezone.now() + timedelta(days=1),
        )

    def booking_payload(self):
        return {
            "slot": self.slot.id,
            "name": "Test Patient",
            "phone": "09120000000",
            "visit": "video",
            "payment_mode": "deposit",
            "privacy_consent": True,
        }

    def create_payment(self, cancelled=False):
        appointment = Appointment.objects.create(
            slot=self.slot,
            patient_name="Test Patient",
            phone="09120000000",
            visit_type="video",
            cancelled=cancelled,
        )
        payment = Payment.objects.create(
            appointment=appointment,
            mode="full",
            amount=500000,
        )
        return appointment, payment

    def test_booking_creates_payment_and_checkout(self):
        response = self.client.post(
            "/api/book/",
            json.dumps(self.booking_payload()),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        payment = Payment.objects.get(appointment_id=body["id"])
        self.assertEqual(payment.mode, "deposit")
        self.assertEqual(payment.amount, 150000)
        self.assertEqual(
            body["checkout_url"],
            f"/payment/mock/{payment.reference}/",
        )

    @override_settings(PAYMENT_TEST_MODE=False)
    def test_booking_succeeds_without_paid_gateway_and_stays_pending(self):
        response = self.client.post(
            "/api/book/",
            json.dumps(self.booking_payload()),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertIsNone(body["checkout_url"])
        self.assertFalse(body["payment_test_mode"])
        self.assertEqual(body["payment_status"], "pending")
        appointment = Appointment.objects.get(pk=body["id"])
        payment = Payment.objects.get(appointment=appointment)
        self.assertEqual(payment.status, "pending")
        self.assertEqual(body["manage_url"], f"/appointment/manage/{appointment.manage_token}/")

    def test_mock_payment_success_is_idempotent(self):
        appointment, payment = self.create_payment()
        url = f"/payment/mock/{payment.reference}/result/"

        first = self.client.post(url, {"action": "success"})
        self.assertEqual(first.status_code, 303)
        self.assertEqual(first["Location"], f"/payment/mock/{payment.reference}/")
        result_page = self.client.get(first["Location"])
        self.assertEqual(result_page.status_code, 200)
        self.assertContains(result_page, "پرداخت آزمایشی موفق بود")
        payment.refresh_from_db()
        self.assertEqual(payment.status, "paid")
        self.assertIsNotNone(payment.paid_at)
        self.assertTrue(NotificationOutbox.objects.filter(recipient=appointment.phone, body__contains="پرداخت").exists())

        second = self.client.post(url, {"action": "fail"})
        self.assertEqual(second.status_code, 303)
        self.assertEqual(second["Location"], f"/payment/mock/{payment.reference}/")
        payment.refresh_from_db()
        appointment.refresh_from_db()
        self.assertEqual(payment.status, "paid")
        self.assertFalse(appointment.cancelled)

    def test_mock_payment_failure_cancels_appointment(self):
        appointment, payment = self.create_payment()
        response = self.client.post(
            f"/payment/mock/{payment.reference}/result/",
            {"action": "fail"},
        )
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response["Location"], f"/payment/mock/{payment.reference}/")
        result_page = self.client.get(response["Location"])
        self.assertEqual(result_page.status_code, 200)
        self.assertContains(result_page, "پرداخت ناموفق بود")
        payment.refresh_from_db()
        appointment.refresh_from_db()
        self.assertEqual(payment.status, "failed")
        self.assertTrue(appointment.cancelled)

    def test_cancelled_appointment_cannot_be_paid(self):
        appointment, payment = self.create_payment(cancelled=True)
        response = self.client.post(
            f"/payment/mock/{payment.reference}/result/",
            {"action": "success"},
        )
        self.assertEqual(response.status_code, 409)
        payment.refresh_from_db()
        self.assertEqual(payment.status, "pending")

    @override_settings(PAYMENT_TEST_MODE=False)
    def test_mock_gateway_pages_are_disabled(self):
        appointment, payment = self.create_payment()
        checkout = self.client.get(f"/payment/mock/{payment.reference}/")
        result = self.client.post(
            f"/payment/mock/{payment.reference}/result/",
            {"action": "success"},
        )
        self.assertEqual(checkout.status_code, 404)
        self.assertEqual(result.status_code, 404)
        payment.refresh_from_db()
        self.assertEqual(payment.status, "pending")
