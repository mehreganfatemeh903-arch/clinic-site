from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import AuditEvent
from .product_models import PatientPhoneVerificationCode, PatientProfile
from .sms_provider import SmsProviderError, send_verification_code


User = get_user_model()


class PatientPhoneOtpTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="otp-patient",
            password="Strong-test-password-2026!",
        )
        self.profile = PatientProfile.objects.create(
            user=self.user,
            phone="09120000000",
        )
        self.client.force_login(self.user)

    def otp_url(self):
        return reverse("patient_phone_verification")

    def post_otp(self, data, ip="198.51.100.10"):
        return self.client.post(self.otp_url(), data, REMOTE_ADDR=ip)

    @override_settings(
        KAVENEGAR_API_KEY="test-api-key",
        KAVENEGAR_VERIFY_TEMPLATE="patient-verify",
    )
    @patch("booking.product_views.send_verification_code")
    def test_patient_can_receive_and_verify_one_time_code(self, send_code):
        response = self.post_otp({"action": "send_code"}, "198.51.100.11")
        self.assertEqual(response.status_code, 200)
        send_code.assert_called_once()
        sent_phone, sent_code = send_code.call_args.args
        self.assertEqual(sent_phone, self.profile.phone)
        self.assertEqual(len(sent_code), 6)
        self.assertTrue(sent_code.isdigit())

        record = PatientPhoneVerificationCode.objects.get(profile=self.profile)
        self.assertIsNone(record.consumed_at)
        self.assertGreater(record.expires_at, timezone.now())

        response = self.post_otp({
            "action": "verify_code",
            "code": sent_code,
        }, "198.51.100.11")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("patient_portal"))
        self.profile.refresh_from_db()
        record.refresh_from_db()
        self.assertIsNotNone(self.profile.phone_verified_at)
        self.assertIsNotNone(record.consumed_at)
        self.assertTrue(AuditEvent.objects.filter(
            action="patient_phone_verified",
            actor_label=self.user.username,
        ).exists())
        portal = self.client.get(reverse("patient_portal"))
        self.assertEqual(portal.status_code, 200)

    @override_settings(
        KAVENEGAR_API_KEY="test-api-key",
        KAVENEGAR_VERIFY_TEMPLATE="patient-verify",
    )
    @patch("booking.product_views.send_verification_code")
    def test_wrong_code_increments_attempt_count_without_verifying_phone(self, send_code):
        self.post_otp({"action": "send_code"}, "198.51.100.12")
        record = PatientPhoneVerificationCode.objects.get(profile=self.profile)
        response = self.post_otp({
            "action": "verify_code",
            "code": "000000",
        }, "198.51.100.12")
        self.assertEqual(response.status_code, 400)
        record.refresh_from_db()
        self.assertEqual(record.attempts, 1)
        self.assertIsNone(record.consumed_at)
        self.profile.refresh_from_db()
        self.assertIsNone(self.profile.phone_verified_at)

    @override_settings(
        KAVENEGAR_API_KEY="test-api-key",
        KAVENEGAR_VERIFY_TEMPLATE="patient-verify",
    )
    @patch("booking.product_views.send_verification_code")
    def test_code_sent_to_old_phone_cannot_verify_a_changed_profile_phone(self, send_code):
        self.post_otp({"action": "send_code"}, "198.51.100.15")
        old_code = send_code.call_args.args[1]
        self.profile.phone = "09120000001"
        self.profile.save(update_fields=["phone"])
        response = self.post_otp({
            "action": "verify_code",
            "code": old_code,
        }, "198.51.100.13")
        self.assertEqual(response.status_code, 400)
        self.profile.refresh_from_db()
        self.assertIsNone(self.profile.phone_verified_at)

    def test_changing_profile_phone_clears_previous_verification_even_with_update_fields(self):
        self.profile.phone_verified_at = timezone.now()
        self.profile.save(update_fields=["phone_verified_at"])
        self.profile.phone = "09120000001"
        self.profile.save(update_fields=["phone"])
        self.profile.refresh_from_db()
        self.assertIsNone(self.profile.phone_verified_at)

    @override_settings(
        KAVENEGAR_API_KEY="test-api-key",
        KAVENEGAR_VERIFY_TEMPLATE="patient-verify",
    )
    @patch("booking.product_views.send_verification_code")
    def test_new_otp_consumes_previous_active_code(self, send_code):
        self.post_otp({"action": "send_code"}, "198.51.100.18")
        first = PatientPhoneVerificationCode.objects.get(profile=self.profile)
        self.post_otp({"action": "send_code"}, "198.51.100.19")
        first.refresh_from_db()
        self.assertIsNotNone(first.consumed_at)
        self.assertEqual(
            PatientPhoneVerificationCode.objects.filter(
                profile=self.profile, consumed_at__isnull=True
            ).count(),
            1,
        )

    def test_expired_code_cannot_verify_phone(self):
        PatientPhoneVerificationCode.objects.create(
            profile=self.profile,
            phone=self.profile.phone,
            code_hash=make_password("123456"),
            expires_at=timezone.now() - timedelta(seconds=1),
        )
        response = self.post_otp({
            "action": "verify_code",
            "code": "123456",
        }, "198.51.100.14")
        self.assertEqual(response.status_code, 400)
        self.profile.refresh_from_db()
        self.assertIsNone(self.profile.phone_verified_at)

    @override_settings(
        KAVENEGAR_API_KEY="test-api-key",
        KAVENEGAR_VERIFY_TEMPLATE="patient-verify",
    )
    @patch("booking.product_views.send_verification_code")
    def test_otp_send_is_limited_to_three_per_fifteen_minutes(self, send_code):
        for _ in range(3):
            response = self.post_otp({"action": "send_code"}, "198.51.100.16")
            self.assertEqual(response.status_code, 200)
        response = self.post_otp({"action": "send_code"}, "198.51.100.17")
        self.assertEqual(response.status_code, 429)
        self.assertEqual(send_code.call_count, 3)
        self.assertEqual(PatientPhoneVerificationCode.objects.filter(profile=self.profile).count(), 3)

    def test_otp_is_consumed_after_five_wrong_attempts(self):
        record = PatientPhoneVerificationCode.objects.create(
            profile=self.profile,
            phone=self.profile.phone,
            code_hash=make_password("123456"),
            expires_at=timezone.now() + timedelta(minutes=5),
        )
        for attempt in range(5):
            response = self.post_otp({
                "action": "verify_code",
                "code": "000000",
            }, f"198.51.100.{30 + attempt}")
            self.assertEqual(response.status_code, 400)
        record.refresh_from_db()
        self.assertEqual(record.attempts, 5)
        self.assertIsNotNone(record.consumed_at)
        response = self.post_otp({
            "action": "verify_code",
            "code": "123456",
        }, "198.51.100.39")
        self.assertEqual(response.status_code, 400)
        self.profile.refresh_from_db()
        self.assertIsNone(self.profile.phone_verified_at)

    @override_settings(KAVENEGAR_API_KEY="", KAVENEGAR_VERIFY_TEMPLATE="")
    def test_otp_is_not_claimed_available_without_provider_credentials(self):
        response = self.client.get(self.otp_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "ارسال خودکار کد هنوز برای این مرکز پیکربندی نشده است")
        response = self.client.post(self.otp_url(), {"action": "send_code"})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(PatientPhoneVerificationCode.objects.count(), 0)

    @override_settings(
        KAVENEGAR_API_KEY="test-api-key",
        KAVENEGAR_VERIFY_TEMPLATE="patient-verify",
    )
    @patch("booking.product_views.send_verification_code", side_effect=SmsProviderError("provider unavailable"))
    def test_failed_otp_delivery_invalidates_unsent_code(self, send_code):
        response = self.client.post(self.otp_url(), {"action": "send_code"})
        self.assertEqual(response.status_code, 503)
        record = PatientPhoneVerificationCode.objects.get(profile=self.profile)
        self.assertIsNotNone(record.consumed_at)
        self.profile.refresh_from_db()
        self.assertIsNone(self.profile.phone_verified_at)


class KavenegarVerifyLookupTests(TestCase):
    @override_settings(
        KAVENEGAR_API_KEY="secret-test-key",
        KAVENEGAR_VERIFY_TEMPLATE="patient-verify",
        KAVENEGAR_TIMEOUT=9,
    )
    @patch("booking.sms_provider.urlopen")
    def test_verify_lookup_uses_server_side_template_and_otp(self, urlopen_mock):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = (
            b'{"return":{"status":200,"message":"OK"},"entries":{"messageid":123}}'
        )
        urlopen_mock.return_value = response

        result = send_verification_code("۰۹۱۲۳۴۵۶۷۸۹", "123456")

        self.assertTrue(result)
        request = urlopen_mock.call_args.args[0]
        self.assertIn("/secret-test-key/verify/lookup.json", request.full_url)
        self.assertIn(b"receptor=09123456789", request.data)
        self.assertIn(b"token=123456", request.data)
        self.assertIn(b"template=patient-verify", request.data)
        self.assertIn(b"type=sms", request.data)
        urlopen_mock.assert_called_once_with(request, timeout=9)

    @override_settings(KAVENEGAR_API_KEY="test-api-key", KAVENEGAR_VERIFY_TEMPLATE="")
    def test_verify_lookup_requires_approved_template(self):
        with self.assertRaises(SmsProviderError):
            send_verification_code("09123456789", "123456")
