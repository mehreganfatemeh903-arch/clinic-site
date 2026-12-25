from datetime import timedelta
from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from booking.product_models import NotificationOutbox


class Command(BaseCommand):
    help = "Process due clinic notifications with bounded retries."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=50)

    def handle(self, *args, **options):
        limit = max(1, min(options["limit"], 500))
        ids = list(NotificationOutbox.objects.filter(
            status="pending", next_attempt_at__lte=timezone.now()
        ).order_by("created_at").values_list("id", flat=True)[:limit])
        for item_id in ids:
            with transaction.atomic():
                item = NotificationOutbox.objects.select_for_update().get(pk=item_id)
                if item.status != "pending" or item.next_attempt_at > timezone.now():
                    continue
                item.attempts += 1
                item.save(update_fields=["attempts"])
            try:
                if item.channel == "email":
                    if settings.EMAIL_BACKEND != "django.core.mail.backends.smtp.EmailBackend" or not settings.EMAIL_HOST:
                        raise RuntimeError("SMTP واقعی پیکربندی نشده است؛ ارسال ایمیل به‌عنوان موفق ثبت نشد.")
                    send_mail(item.subject, item.body, settings.DEFAULT_FROM_EMAIL, [item.recipient], fail_silently=False)
                else:
                    raise RuntimeError("درگاه پیامک تنظیم نشده است؛ پیامک ارسال نشد.")
            except Exception as exc:
                item.last_error = str(exc)[:1000]
                if item.attempts >= item.max_attempts:
                    item.status = "failed"
                else:
                    item.next_attempt_at = timezone.now() + timedelta(minutes=min(60, 2 ** item.attempts))
                item.save(update_fields=["last_error", "status", "next_attempt_at"])
                self.stderr.write(f"Notification {item.pk} failed: {item.last_error}")
            else:
                item.status = "sent"
                item.sent_at = timezone.now()
                item.last_error = ""
                item.save(update_fields=["status", "sent_at", "last_error"])
        self.stdout.write(self.style.SUCCESS(f"Processed {len(ids)} notification(s)."))
