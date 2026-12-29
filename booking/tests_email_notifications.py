import json
from datetime import timedelta
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from booking.models import Appointment, Doctor, Slot
from booking.product_models import NotificationOutbox


class AppointmentEmailNotificationTests(TestCase):
    def setUp(self):
        self.doctor = Doctor.objects.create(name="پزشک ایمیل", specialty="عمومی")
        self.slot = Slot.objects.create(
            doctor=self.doctor,
            start=timezone.now() + timedelta(days=2),
        )

    def book(self, remote_addr="198.51.100.201", **overrides):
        payload = {
            "slot": self.slot.pk,
            "name": "بیمار ایمیل",
            "phone": "09123456789",
            "email": "patient@example.test",
            "email_notifications_consent": True,
            "visit": "inperson",
            "payment_mode": "full",
            "privacy_consent": True,
        }
        payload.update(overrides)
        return self.client.post(
            reverse("book"),
            data=json.dumps(payload),
            content_type="application/json",
            REMOTE_ADDR=remote_addr,
        )

    def test_booking_queues_email_only_after_explicit_consent(self):
        response = self.book()
        self.assertEqual(response.status_code, 200)
        appointment = Appointment.objects.get(pk=response.json()["id"])
        self.assertEqual(appointment.email, "patient@example.test")
        self.assertTrue(appointment.email_notifications_consent)
        email = NotificationOutbox.objects.get(channel="email")
        self.assertEqual(email.recipient, "patient@example.test")
        self.assertEqual(email.subject, "ثبت درخواست نوبت")
        self.assertIn("درخواست نوبت شما", email.body)
        self.assertTrue(NotificationOutbox.objects.filter(
            channel="sms", recipient=appointment.phone
        ).exists())

    def test_booking_does_not_queue_email_without_explicit_consent(self):
        response = self.book(remote_addr="198.51.100.202", email_notifications_consent=False)
        self.assertEqual(response.status_code, 200)
        appointment = Appointment.objects.get(pk=response.json()["id"])
        self.assertFalse(appointment.email_notifications_consent)
        self.assertFalse(NotificationOutbox.objects.filter(channel="email").exists())

    def test_booking_rejects_email_consent_without_email(self):
        response = self.book(remote_addr="198.51.100.203", email="", email_notifications_consent=True)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "email_required")
        self.assertFalse(Appointment.objects.exists())

    def test_booking_rejects_invalid_email(self):
        response = self.book(remote_addr="198.51.100.204", email="not-an-email")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "invalid")
        self.assertFalse(Appointment.objects.exists())

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
        EMAIL_HOST="smtp.example.test",
        DEFAULT_FROM_EMAIL="no-reply@example.test",
    )
    @patch("booking.management.commands.process_notifications.send_mail", return_value=1)
    def test_notification_worker_marks_email_sent_only_after_smtp_accepts(self, send_mail_mock):
        item = NotificationOutbox.objects.create(
            channel="email",
            recipient="patient@example.test",
            subject="یادآوری نوبت",
            body="پیام آزمایشی",
        )
        call_command("process_notifications", limit=10)
        send_mail_mock.assert_called_once_with(
            "یادآوری نوبت",
            "پیام آزمایشی",
            "no-reply@example.test",
            ["patient@example.test"],
            fail_silently=False,
        )
        item.refresh_from_db()
        self.assertEqual(item.status, "sent")
        self.assertIsNotNone(item.sent_at)

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
        EMAIL_HOST="smtp.example.test",
    )
    @patch("booking.management.commands.process_notifications.send_mail", return_value=0)
    def test_notification_worker_does_not_mark_zero_accepted_emails_as_sent(self, send_mail_mock):
        item = NotificationOutbox.objects.create(
            channel="email",
            recipient="patient@example.test",
            subject="یادآوری نوبت",
            body="پیام آزمایشی",
        )
        call_command("process_notifications", limit=10)
        send_mail_mock.assert_called_once()
        item.refresh_from_db()
        self.assertEqual(item.status, "pending")
        self.assertIn("did not accept", item.last_error)

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
        EMAIL_HOST="smtp.example.test",
    )
    @patch("booking.management.commands.process_notifications.send_mail", side_effect=RuntimeError("SMTP unavailable"))
    def test_notification_worker_retries_email_after_smtp_failure(self, send_mail_mock):
        item = NotificationOutbox.objects.create(
            channel="email",
            recipient="patient@example.test",
            subject="یادآوری نوبت",
            body="پیام آزمایشی",
        )
        call_command("process_notifications", limit=10)
        send_mail_mock.assert_called_once()
        item.refresh_from_db()
        self.assertEqual(item.status, "pending")
        self.assertEqual(item.attempts, 1)
        self.assertIn("SMTP unavailable", item.last_error)
