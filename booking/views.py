import csv
import json
import uuid
from datetime import datetime, timedelta

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from collections import Counter
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import HttpResponse, JsonResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from .product_models import PatientInvoice
from .models import Appointment, AuditEvent, Doctor, DoctorSchedule, DoctorTimeOff, Payment, Slot, book, validate_public_slot
from .notifications import enqueue_appointment_sms
from .ai_assistant import contains_sensitive_input, generate_help_answer
from .product_models import RefundRecord
from .launch_payments import GatewayError, request_appointment_payment, verify_payment


DIGITS = str.maketrans(
    "\u06f0\u06f1\u06f2\u06f3\u06f4\u06f5\u06f6\u06f7\u06f8\u06f9"
    "\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669",
    "01234567890123456789",
)
RECEPTION_GROUP = "Clinic Reception"
DOCTOR_GROUP = "Clinic Doctor"


@never_cache
@require_GET
def healthz(request):
    """Minimal readiness probe for the database and configured shared cache."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        key = f"healthz:{uuid.uuid4().hex}"
        cache.set(key, "ok", timeout=5)
        cache_ok = cache.get(key) == "ok"
        cache.delete(key)
        if not cache_ok:
            raise RuntimeError("Cache readiness check failed.")
    except Exception:
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ok"})


@ensure_csrf_cookie
def index(request):
    return render(request, "booking/index.html", {
        "payment_test_mode": settings.PAYMENT_TEST_MODE,
        "video_enabled": settings.JITSI_ENABLED,
        "ai_assistant_enabled": settings.AI_ASSISTANT_ENABLED,
        "payment_gateway_enabled": bool(settings.ZARINPAL_MERCHANT_ID) and not settings.PAYMENT_TEST_MODE,
    })


@never_cache
@require_POST
def smart_guide(request):
    """Privacy-safe support: live public catalogue first, optional generic AI last."""
    raw_question = (request.POST.get("q") or "").strip()
    if not raw_question:
        return JsonResponse({"error": "question_required"}, status=400)
    if len(raw_question) > 180:
        return JsonResponse({"error": "question_too_long"}, status=400)
    question = raw_question.translate(DIGITS).lower()
    generative_ai = False

    if contains_sensitive_input(question):
        answer = "برای حفظ حریم خصوصی، شماره تماس، کد ملی، ایمیل یا شناسه نوبت را در این راهنما وارد نکنید. از پیوند خصوصی مدیریت نوبت استفاده کنید."
        source = "privacy"
    elif any(term in question for term in ("درد", "علائم", "دارو", "درمان", "تشخیص", "نسخه", "اورژانس", "بیماری")):
        answer = "این راهنما برای ارزیابی علائم، تشخیص یا پیشنهاد دارو طراحی نشده است. برای تصمیم پزشکی با پزشک دارای صلاحیت تماس بگیرید؛ در وضعیت اورژانسی از خدمات فوریت‌های پزشکی محل خود کمک بگیرید."
        source = "safety"
    elif any(term in question for term in ("رزرو", "ثبت نوبت")):
        answer = "برای ثبت درخواست، پزشک را انتخاب کنید، نوع ویزیت را مشخص کنید، از ظرفیت‌های آزاد زمان را برگزینید و در پایان نام و شماره تماس را وارد کنید. ظرفیت هنگام ثبت نهایی دوباره بررسی می‌شود. ثبت درخواست به معنی پرداخت موفق نیست."
        source = "booking_policy"
    elif any(term in question for term in ("پزشک", "دکتر", "تخصص", "متخصص")):
        doctors_qs = Doctor.objects.filter(is_active=True).order_by("name")
        total = doctors_qs.count()
        specialties = list(doctors_qs.values_list("specialty", flat=True).distinct()[:6])
        answer = f"در حال حاضر {total} پزشک فعال در فهرست ثبت شده است."
        if specialties:
            answer += " تخصص‌های ثبت‌شده: " + "، ".join(specialties) + "."
        answer += " برای مشاهده نام پزشکان و انتخاب زمان، بخش پزشکان و رزرو را ببینید."
        source = "live_catalogue"
    elif any(term in question for term in ("زمان", "ساعت", "ظرفیت", "خالی", "نزدیک", "آزاد")):
        now = timezone.now()
        candidates = Slot.objects.select_related("doctor").filter(
            doctor__is_active=True, start__gt=now, start__lt=now + timedelta(days=14)
        ).exclude(appointments__cancelled=False).order_by("start")[:500]
        first = None
        for candidate in candidates:
            try:
                validate_public_slot(candidate, now=now)
            except ValidationError:
                continue
            first = candidate
            break
        if first is None:
            answer = "در حال حاضر ظرفیت قابل رزروِ تأییدشده‌ای در بازه ۱۴ روز آینده پیدا نشد. بعداً دوباره بررسی کنید یا با پذیرش هماهنگ شوید."
        else:
            local = timezone.localtime(first.start)
            answer = f"نزدیک‌ترین ظرفیت قابل رزرو در بازه ۱۴ روز آینده برای {first.doctor.name} ({first.doctor.specialty})، {local:%Y-%m-%d ساعت %H:%M} است. ظرفیت هنگام ثبت نهایی دوباره بررسی می‌شود."
        source = "live_availability"
    elif any(term in question for term in ("پرداخت", "پول", "درگاه", "هزینه", "بیعانه")):
        if settings.PAYMENT_TEST_MODE:
            answer = "این محیط روی حالت پرداخت آزمایشی تنظیم شده است؛ هیچ وجه واقعی دریافت یا منتقل نمی‌شود."
        elif settings.ZARINPAL_MERCHANT_ID:
            answer = "پرداخت آنلاین از طریق درگاه زرین‌پال آغاز می‌شود و فقط پس از تأیید سمت سرور، وضعیت پرداخت‌شده ثبت خواهد شد."
        else:
            answer = "درگاه بانکی هنوز پیکربندی نشده است. ثبت درخواست نوبت پرداخت محسوب نمی‌شود؛ پرداخت فقط پس از بررسی رسید خارج از سامانه و تأیید دستی کارکنان ثبت می‌شود."
        source = "payment_policy"
    elif any(term in question for term in ("لغو", "تغییر", "جابجا", "عوض", "پیگیری", "وضعیت")):
        answer = "برای پیگیری یا مدیریت نوبت از پیوند خصوصی نمایش‌داده‌شده پس از ثبت درخواست استفاده کنید. پیوند را محرمانه نگه دارید. نوبت پرداخت‌شده برای تغییر یا لغو به هماهنگی با کلینیک نیاز دارد."
        source = "booking_policy"
    elif any(term in question for term in ("آنلاین", "تصویری", "متنی", "حضوری", "مشاوره")):
        answer = "نوع ویزیت را در مرحله دوم رزرو انتخاب کنید. گزینه‌های قابل ارائه به تنظیمات واقعی هر پزشک و ظرفیت موجود وابسته‌اند؛ درخواست‌های مشاوره آنلاین پس از ثبت با پذیرش هماهنگ می‌شوند."
        source = "service_policy"
    else:
        ai_consent = request.POST.get("ai_consent") == "yes"
        answer = generate_help_answer(question) if settings.AI_ASSISTANT_ENABLED and ai_consent else None
        if answer:
            source = "generative_ai"
            generative_ai = True
        else:
            answer = "می‌توانم درباره پزشکان و تخصص‌ها، زمان‌های آزاد، رزرو و پیگیری، انواع ویزیت و وضعیت پرداخت راهنمایی کنم. لطفاً پرسش را در یکی از این موضوع‌ها محدود کنید."
            source = "help"
    response = JsonResponse({
        "answer": answer,
        "source": source,
        "personal_data_used": False,
        "generative_ai": generative_ai,
    })
    response["Cache-Control"] = "no-store"
    return response


@require_GET
def doctors(request):
    rows = Doctor.objects.filter(is_active=True).order_by("id")
    return JsonResponse({"doctors": [{"id": d.id, "name": d.name, "specialty": d.specialty} for d in rows]})


@require_GET
def slots(request):
    try:
        doctor_id = int(request.GET.get("doctor", ""))
    except (ValueError, TypeError):
        return JsonResponse({"slots": []})
    now = timezone.now()
    rows = Slot.objects.filter(
        doctor_id=doctor_id, doctor__is_active=True, start__gt=now, start__lt=now + timedelta(days=14)
    ).exclude(appointments__cancelled=False).order_by("start")
    output = []
    for slot in rows:
        try:
            validate_public_slot(slot, now=now)
        except ValidationError:
            continue
        local = timezone.localtime(slot.start)
        output.append({"id": slot.id, "day": f"{local:%Y-%m-%d}", "time": f"{local:%H:%M}"})
    return JsonResponse({"slots": output})


def fail(code):
    return JsonResponse({"error": code}, status=400)


@require_POST
def book_view(request):
    try:
        data = json.loads(request.body)
    except (ValueError, TypeError, UnicodeDecodeError):
        return fail("invalid")
    if not isinstance(data, dict):
        return fail("invalid")
    if data.get("privacy_consent") is not True:
        return JsonResponse({"error": "consent_required"}, status=400)
    try:
        slot = Slot.objects.select_related("doctor").get(pk=int(data["slot"]))
    except (ValueError, KeyError, TypeError, Slot.DoesNotExist):
        return fail("invalid")
    visit = data.get("visit")
    if visit not in dict(Appointment.VISIT):
        return fail("invalid")
    mode = data.get("payment_mode", "full")
    if mode not in {"deposit", "full"}:
        return fail("invalid")
    amount = settings.PAYMENT_DEPOSIT_AMOUNT if mode == "deposit" else settings.PAYMENT_FULL_AMOUNT
    if amount <= 0:
        return JsonResponse({"error": "payment_not_configured"}, status=503)
    name = str(data.get("name", "")).strip()
    phone = str(data.get("phone", "")).strip().translate(DIGITS)
    email = str(data.get("email", "")).strip().lower()
    email_notifications_consent = data.get("email_notifications_consent") is True
    if email_notifications_consent and not email:
        return fail("email_required")
    if not email:
        email_notifications_consent = False
    if visit == "video" and not settings.JITSI_ENABLED:
        try:
            validate_public_slot(slot)
            Appointment(
                slot=slot, patient_name=name, phone=phone, visit_type=visit,
                email=email, email_notifications_consent=email_notifications_consent,
            ).full_clean(validate_constraints=False)
        except ValidationError:
            taken = Appointment.objects.filter(slot=slot, cancelled=False).exists()
            return fail("taken" if taken else "invalid")
        return JsonResponse({"error": "video_unavailable"}, status=503)
    try:
        with transaction.atomic():
            appointment = book(
                slot, name, phone, visit, email=email,
                email_notifications_consent=email_notifications_consent,
            )
            appointment.privacy_consent_at = timezone.now()
            appointment.privacy_policy_version = settings.PRIVACY_POLICY_VERSION
            appointment.save(update_fields=["privacy_consent_at", "privacy_policy_version"])
            payment = Payment.objects.create(appointment=appointment, mode=mode, amount=amount)
            AuditEvent.objects.create(action="booking_created", appointment=appointment, details={"slot_id": slot.id, "visit_type": visit, "email_notifications_consent": email_notifications_consent})
            enqueue_appointment_sms(appointment, "booked")
    except ValidationError:
        taken = Appointment.objects.filter(slot=slot, cancelled=False).exists()
        return fail("taken" if taken else "invalid")
    checkout_url = reverse("payment_mock", args=[payment.reference]) if settings.PAYMENT_TEST_MODE else None
    if not settings.PAYMENT_TEST_MODE and settings.ZARINPAL_MERCHANT_ID:
        payment.provider = "zarinpal"
        payment.save(update_fields=["provider"])
        callback_url = request.build_absolute_uri(
            reverse("payment_zarinpal_callback", args=[payment.reference])
        )
        try:
            checkout_url = request_appointment_payment(payment, callback_url, appointment)
        except GatewayError:
            with transaction.atomic():
                locked_payment = Payment.objects.select_for_update().get(pk=payment.pk)
                locked_appointment = Appointment.objects.select_for_update().get(pk=appointment.pk)
                if locked_payment.status == "pending":
                    locked_payment.status = "failed"
                    locked_payment.save(update_fields=["status"])
                    locked_appointment.cancelled = True
                    locked_appointment.save(update_fields=["cancelled"])
                    AuditEvent.objects.create(
                        action="payment_failed", appointment=locked_appointment,
                        payment=locked_payment, details={"reason": "gateway_initialization_failed"},
                    )
                    enqueue_appointment_sms(locked_appointment, "cancelled")
            return JsonResponse({"error": "gateway_unavailable"}, status=503)
    return JsonResponse({
        "ok": True, "id": appointment.id,
        "manage_url": reverse("appointment_manage", args=[appointment.manage_token]),
        "payment_reference": str(payment.reference),
        "checkout_url": checkout_url,
        "payment_test_mode": settings.PAYMENT_TEST_MODE,
        "payment_status": payment.status,
    })


@require_GET
def payment_mock(request, reference):
    if not settings.PAYMENT_TEST_MODE:
        return JsonResponse({"error": "test_gateway_disabled"}, status=404)
    payment = get_object_or_404(
        Payment.objects.select_related("appointment", "appointment__slot", "appointment__slot__doctor"),
        reference=reference,
    )
    return render(request, "booking/payment_result.html" if payment.status != "pending" else "booking/payment_mock.html", {
        "payment": payment,
        "manage_url": reverse("appointment_manage", args=[payment.appointment.manage_token]),
    })


@require_POST
def payment_mock_result(request, reference):
    if not settings.PAYMENT_TEST_MODE:
        return JsonResponse({"error": "test_gateway_disabled"}, status=404)
    action = request.POST.get("action")
    if action not in {"success", "fail"}:
        return JsonResponse({"error": "invalid_action"}, status=400)
    with transaction.atomic():
        payment = get_object_or_404(Payment.objects.select_for_update(), reference=reference)
        appointment = get_object_or_404(Appointment.objects.select_for_update(), pk=payment.appointment_id)
        if payment.status == "pending":
            if action == "success":
                if appointment.cancelled:
                    return JsonResponse({"error": "appointment_cancelled"}, status=409)
                payment.status = "paid"
                payment.paid_at = timezone.now()
                payment.save(update_fields=["status", "paid_at"])
                if payment.invoice_id:
                    payment.invoice.refresh_payment_status()
                AuditEvent.objects.create(action="payment_paid", appointment=appointment, payment=payment)
                enqueue_appointment_sms(appointment, "payment_confirmed")
            else:
                payment.status = "failed"
                payment.save(update_fields=["status"])
                AuditEvent.objects.create(action="payment_failed", appointment=appointment, payment=payment)
                appointment.cancelled = True
                appointment.save(update_fields=["cancelled"])
                enqueue_appointment_sms(appointment, "cancelled")
    # Post/Redirect/Get: the result endpoint accepts POST only. Redirect the
    # browser to the GET checkout URL, which renders the completed payment state.
    return HttpResponse(status=303, headers={
        "Location": reverse("payment_mock", args=[payment.reference]),
    })


@never_cache
@require_GET
def payment_zarinpal_callback(request, reference):
    payment = get_object_or_404(
        Payment.objects.select_related("appointment"),
        reference=reference, provider="zarinpal",
    )
    authority = request.GET.get("Authority", "").strip()
    callback_status = request.GET.get("Status", "").strip().upper()
    if not authority or authority != payment.authority:
        return JsonResponse({"error": "invalid_authority"}, status=400)

    if callback_status == "OK" and payment.status != "paid":
        try:
            verification = verify_payment(payment)
        except GatewayError:
            response = render(request, "booking/payment_result.html", {
                "payment": payment,
                "manage_url": reverse("appointment_manage", args=[payment.appointment.manage_token]),
                "gateway_message": "ارتباط با درگاه برای تأیید نهایی برقرار نشد؛ وضعیت پرداخت در انتظار بررسی باقی ماند.",
            }, status=503)
            response["Cache-Control"] = "private, no-store, no-cache, max-age=0"
            response["Referrer-Policy"] = "no-referrer"
            return response
        with transaction.atomic():
            locked_payment = Payment.objects.select_for_update().get(pk=payment.pk)
            locked_appointment = Appointment.objects.select_for_update().get(pk=locked_payment.appointment_id)
            if verification.get("paid") and locked_payment.status != "paid":
                locked_payment.status = "paid"
                locked_payment.gateway_code = verification.get("code")
                locked_payment.gateway_ref = verification.get("ref_id", "")
                locked_payment.gateway_verified_at = timezone.now()
                locked_payment.paid_at = timezone.now()
                locked_payment.save(update_fields=["status", "gateway_code", "gateway_ref", "gateway_verified_at", "paid_at"])
                AuditEvent.objects.create(
                    action="payment_paid", appointment=locked_appointment, payment=locked_payment,
                    details={"provider": "zarinpal", "appointment_cancelled": locked_appointment.cancelled},
                )
                if locked_payment.invoice_id:
                    locked_payment.invoice.refresh_payment_status()
                enqueue_appointment_sms(locked_appointment, "payment_confirmed")
            elif not verification.get("paid") and locked_payment.status == "pending":
                locked_payment.status = "failed"
                locked_payment.gateway_code = verification.get("code")
                locked_payment.save(update_fields=["status", "gateway_code"])
                locked_appointment.cancelled = True
                locked_appointment.save(update_fields=["cancelled"])
                AuditEvent.objects.create(action="payment_failed", appointment=locked_appointment, payment=locked_payment)
                enqueue_appointment_sms(locked_appointment, "cancelled")

    elif callback_status != "OK":
        with transaction.atomic():
            locked_payment = Payment.objects.select_for_update().get(pk=payment.pk)
            locked_appointment = Appointment.objects.select_for_update().get(pk=locked_payment.appointment_id)
            if locked_payment.status == "pending":
                locked_payment.status = "failed"
                locked_payment.save(update_fields=["status"])
                locked_appointment.cancelled = True
                locked_appointment.save(update_fields=["cancelled"])
                AuditEvent.objects.create(action="payment_failed", appointment=locked_appointment, payment=locked_payment)
                enqueue_appointment_sms(locked_appointment, "cancelled")

    payment.refresh_from_db()
    response = render(request, "booking/payment_result.html", {
        "payment": payment,
        "manage_url": reverse("appointment_manage", args=[payment.appointment.manage_token]),
        "gateway_message": "پرداخت فقط پس از تأیید سمت سرور درگاه ثبت می‌شود.",
    })
    response["Cache-Control"] = "private, no-store, no-cache, max-age=0"
    response["Referrer-Policy"] = "no-referrer"
    return response


@never_cache
@require_GET
def appointment_manage(request, token):
    appointment = get_object_or_404(Appointment.objects.select_related("slot", "slot__doctor"), manage_token=token)
    now = timezone.now()
    candidates = Slot.objects.filter(
        doctor=appointment.slot.doctor,
        doctor__is_active=True,
        start__gt=now,
        start__lt=now + timedelta(days=14),
    ).exclude(appointments__cancelled=False).order_by("start")
    available = []
    for candidate in candidates:
        try:
            validate_public_slot(candidate, now=now)
        except ValidationError:
            continue
        available.append(candidate)
        if len(available) == 80:
            break
    has_paid = appointment.payments.filter(status="paid").exists()
    response = render(request, "booking/appointment_manage.html", {
        "appointment": appointment, "available_slots": available, "has_paid": has_paid,
    })
    response["Referrer-Policy"] = "no-referrer"
    response["Cache-Control"] = "private, no-store, no-cache, max-age=0"
    return response


@never_cache
@require_POST
def appointment_manage_action(request, token):
    action = request.POST.get("action")
    with transaction.atomic():
        appointment_id = get_object_or_404(
            Appointment.objects.only("pk"), manage_token=token
        ).pk
        # Keep payment -> appointment lock order consistent with payment processing.
        list(Payment.objects.select_for_update().filter(
            appointment_id=appointment_id
        ).order_by("pk"))
        appointment = get_object_or_404(
            Appointment.objects.select_for_update().select_related("slot", "slot__doctor"),
            pk=appointment_id,
        )
        if appointment.cancelled:
            return JsonResponse({"error": "appointment_already_cancelled"}, status=409)
        if appointment.payments.filter(status="paid").exists():
            return JsonResponse({"error": "contact_clinic_for_paid_appointment"}, status=409)
        if action == "cancel":
            appointment.cancelled = True
            appointment.save(update_fields=["cancelled"])
            for payment in appointment.payments.filter(status="pending"):
                payment.status = "failed"
                payment.save(update_fields=["status"])
                AuditEvent.objects.create(
                    action="payment_failed", appointment=appointment, payment=payment,
                    actor_label="patient", details={"source": "patient_cancellation"},
                )
            AuditEvent.objects.create(action="booking_cancelled", appointment=appointment, actor_label="patient")
            enqueue_appointment_sms(appointment, "cancelled")
            response = JsonResponse({"ok": True, "status": "cancelled"})
        elif action == "reschedule":
            try:
                target = Slot.objects.select_related("doctor").get(
                    pk=int(request.POST.get("slot", "")), doctor=appointment.slot.doctor,
                    start__gt=timezone.now(), doctor__is_active=True,
                )
                Doctor.objects.select_for_update().get(pk=target.doctor_id)
                target = Slot.objects.select_for_update().select_related("doctor").get(pk=target.pk)
                validate_public_slot(target)
            except (ValueError, TypeError, Slot.DoesNotExist, ValidationError):
                return JsonResponse({"error": "invalid_slot"}, status=400)
            if Appointment.objects.filter(slot=target, cancelled=False).exists():
                return JsonResponse({"error": "slot_taken"}, status=409)
            old_slot_id = appointment.slot_id
            appointment.slot = target
            try:
                with transaction.atomic():
                    appointment.save(update_fields=["slot"])
            except IntegrityError:
                return JsonResponse({"error": "slot_taken"}, status=409)
            AuditEvent.objects.create(
                action="booking_rescheduled", appointment=appointment, actor_label="patient",
                details={"old_slot_id": old_slot_id, "new_slot_id": target.id},
            )
            enqueue_appointment_sms(appointment, "rescheduled")
            response = JsonResponse({"ok": True, "status": "rescheduled"})
        else:
            return JsonResponse({"error": "invalid_action"}, status=400)
    response["Referrer-Policy"] = "no-referrer"
    response["Cache-Control"] = "no-store"
    return response

def _staff_role(user):
    if user.is_superuser:
        return "admin"
    if user.groups.filter(name=RECEPTION_GROUP).exists() and user.is_active:
        return "reception"
    if user.groups.filter(name=DOCTOR_GROUP).exists() and user.is_active:
        return "doctor"
    return None


@login_required
@never_cache
@require_GET
def staff_dashboard(request):
    role = _staff_role(request.user)
    if role is None:
        return HttpResponseForbidden("شما مجوز دسترسی به پنل کارکنان را ندارید.")
    qs = Appointment.objects.select_related("slot", "slot__doctor").prefetch_related("payments")
    if role == "doctor":
        doctor = Doctor.objects.filter(user=request.user, is_active=True).first()
        if doctor is None:
            return HttpResponseForbidden("حساب شما به پروفایل پزشک فعال متصل نشده است.")
        qs = qs.filter(
            (Q(slot__doctor=doctor) & (Q(clinic_visit__isnull=True) | Q(clinic_visit__referred_to__isnull=True)))
            | Q(clinic_visit__referred_to=doctor)
        )
    today = timezone.localdate()
    appointments = qs.filter(slot__start__date__gte=today).order_by("slot__start")[:100]
    context = {
        "role": role, "appointments": appointments,
        "today_count": qs.filter(slot__start__date=today, cancelled=False).count(),
        "pending_count": qs.filter(payments__status="pending", cancelled=False).distinct().count(),
        "can_manage_schedule": role in {"admin", "reception"},
    }
    return render(request, "booking/staff_dashboard.html", context)


@login_required
@never_cache
@require_POST
def staff_generate_slots(request):
    role = _staff_role(request.user)
    if role not in {"admin", "reception"}:
        return HttpResponseForbidden("شما مجوز تولید نوبت ندارید.")
    try:
        days = int(request.POST.get("days", "30"))
    except (TypeError, ValueError):
        return JsonResponse({"error": "invalid_days"}, status=400)
    if days < 1 or days > 90:
        return JsonResponse({"error": "days_out_of_range"}, status=400)
    from io import StringIO
    output = StringIO()
    call_command("generate_slots", days=days, stdout=output)
    return JsonResponse({"ok": True, "message": output.getvalue().strip()})


@login_required
@never_cache
def staff_schedule(request):
    role = _staff_role(request.user)
    if role not in {"admin", "reception"}:
        return HttpResponseForbidden("شما مجوز مدیریت برنامه پزشکان را ندارید.")

    message = ""
    status = 200
    if request.method == "POST":
        action = request.POST.get("action", "")
        try:
            if action == "add_schedule":
                with transaction.atomic():
                    doctor = Doctor.objects.select_for_update().get(
                        pk=int(request.POST.get("doctor", "")), is_active=True
                    )
                    weekday = int(request.POST.get("weekday", ""))
                    start_time = datetime.strptime(request.POST.get("start_time", ""), "%H:%M").time()
                    end_time = datetime.strptime(request.POST.get("end_time", ""), "%H:%M").time()
                    slot_minutes = int(request.POST.get("slot_minutes", "30"))
                    if DoctorSchedule.objects.filter(
                        doctor=doctor, weekday=weekday, is_active=True,
                        start_time__lt=end_time, end_time__gt=start_time,
                    ).exists():
                        raise ValidationError("بازه برنامه با برنامه فعال دیگری هم‌پوشانی دارد.")
                    schedule = DoctorSchedule(
                        doctor=doctor, weekday=weekday, start_time=start_time,
                        end_time=end_time, slot_minutes=slot_minutes,
                    )
                    schedule.full_clean()
                    schedule.save()
                    AuditEvent.objects.create(
                        action="schedule_created",
                        actor_label=request.user.get_username()[:100],
                        details={
                            "doctor_id": doctor.id, "schedule_id": schedule.id,
                            "weekday": weekday, "start_time": start_time.isoformat(),
                            "end_time": end_time.isoformat(), "slot_minutes": slot_minutes,
                        },
                    )
                message = "برنامه هفتگی پزشک با موفقیت ثبت شد."
            elif action in {"deactivate_schedule", "activate_schedule"}:
                with transaction.atomic():
                    schedule = DoctorSchedule.objects.select_related("doctor").get(
                        pk=int(request.POST.get("schedule", "")), doctor__is_active=True
                    )
                    Doctor.objects.select_for_update().get(pk=schedule.doctor_id)
                    schedule = DoctorSchedule.objects.get(pk=schedule.pk)
                    if action == "activate_schedule" and DoctorSchedule.objects.filter(
                        doctor=schedule.doctor, weekday=schedule.weekday, is_active=True,
                        start_time__lt=schedule.end_time, end_time__gt=schedule.start_time,
                    ).exclude(pk=schedule.pk).exists():
                        raise ValidationError("این برنامه با یک برنامه فعال دیگر هم‌پوشانی دارد و قابل فعال‌سازی نیست.")
                    schedule.is_active = action == "activate_schedule"
                    schedule.save(update_fields=["is_active"])
                    AuditEvent.objects.create(
                        action="schedule_activated" if schedule.is_active else "schedule_deactivated",
                        actor_label=request.user.get_username()[:100],
                        details={"doctor_id": schedule.doctor_id, "schedule_id": schedule.id},
                    )
                message = (
                    "برنامه دوباره فعال شد."
                    if schedule.is_active
                    else "برنامه غیرفعال شد؛ ظرفیت‌های قبلی این روز/بازه نیز دیگر برای رزرو عمومی نمایش داده نمی‌شوند."
                )
            elif action == "add_timeoff":
                with transaction.atomic():
                    doctor = Doctor.objects.select_for_update().get(
                        pk=int(request.POST.get("doctor", "")), is_active=True
                    )
                    start = datetime.fromisoformat(request.POST.get("start", ""))
                    end = datetime.fromisoformat(request.POST.get("end", ""))
                    if timezone.is_naive(start):
                        start = timezone.make_aware(start, timezone.get_current_timezone())
                    if timezone.is_naive(end):
                        end = timezone.make_aware(end, timezone.get_current_timezone())
                    timeoff = DoctorTimeOff(
                        doctor=doctor, start=start, end=end,
                        reason=request.POST.get("reason", "").strip()[:200],
                    )
                    timeoff.full_clean()
                    timeoff.save()
                    AuditEvent.objects.create(
                        action="timeoff_created",
                        actor_label=request.user.get_username()[:100],
                        details={
                            "doctor_id": doctor.id, "timeoff_id": timeoff.id,
                            "start": timeoff.start.isoformat(), "end": timeoff.end.isoformat(),
                        },
                    )
                    affected = 0
                    existing = Appointment.objects.filter(
                        slot__doctor=doctor, cancelled=False,
                    ).select_related("slot")
                    for booked in existing:
                        local_start = timezone.localtime(booked.slot.start)
                        rule = DoctorSchedule.objects.filter(
                            doctor=doctor, weekday=local_start.weekday(),
                            start_time__lte=local_start.time(), end_time__gt=local_start.time(),
                        ).order_by("start_time").first()
                        slot_end = booked.slot.start + timedelta(minutes=rule.slot_minutes if rule else 30)
                        if booked.slot.start < end and slot_end > start:
                            affected += 1
                message = "مرخصی ثبت شد."
                if affected:
                    message += f" هشدار: {affected} نوبت فعال در این بازه وجود دارد و باید جداگانه تعیین تکلیف شوند."
            elif action == "cancel_timeoff":
                with transaction.atomic():
                    timeoff = DoctorTimeOff.objects.select_related("doctor").get(
                        pk=int(request.POST.get("timeoff", ""))
                    )
                    Doctor.objects.select_for_update().get(pk=timeoff.doctor_id)
                    timeoff = DoctorTimeOff.objects.get(pk=timeoff.pk)
                    AuditEvent.objects.create(
                        action="timeoff_cancelled",
                        actor_label=request.user.get_username()[:100],
                        details={
                            "doctor_id": timeoff.doctor_id, "timeoff_id": timeoff.id,
                            "start": timeoff.start.isoformat(), "end": timeoff.end.isoformat(),
                        },
                    )
                    timeoff.delete()
                message = "مرخصی لغو شد؛ ظرفیت‌ها دوباره با قواعد برنامه و رزرو بررسی می‌شوند."
            else:
                message = "درخواست نامعتبر است."
                status = 400
        except (ValueError, TypeError, Doctor.DoesNotExist, DoctorSchedule.DoesNotExist, DoctorTimeOff.DoesNotExist):
            message = "اطلاعات واردشده معتبر نیست یا پزشک فعال پیدا نشد."
            status = 400
        except ValidationError as exc:
            message = "؛ ".join(
                str(item) for values in exc.message_dict.values() for item in values
            ) if hasattr(exc, "message_dict") else "؛ ".join(exc.messages)
            status = 400

    context = {
        "role": role,
        "doctors": Doctor.objects.filter(is_active=True).order_by("name"),
        "schedules": DoctorSchedule.objects.select_related("doctor").filter(doctor__is_active=True),
        "timeoffs": DoctorTimeOff.objects.select_related("doctor").filter(end__gte=timezone.now()).order_by("start")[:100],
        "message": message,
    }
    return render(request, "booking/staff_schedule.html", context, status=status)


@login_required
@never_cache
def staff_appointment_manage(request, appointment_id):
    role = _staff_role(request.user)
    if role not in {"admin", "reception"}:
        return HttpResponseForbidden("شما مجوز مدیریت نوبت‌ها را ندارید.")

    message = ""
    status = 200
    if request.method == "POST":
        with transaction.atomic():
            # Match the payment callback lock order to avoid payment/cancellation deadlocks.
            list(Payment.objects.select_for_update().filter(
                appointment_id=appointment_id
            ).order_by("pk"))
            appointment = get_object_or_404(
                Appointment.objects.select_for_update().select_related("slot", "slot__doctor"),
                pk=appointment_id,
            )
            if appointment.cancelled:
                message, status = "این نوبت قبلاً لغو شده است.", 409
            elif appointment.payments.filter(status="paid").exists():
                message, status = "این نوبت پرداخت‌شده است؛ تغییر یا لغو باید پس از تعیین تکلیف بازپرداخت انجام شود.", 409
            else:
                action = request.POST.get("action", "")
                if action == "cancel":
                    appointment.cancelled = True
                    appointment.save(update_fields=["cancelled"])
                    for payment in appointment.payments.filter(status="pending"):
                        payment.status = "failed"
                        payment.save(update_fields=["status"])
                        AuditEvent.objects.create(
                            action="payment_failed", appointment=appointment, payment=payment,
                            actor_label=request.user.get_username()[:100],
                            details={"source": "staff_cancellation"},
                        )
                    AuditEvent.objects.create(
                        action="booking_cancelled", appointment=appointment,
                        actor_label=request.user.get_username()[:100],
                        details={"source": "staff_portal"},
                    )
                    enqueue_appointment_sms(appointment, "cancelled")
                    message = "نوبت با موفقیت لغو شد."
                elif action == "confirm_manual_payment":
                    if request.POST.get("verified") != "yes":
                        message, status = "برای ثبت پرداخت، تأیید بررسی رسید الزامی است.", 400
                    else:
                        pending = list(Payment.objects.filter(
                            appointment=appointment, status="pending"
                        ).order_by("-created_at"))
                        if len(pending) != 1:
                            message, status = "رکورد پرداخت در انتظار یکتا نیست؛ ابتدا مغایرت مالی را بررسی کنید.", 409
                        else:
                            payment = pending[0]
                            payment.status = "paid"
                            payment.paid_at = timezone.now()
                            payment.save(update_fields=["status", "paid_at"])
                            if payment.invoice_id:
                                payment.invoice.refresh_payment_status()
                            AuditEvent.objects.create(
                                action="payment_paid", appointment=appointment, payment=payment,
                                actor_label=request.user.get_username()[:100],
                                details={"source": "manual_offline_verification"},
                            )
                            enqueue_appointment_sms(appointment, "payment_confirmed")
                            message = "پرداخت پس از بررسی دستی کارکنان ثبت و تأیید شد."
                elif action == "reschedule":
                    try:
                        target = Slot.objects.select_related("doctor").get(
                            pk=int(request.POST.get("slot", "")),
                            doctor_id=appointment.slot.doctor_id,
                            doctor__is_active=True,
                        )
                        Doctor.objects.select_for_update().get(pk=target.doctor_id)
                        target = Slot.objects.select_for_update().select_related("doctor").get(pk=target.pk)
                        validate_public_slot(target)
                    except (ValueError, TypeError, Slot.DoesNotExist, ValidationError):
                        target = None
                        message, status = "زمان انتخاب‌شده معتبر نیست.", 400
                    if target is not None:
                        if Appointment.objects.filter(slot=target, cancelled=False).exclude(pk=appointment.pk).exists():
                            message, status = "این ظرفیت هم‌اکنون رزرو شده است.", 409
                        else:
                            old_slot_id = appointment.slot_id
                            try:
                                with transaction.atomic():
                                    appointment.slot = target
                                    appointment.save(update_fields=["slot"])
                            except IntegrityError:
                                message, status = "این ظرفیت هم‌زمان رزرو شده است؛ زمان دیگری انتخاب کنید.", 409
                            else:
                                AuditEvent.objects.create(
                                    action="booking_rescheduled", appointment=appointment,
                                    actor_label=request.user.get_username()[:100],
                                    details={"source": "staff_portal", "old_slot_id": old_slot_id, "new_slot_id": target.id},
                                )
                                enqueue_appointment_sms(appointment, "rescheduled")
                                message = "زمان نوبت با موفقیت تغییر کرد."
                else:
                    message, status = "درخواست نامعتبر است.", 400

    appointment = get_object_or_404(
        Appointment.objects.select_related("slot", "slot__doctor").prefetch_related("payments"),
        pk=appointment_id,
    )
    has_paid = appointment.payments.filter(status="paid").exists()
    pending_payment = appointment.payments.filter(status="pending").order_by("-created_at").first()
    candidates = Slot.objects.filter(
        doctor=appointment.slot.doctor, doctor__is_active=True,
        start__gt=timezone.now(), start__lt=timezone.now() + timedelta(days=14),
    ).exclude(appointments__cancelled=False).order_by("start")
    available_slots = []
    if not appointment.cancelled and not has_paid:
        for candidate in candidates:
            try:
                validate_public_slot(candidate)
            except ValidationError:
                continue
            available_slots.append(candidate)
            if len(available_slots) == 80:
                break
    return render(request, "booking/staff_appointment_manage.html", {
        "appointment": appointment, "has_paid": has_paid,
        "pending_payment": pending_payment,
        "available_slots": available_slots, "message": message,
    }, status=status)

@login_required
@never_cache
@require_GET
def analytics_dashboard(request):
    role = _staff_role(request.user)
    if role is None:
        return HttpResponseForbidden("شما مجوز دسترسی به گزارش‌ها را ندارید.")
    from datetime import date
    def parse_day(value):
        if not value:
            return None
        try:
            return date.fromisoformat(value)
        except (TypeError, ValueError):
            return False
    today = timezone.localdate()
    requested_start = parse_day(request.GET.get("from"))
    requested_end = parse_day(request.GET.get("to"))
    if requested_start is False or requested_end is False:
        return JsonResponse({"error": "invalid_date_range"}, status=400)
    start_day = requested_start if requested_start is not None else today - timedelta(days=29)
    end_day = requested_end if requested_end is not None else today
    if end_day < start_day or (end_day - start_day).days > 365:
        return JsonResponse({"error": "invalid_date_range"}, status=400)
    qs = Appointment.objects.select_related("slot", "slot__doctor", "clinic_visit", "clinic_visit__referred_to").prefetch_related("payments").filter(
        slot__start__date__gte=start_day, slot__start__date__lte=end_day
    )
    if role == "doctor":
        doctor = Doctor.objects.filter(user=request.user, is_active=True).first()
        if doctor is None:
            return HttpResponseForbidden("حساب شما به پروفایل پزشک فعال متصل نشده است.")
        qs = qs.filter(
            (Q(slot__doctor=doctor) & (Q(clinic_visit__isnull=True) | Q(clinic_visit__referred_to__isnull=True)))
            | Q(clinic_visit__referred_to=doctor)
        )
    appointments = list(qs.order_by("slot__start"))
    daily = Counter()
    statuses = Counter()
    doctors = Counter()
    payment_statuses = Counter()
    visit_types = Counter()
    weekdays = Counter()
    paid_amount = 0
    for item in appointments:
        day = timezone.localtime(item.slot.start).date().isoformat()
        daily[day] += 1
        statuses["لغوشده" if item.cancelled else "فعال"] += 1
        clinic_visit = getattr(item, "clinic_visit", None)
        assigned_doctor = clinic_visit.referred_to if clinic_visit and clinic_visit.referred_to_id else item.slot.doctor
        doctors[assigned_doctor.name] += 1
        visit_labels = {"inperson": "حضوری", "video": "تصویری", "text": "متنی"}
        visit_types[visit_labels.get(item.visit_type, item.get_visit_type_display())] += 1
        weekdays[timezone.localtime(item.slot.start).weekday()] += 1
        for payment in item.payments.all():
            payment_statuses[payment.get_status_display()] += 1
            if payment.status == "paid":
                paid_amount += payment.amount
    days = [(start_day + timedelta(days=i)).isoformat() for i in range((end_day - start_day).days + 1)]
    weekday_names = ["دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه", "شنبه", "یکشنبه"]
    daily_rows = [{"label": day[5:], "value": daily[day]} for day in days]
    weekday_rows = [{"label": weekday_names[i], "value": weekdays[i]} for i in range(7)]
    refund_total = 0
    if role == "admin":
        appointment_ids = [item.pk for item in appointments]
        refunds = RefundRecord.objects.filter(
            payment__appointment_id__in=appointment_ids, status="refunded"
        )
        refund_total = sum(refunds.values_list("amount", flat=True))
    total = len(appointments)
    return render(request, "booking/analytics_dashboard.html", {
        "role": role, "start_day": start_day.isoformat(), "end_day": end_day.isoformat(),
        "appointment_total": total, "active_total": statuses["فعال"],
        "cancelled_total": statuses["لغوشده"], "daily_rows": daily_rows,
        "daily_max": max(daily.values(), default=0),
        "status_max": max(statuses.values(), default=0),
        "doctor_max": max(doctors.values(), default=0),
        "payment_max": max(payment_statuses.values(), default=0),
        "visit_max": max(visit_types.values(), default=0),
        "weekday_max": max(weekdays.values(), default=0),
        "status_rows": [{"label": k, "value": v} for k, v in statuses.items()],
        "doctor_rows": [{"label": k, "value": v} for k, v in doctors.most_common(8)],
        "payment_rows": [{"label": k, "value": v} for k, v in payment_statuses.items()],
        "visit_rows": [{"label": k, "value": v} for k, v in visit_types.items()],
        "weekday_rows": weekday_rows,
        "cancellation_rate": round(statuses["لغوشده"] * 100 / total, 1) if total else 0,
        "average_daily": round(total / len(days), 1) if days else 0,
        "can_export": role in {"admin", "reception"},
        "show_finance": role == "admin", "paid_amount": paid_amount,
        "refund_total": refund_total, "net_amount": max(0, paid_amount - refund_total),
    })


@login_required
@permission_required("booking.view_appointment", raise_exception=True)
@never_cache
@require_GET
def appointment_report_csv(request):
    if _staff_role(request.user) not in {"admin", "reception"}:
        return HttpResponseForbidden("دسترسی به خروجی پرونده‌ها مجاز نیست.")
    from datetime import date
    def parse_day(value):
        if not value:
            return None
        try:
            return date.fromisoformat(value)
        except (TypeError, ValueError):
            return False
    start_day, end_day = parse_day(request.GET.get("from")), parse_day(request.GET.get("to"))
    if start_day is False or end_day is False or (start_day and end_day and end_day < start_day):
        return JsonResponse({"error": "invalid_date_range"}, status=400)
    if start_day and end_day and (end_day - start_day).days > 366:
        return JsonResponse({"error": "date_range_too_large"}, status=400)
    rows = Appointment.objects.select_related("slot", "slot__doctor").prefetch_related("payments").order_by("slot__start")
    if start_day:
        rows = rows.filter(slot__start__date__gte=start_day)
    if end_day:
        rows = rows.filter(slot__start__date__lte=end_day)
    def safe_cell(value):
        value = "" if value is None else str(value)
        return "'" + value if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="clinic-appointments.csv"'
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(["appointment_id", "patient_name", "phone", "doctor", "specialty", "start", "visit_type", "cancelled", "payment_status", "payment_amount_irr"])
    for item in rows:
        payments = list(item.payments.all())
        writer.writerow([
            item.id, safe_cell(item.patient_name), safe_cell(item.phone), safe_cell(item.slot.doctor.name),
            safe_cell(item.slot.doctor.specialty), timezone.localtime(item.slot.start).isoformat(),
            item.visit_type, item.cancelled, ",".join(sorted({p.status for p in payments})),
            sum(p.amount for p in payments if p.status == "paid"),
        ])
    return response
