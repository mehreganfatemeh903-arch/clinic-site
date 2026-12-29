from io import StringIO
from unittest.mock import MagicMock, patch
from urllib.error import URLError

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from .product_models import NotificationOutbox
from .sms_provider import SmsProviderError, send_sms


class KavenegarSmsProviderTests(TestCase):
    @override_settings(
        KAVENEGAR_API_KEY="secret-test-key",
        KAVENEGAR_SENDER="10004346",
        KAVENEGAR_TIMEOUT=7,
    )
    @patch("booking.sms_provider.urlopen")
    def test_send_sms_posts_normalized_recipient_and_accepts_provider_success(self, urlopen_mock):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = (
            b'{"return":{"status":200,"message":"OK"},"entries":[{"messageid":123}]}'
        )
        urlopen_mock.return_value = response

        result = send_sms("۰۹۱۲۳۴۵۶۷۸۹", "پیام آزمایشی")

        self.assertEqual(result[0]["messageid"], 123)
        request = urlopen_mock.call_args.args[0]
        self.assertIn("/secret-test-key/sms/send.json", request.full_url)
        self.assertEqual(request.get_method(), "POST")
        self.assertIn(b"receptor=09123456789", request.data)
        self.assertIn(b"sender=10004346", request.data)
        urlopen_mock.assert_called_once_with(request, timeout=7)

    @override_settings(KAVENEGAR_API_KEY="")
    def test_missing_api_key_fails_closed(self):
        with self.assertRaises(SmsProviderError):
            send_sms("09123456789", "پیام")

    @override_settings(KAVENEGAR_API_KEY="secret-test-key")
    def test_invalid_recipient_is_rejected_before_network_call(self):
        with patch("booking.sms_provider.urlopen") as urlopen_mock:
            with self.assertRaises(SmsProviderError):
                send_sms("12345", "پیام")
        urlopen_mock.assert_not_called()

    @override_settings(KAVENEGAR_API_KEY="secret-test-key")
    @patch("booking.sms_provider.urlopen")
    def test_provider_rejection_is_not_reported_as_sent(self, urlopen_mock):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = (
            b'{"return":{"status":401,"message":"Unauthorized"},"entries":[]}'
        )
        urlopen_mock.return_value = response
        with self.assertRaises(SmsProviderError):
            send_sms("09123456789", "پیام")

    @override_settings(KAVENEGAR_API_KEY="secret-test-key")
    @patch("booking.sms_provider.urlopen", side_effect=URLError("https://api.kavenegar.com/v1/secret-test-key"))
    def test_transport_error_does_not_leak_api_key(self, urlopen_mock):
        with self.assertRaises(SmsProviderError) as raised:
            send_sms("09123456789", "پیام")
        self.assertNotIn("secret-test-key", str(raised.exception))

    @override_settings(KAVENEGAR_API_KEY="secret-test-key")
    @patch("booking.sms_provider.send_sms")
    def test_notification_worker_marks_sms_sent_only_after_provider_success(self, send_sms_mock):
        item = NotificationOutbox.objects.create(
            channel="sms",
            recipient="09123456789",
            body="پیام نوبت",
        )
        output = StringIO()
        call_command("process_notifications", limit=10, stdout=output)
        send_sms_mock.assert_called_once_with("09123456789", "پیام نوبت")
        item.refresh_from_db()
        self.assertEqual(item.status, "sent")
        self.assertEqual(item.attempts, 1)
        self.assertIsNotNone(item.sent_at)

    @override_settings(KAVENEGAR_API_KEY="secret-test-key")
    @patch("booking.sms_provider.send_sms", side_effect=SmsProviderError("provider unavailable"))
    def test_notification_worker_retries_sms_after_provider_failure(self, send_sms_mock):
        item = NotificationOutbox.objects.create(
            channel="sms",
            recipient="09123456789",
            body="پیام نوبت",
        )
        call_command("process_notifications", limit=10, stdout=StringIO())
        send_sms_mock.assert_called_once()
        item.refresh_from_db()
        self.assertEqual(item.status, "pending")
        self.assertEqual(item.attempts, 1)
        self.assertIn("provider unavailable", item.last_error)
        self.assertGreater(item.next_attempt_at, timezone.now())
