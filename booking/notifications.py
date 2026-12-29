from django.utils import timezone


def enqueue_appointment_sms(appointment, event):
    """Queue consented, privacy-conscious SMS/email notifications for appointment events."""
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
    subjects = {
        "booked": "ثبت درخواست نوبت",
        "cancelled": "لغو نوبت",
        "visit_cancelled": "لغو مراجعه",
        "rescheduled": "تغییر زمان نوبت",
        "checked_in": "ثبت حضور در مرکز",
        "referred": "به‌روزرسانی وضعیت مراجعه",
        "payment_confirmed": "تأیید پرداخت نوبت",
    }
    body = messages.get(event)
    if not body:
        return None

    sms_item = None
    if appointment.phone:
        sms_item = NotificationOutbox.objects.create(
            channel="sms",
            recipient=appointment.phone,
            body=body,
        )

    if appointment.email and appointment.email_notifications_consent:
        NotificationOutbox.objects.create(
            channel="email",
            recipient=appointment.email,
            subject=subjects[event],
            body=(
                f"سلام {appointment.patient_name} عزیز،\n\n"
                f"{body}\n\n"
                "برای مشاهده وضعیت و مدیریت نوبت از پیوند محرمانه‌ای که هنگام ثبت نوبت دریافت کردید استفاده کنید. "
                "این پیام فقط اطلاع‌رسانی خودکار است؛ در صورت نیاز با پذیرش مرکز تماس بگیرید.\n\n"
                "مرکز خدمات سلامت"
            ),
        )
    return sms_item
