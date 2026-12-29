import json
from datetime import timedelta
from django.core.cache import cache
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.test import Client, TestCase, override_settings
from django.utils import timezone
from .models import Doctor, Slot, Appointment, Payment

@override_settings(PAYMENT_TEST_MODE=True, PAYMENT_DEPOSIT_AMOUNT=150000, PAYMENT_FULL_AMOUNT=500000)
class RequestSecurityTests(TestCase):
    def setUp(self):
        cache.clear()
        self.doctor = Doctor.objects.create(name="Security Test", specialty="General")
        self.slot = Slot.objects.create(doctor=self.doctor, start=timezone.now() + timedelta(days=1))

    def test_staff_password_policy_rejects_common_and_numeric_passwords(self):
        for password in ("password", "123456789012"):
            with self.subTest(password=password):
                with self.assertRaises(ValidationError):
                    validate_password(password)

    def test_staff_password_policy_accepts_a_long_unique_password(self):
        validate_password("A-long-unique-phrase!2026")

    def test_health_endpoint_checks_database_and_cache(self):
        response = self.client.get("/healthz/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        self.assertIn("no-store", response["Cache-Control"])

    def test_static_assets_use_absolute_urls_on_nested_pages(self):
        response = self.client.get("/")
        self.assertContains(response, 'href="/static/booking/app.css?v=')

    def test_security_headers_are_present(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Frame-Options"], "DENY")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertIn("frame-ancestors 'none'", response["Content-Security-Policy"])

    def test_private_and_tokenized_routes_send_noindex_header(self):
        for path in (
            "/admin/login/", "/accounts/login/", "/staff/", "/doctor/",
            "/patient/", "/finance/", "/reports/analytics/",
            "/appointment/manage/00000000-0000-0000-0000-000000000000/",
            "/payment/mock/00000000-0000-0000-0000-000000000000/",
            "/setup/invoice/00000000-0000-0000-0000-000000000000/",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.get("X-Robots-Tag"), "noindex, nofollow, noarchive")

    def test_booking_body_limit(self):
        response = self.client.post("/api/book/", data=" " * (16 * 1024 + 1), content_type="application/json")
        self.assertEqual(response.status_code, 413)

    def test_booking_rate_limit(self):
        payload = json.dumps({"slot": self.slot.id, "name": "Patient", "phone": "09120000000", "visit": "video"})
        responses = [self.client.post("/api/book/", payload, content_type="application/json") for _ in range(9)]
        self.assertEqual(responses[-1].status_code, 429)

    @override_settings(SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https"))
    def test_proxy_rate_limit_uses_trusted_proxy_appended_client_ip(self):
        payload = json.dumps({
            "slot": self.slot.id,
            "name": "Patient",
            "phone": "09120000000",
            "visit": "video",
        })
        for _ in range(8):
            self.client.post(
                "/api/book/",
                payload,
                content_type="application/json",
                HTTP_X_FORWARDED_FOR="203.0.113.99, 198.51.100.55",
            )
        limited = self.client.post(
            "/api/book/",
            payload,
            content_type="application/json",
            HTTP_X_FORWARDED_FOR="192.0.2.123, 198.51.100.55",
        )
        self.assertEqual(limited.status_code, 429)

        # A different address appended by the trusted proxy has an independent bucket,
        # even though all requests share Caddy's REMOTE_ADDR inside the container network.
        other_client = self.client.post(
            "/api/book/",
            payload,
            content_type="application/json",
            HTTP_X_FORWARDED_FOR="203.0.113.99, 198.51.100.56",
        )
        self.assertNotEqual(other_client.status_code, 429)

    def test_payment_pages_are_not_cacheable(self):
        appointment = Appointment.objects.create(slot=self.slot, patient_name="Patient", phone="09120000000", visit_type="video")
        payment = Payment.objects.create(appointment=appointment, mode="full", amount=500000)
        response = self.client.get(f"/payment/mock/{payment.reference}/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(response["Referrer-Policy"], "no-referrer")

    def test_staff_login_is_rate_limited(self):
        responses = [
            self.client.post("/accounts/login/", {"username": "unknown", "password": "wrong"})
            for _ in range(11)
        ]
        self.assertEqual(responses[-1].status_code, 429)

    def test_password_reset_submission_is_rate_limited(self):
        responses = [
            self.client.post("/accounts/password_reset/", {"email": "unknown@example.test"})
            for _ in range(11)
        ]
        self.assertEqual(responses[-1].status_code, 429)

    def test_mock_payment_post_requires_csrf_token(self):
        appointment = Appointment.objects.create(
            slot=self.slot, patient_name="Patient", phone="09120000000", visit_type="video"
        )
        payment = Payment.objects.create(appointment=appointment, mode="full", amount=500000)
        client = Client(enforce_csrf_checks=True)
        response = client.post(
            f"/payment/mock/{payment.reference}/result/", {"action": "success"}
        )
        self.assertEqual(response.status_code, 403)
        payment.refresh_from_db()
        self.assertEqual(payment.status, "pending")

    def test_mock_payment_rejects_null_origin_even_with_csrf_token(self):
        appointment = Appointment.objects.create(
            slot=self.slot, patient_name="Patient", phone="09120000000", visit_type="video"
        )
        payment = Payment.objects.create(appointment=appointment, mode="full", amount=500000)
        client = Client(enforce_csrf_checks=True)
        client.get(f"/payment/mock/{payment.reference}/")
        token = client.cookies["csrftoken"].value
        response = client.post(
            f"/payment/mock/{payment.reference}/result/",
            {"action": "success"},
            HTTP_ORIGIN="null", HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(response.status_code, 403)
        payment.refresh_from_db()
        self.assertEqual(payment.status, "pending")
