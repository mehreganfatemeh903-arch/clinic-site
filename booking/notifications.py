from django.utils import timezone


def enqueue_appointment_sms(appointment, event):
    """Queue a privacy-conscious SMS; delivery is delegated to a configured provider worker."""
    from .product_models import NotificationOutbox

    when = timezone.localtime(appointment.slot.start).strftime("%Y/%m/%d %H:%M")
    messages = {
        "booked": f"درخواست نوبت شما برای {when} ثبت شد. وضعیت نوبت را از راه ارتباطی مرکز پیگیری کنید.",
        "cancelled": "نوبت شما لغو شد. برای هماهنگی مجدد از راه ارتباطی رسمی مرکز استفاده کنید.",
        "visit_cancelled": "مراجعه امروز شما در مرکز لغو شد. برای پیگیری وضعیت نوبت با پذیرش تماس بگیرید.",
        "rescheduled": f"زمان نوبت شما به {when} تغییر یافت.",
        "checked_in": "حضور شما در مرکز ثبت شد و در صف پذیرش قرار گرفتید.",
        "referred": "پرونده شما برای بررسی بیشتر به پزشک دیگری ارجاع شد.",
        "payment_confirmed": "پرداخت نوبت شما پس از بررسی تأیید شد.",
    }
    body = messages.get(event)
    if not body or not appointment.phone:
        return None
    return NotificationOutbox.objects.create(channel="sms", recipient=appointment.phone, body=body)
