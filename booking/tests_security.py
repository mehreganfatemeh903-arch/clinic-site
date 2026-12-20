import json
from datetime import timedelta
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from .models import Doctor, Slot, Appointment, Payment

@override_settings(PAYMENT_TEST_MODE=True, PAYMENT_DEPOSIT_AMOUNT=150000, PAYMENT_FULL_AMOUNT=500000)
class RequestSecurityTests(TestCase):
    def setUp(self):
        cache.clear()
        self.doctor = Doctor.objects.create(name="Security Test", specialty="General")
        self.slot = Slot.objects.create(doctor=self.doctor, start=timezone.now() + timedelta(days=1))

    def test_security_headers_are_present(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Frame-Options"], "DENY")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertIn("frame-ancestors 'none'", response["Content-Security-Policy"])

    def test_booking_body_limit(self):
        response = self.client.post("/api/book/", data=" " * (16 * 1024 + 1), content_type="application/json")
        self.assertEqual(response.status_code, 413)

    def test_booking_rate_limit(self):
        payload = json.dumps({"slot": self.slot.id, "name": "Patient", "phone": "09120000000", "visit": "video"})
        responses = [self.client.post("/api/book/", payload, content_type="application/json") for _ in range(9)]
        self.assertEqual(responses[-1].status_code, 429)

    def test_payment_pages_are_not_cacheable(self):
        appointment = Appointment.objects.create(slot=self.slot, patient_name="Patient", phone="09120000000", visit_type="video")
        payment = Payment.objects.create(appointment=appointment, mode="full", amount=500000)
        response = self.client.get(f"/payment/mock/{payment.reference}/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(response["Referrer-Policy"], "no-referrer")
