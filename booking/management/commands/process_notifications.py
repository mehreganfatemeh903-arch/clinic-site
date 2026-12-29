from datetime import timedelta
from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from booking.product_models import NotificationOutbox


class Command(BaseCommand):
    help = "Process due clinic notifications with bounded retries and exclusive claims."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=50)

    def handle(self, *args, **options):
        now = timezone.now()
        limit = max(1, min(options["limit"], 500))
        NotificationOutbox.objects.filter(
            status="processing", processing_at__lt=now - timedelta(minutes=10)
        ).update(status="pending", processing_at=None)
        ids = list(NotificationOutbox.objects.filter(
            status="pending", next_attempt_at__lte=now
        ).order_by("created_at").values_list("id", flat=True)[:limit])
        processed = 0
        for item_id in ids:
            with transaction.atomic():
                item = NotificationOutbox.objects.select_for_update().get(pk=item_id)
                if item.status != "pending" or item.next_attempt_at > timezone.now():
                    continue
                item.status = "processing"
                item.processing_at = timezone.now()
                item.attempts += 1
                item.save(update_fields=["status", "processing_at", "attempts"])
            try:
                if item.channel == "email":
                    if settings.EMAIL_BACKEND != "django.core.mail.backends.smtp.EmailBackend" or not settings.EMAIL_HOST:
                        raise RuntimeError("SMTP واقعی پیکربندی نشده است؛ ارسال ایمیل به‌عنوان موفق ثبت نشد.")
                    accepted = send_mail(item.subject, item.body, settings.DEFAULT_FROM_EMAIL, [item.recipient], fail_silently=False)
                    if accepted != 1:
                        raise RuntimeError("SMTP did not accept the notification message.")
                elif item.channel == "sms":
                    from booking.sms_provider import send_sms
                    send_sms(item.recipient, item.body)
                else:
                    raise RuntimeError("کانال اعلان پشتیبانی نمی‌شود.")
            except Exception as exc:
                item.last_error = str(exc)[:1000]
                item.status = "failed" if item.attempts >= item.max_attempts else "pending"
                item.next_attempt_at = timezone.now() + timedelta(minutes=min(60, 2 ** item.attempts))
                item.processing_at = None
                item.save(update_fields=["last_error", "status", "next_attempt_at", "processing_at"])
                self.stderr.write(f"Notification {item.pk} failed: {item.last_error}")
            else:
                item.status = "sent"
                item.sent_at = timezone.now()
                item.last_error = ""
                item.processing_at = None
                item.save(update_fields=["status", "sent_at", "last_error", "processing_at"])
            processed += 1
        self.stdout.write(self.style.SUCCESS(f"Processed {processed} notification(s)."))
