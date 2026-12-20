import json
from datetime import timedelta
from django.test import TestCase, override_settings
from django.utils import timezone
from .models import Appointment, Doctor, Payment, Slot


@override_settings(PAYMENT_TEST_MODE=True, PAYMENT_DEPOSIT_AMOUNT=150000, PAYMENT_FULL_AMOUNT=500000)
class TestPaymentFlow(TestCase):
    def setUp(self):
        doctor = Doctor.objects.create(name="پزشک تست", specialty="تست")
        self.slot = Slot.objects.create(doctor=doctor, start=timezone.now() + timedelta(days=1))

    def test_booking_creates_payment_and_checkout(self):
        response = self.client.post("/api/book/", json.dumps({
            "slot": self.slot.id, "name": "بیمار تست", "phone": "09120000000",
            "visit": "video", "payment_mode": "deposit"
        }), content_type="application/json")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        payment = Payment.objects.get(appointment_id=body["id"])
        self.assertEqual(payment.mode, "deposit")
        self.assertEqual(payment.amount, 150000)
        self.assertEqual(body["checkout_url"], f"/payment/mock/{payment.reference}/")

    def test_mock_payment_success_and_idempotency(self):
        appointment = Appointment.objects.create(slot=self.slot, patient_name="بیمار", phone="09120000000", visit_type="video")
        payment = Payment.objects.create(appointment=appointment, mode="full", amount=500000)
        url = f"/payment/mock/{payment.reference}/result/"
        first = self.client.post(url, {"action": "success"})
        self.assertEqual(first.status_code, 200)
        payment.refresh_from_db()
        self.assertEqual(payment.status, "paid")
        second = self.client.post(url, {"action": "fail"})
        payment.refresh_from_db()
        self.assertEqual(payment.status, "paid")
        self.assertEqual(second.status_code, 200)

    def test_mock_payment_failure(self):
        appointment = Appointment.objects.create(slot=self.slot, patient_name="بیمار", phone="09120000000", visit_type="video")
        payment = Payment.objects.create(appointment=appointment, mode="deposit", amount=150000)
        response = self.client.post(f"/payment/mock/{payment.reference}/result/", {"action": "fail"})
        self.assertEqual(response.status_code, 200)
        payment.refresh_from_db()
        self.assertEqual(payment.status, "failed")
        appointment = payment.appointment
        appointment.refresh_from_db()
        self.assertTrue(appointment.cancelled)
