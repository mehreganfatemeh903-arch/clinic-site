from datetime import datetime, time, timedelta
import csv
import os
import secrets
from django.conf import settings
from django.core.cache import cache
from django.contrib.auth import get_user_model, login as auth_login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import check_password, make_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q, Sum, Case, When, Value, IntegerField
from django.db.models.functions import Coalesce
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from .models import Appointment, AuditEvent, Doctor, Payment, Slot, validate_public_slot
from .product_models import PatientProfile, PatientPhoneVerificationCode, ClinicVisit, VisitNote, PatientInvoice, RefundRecord, ClinicService, AppointmentMessage
from .notifications import enqueue_appointment_sms
from .product_forms import ContactInquiryForm, PatientRegistrationForm
from .sms_provider import SmsProviderError, send_verification_code



@never_cache
@require_http_methods(["GET", "POST"])
def patient_register(request):
    if request.user.is_authenticated:
        profile = PatientProfile.objects.filter(user=request.user).first()
        if profile:
            return redirect("patient_portal" if profile.phone_verified_at else "patient_phone_verification")
        return redirect("staff_dashboard")

    form = PatientRegistrationForm(request.POST or None)
    if request.method == "POST":
        if request.POST.get("website", "").strip():
            return redirect("login")
        if form.is_valid():
            try:
                with transaction.atomic():
                    user = get_user_model().objects.create_user(
                        username=form.cleaned_data["phone"],
                        email=form.cleaned_data["email"],
                        first_name=form.cleaned_data["full_name"],
                        password=form.cleaned_data["password1"],
                    )
                    profile = PatientProfile.objects.create(
                        user=user,
                        phone=form.cleaned_data["phone"],
                        email=form.cleaned_data["email"],
                    )
                    AuditEvent.objects.create(
                        action="patient_account_created",
                        actor_label="patient_self_registration",
                        details={"patient_profile_id": profile.pk, "privacy_policy_version": settings.PRIVACY_POLICY_VERSION, "consent": True},
                    )
            except IntegrityError:
                form.add_error(None, "ساخت حساب انجام نشد؛ ممکن است شماره یا ایمیل قبلاً ثبت شده باشد. وارد شوید یا با پذیرش تماس بگیرید.")
            else:
                auth_login(request, user, backend="django.contrib.auth.backends.ModelBackend")
                return redirect("patient_phone_verification")

    return render(request, "booking/patient_register.html", {"form": form}, status=400 if request.method == "POST" and form.errors else 200)



def _role(user):
    if user.is_superuser:
        return "admin"
    if user.is_active and user.groups.filter(name="Clinic Reception").exists():
        return "reception"
    if user.is_active and user.groups.filter(name="Clinic Doctor").exists():
        return "doctor"
    return None


@login_required
@never_cache
def patient_portal(request):
    profile = PatientProfile.objects.filter(user=request.user).first()
    if not profile:
        return HttpResponseForbidden("حساب بیمار به پرونده پذیرش متصل نشده است. با پذیرش تماس بگیرید.")
    if not profile.phone_verified_at:
        return render(request, "booking/patient_phone_verification.html", {
            "profile": profile,
            "phone_display": f"{profile.phone[:4]}•••{profile.phone[-2:]}",
            "verification_enabled": bool(settings.KAVENEGAR_API_KEY and settings.KAVENEGAR_VERIFY_TEMPLATE),
            "message": "برای حفاظت از سوابق، شماره تماس باید ابتدا توسط مدیریت مرکز احراز شود یا با کد پیامکی تأیید گردد.",
        }, status=403)
    appointments = Appointment.objects.filter(phone=profile.phone).select_related("slot__doctor", "clinic_visit").prefetch_related("payments").order_by("-slot__start")
    invoices = PatientInvoice.objects.filter(appointment__phone=profile.phone).select_related("appointment", "appointment__slot__doctor").order_by("-created_at")
    refunds = RefundRecord.objects.filter(payment__appointment__phone=profile.phone).select_related("payment")
    return render(request, "booking/patient_portal.html", {"profile": profile, "appointments": appointments, "invoices": invoices, "refunds": refunds, "now": timezone.now(), "video_enabled": settings.JITSI_ENABLED})

 

@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def patient_phone_verification(request):
    profile = PatientProfile.objects.filter(user=request.user).first()
    if not profile:
        return HttpResponseForbidden("حساب بیمار به پرونده پذیرش متصل نشده است. با پذیرش تماس بگیرید.")
    if profile.phone_verified_at:
        return redirect("patient_portal")

    enabled = bool(settings.KAVENEGAR_API_KEY and settings.KAVENEGAR_VERIFY_TEMPLATE)
    message = ""
    status = 200
    if request.method == "POST":
        action = request.POST.get("action", "")
        now = timezone.now()
        if not enabled and action == "send_code":
            message = "ارسال کد خودکار هنوز برای این مرکز پیکربندی نشده است؛ مدیریت مرکز باید شماره را پس از بررسی مستقل احراز کند."
            status = 503
        elif action == "send_code":
            code = None
            target_phone = ""
            # Serialize sends per patient so simultaneous requests cannot bypass
            # the per-profile quota or leave multiple active OTPs.
            with transaction.atomic():
                locked_profile = PatientProfile.objects.select_for_update().get(pk=profile.pk)
                recent_sends = PatientPhoneVerificationCode.objects.filter(
                    profile=locked_profile,
                    created_at__gte=now - timedelta(minutes=15),
                ).count()
                if recent_sends >= 3:
                    message = "برای دریافت کد، محدودیت موقت ارسال فعال شده است. کمی بعد دوباره تلاش کنید."
                    status = 429
                else:
                    code = f"{secrets.randbelow(900000) + 100000:06d}"
                    target_phone = locked_profile.phone
                    PatientPhoneVerificationCode.objects.filter(
                        profile=locked_profile, consumed_at__isnull=True
                    ).update(consumed_at=now)
                    verification = PatientPhoneVerificationCode.objects.create(
                        profile=locked_profile,
                        phone=target_phone,
                        code_hash=make_password(code),
                        expires_at=now + timedelta(minutes=5),
                    )
            if code is not None:
                try:
                    send_verification_code(target_phone, code)
                except SmsProviderError:
                    verification.consumed_at = timezone.now()
                    verification.save(update_fields=["consumed_at"])
                    message = "ارسال کد انجام نشد. تنظیمات یا اعتبار سرویس پیامک را بررسی کنید."
                    status = 503
                else:
                    message = "کد تأیید ارسال شد؛ تا پنج دقیقه فرصت دارید آن را وارد کنید."
        elif action == "verify_code":
            code = str(request.POST.get("code", "")).strip().translate(
                str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
            )
            if len(code) != 6 or not code.isdigit():
                message = "کد تأیید باید شش رقم باشد."
                status = 400
            else:
                with transaction.atomic():
                    # Use the same lock order as send_code (profile, then OTP)
                    # to avoid races and lock-order inversions.
                    locked_profile = PatientProfile.objects.select_for_update().get(pk=profile.pk)
                    verification = PatientPhoneVerificationCode.objects.select_for_update().filter(
                        profile=locked_profile,
                        phone=locked_profile.phone,
                        consumed_at__isnull=True,
                        expires_at__gt=now,
                        attempts__lt=5,
                    ).order_by("-created_at").first()
                    if not verification:
                        message = "کد فعالی پیدا نشد یا مهلت آن پایان یافته است. کد تازه درخواست کنید."
                        status = 400
                    elif verification.consumed_at or verification.expires_at <= now or verification.attempts >= 5:
                        message = "کد فعال نیست یا مهلت آن پایان یافته است."
                        status = 400
                    else:
                        verification.attempts += 1
                        if check_password(code, verification.code_hash):
                            verification.consumed_at = now
                            locked_profile.phone_verified_at = now
                            locked_profile.save(update_fields=["phone_verified_at"])
                            AuditEvent.objects.create(
                                action="patient_phone_verified",
                                actor_label=request.user.get_username()[:100],
                                details={"patient_profile_id": profile.pk, "method": "kavenegar_otp"},
                            )
                            verification.save(update_fields=["attempts", "consumed_at"])
                            return redirect("patient_portal")
                        verification.save(update_fields=["attempts"])
                        message = "کد واردشده صحیح نیست."
                        if verification.attempts >= 5:
                            verification.consumed_at = now
                            verification.save(update_fields=["consumed_at"])
                            message = "تعداد تلاش‌های مجاز تمام شد؛ کد تازه درخواست کنید."
                        status = 400
        else:
            message = "درخواست نامعتبر است."
            status = 400

    return render(request, "booking/patient_phone_verification.html", {
        "profile": profile,
        "phone_display": f"{profile.phone[:4]}•••{profile.phone[-2:]}",
        "verification_enabled": enabled,
        "message": message,
    }, status=status)


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def _local_day_bounds(day=None):
    """Return timezone-aware half-open bounds for a local calendar day."""
    day = day or timezone.localdate()
    current_tz = timezone.get_current_timezone()
    day_start = timezone.make_aware(datetime.combine(day, time.min), current_tz)
    day_end = timezone.make_aware(
        datetime.combine(day + timedelta(days=1), time.min),
        current_tz,
    )
    return day_start, day_end


def reception_queue(request):
    if _role(request.user) not in {"admin", "reception"}:
        return HttpResponseForbidden("دسترسی پذیرش مجاز نیست.")
    today = timezone.localdate()
    day_start, day_end = _local_day_bounds(today)
    todays_appointments = Appointment.objects.filter(
        slot__start__gte=day_start,
        slot__start__lt=day_end,
        cancelled=False,
    )
    for appointment in todays_appointments.iterator():
        ClinicVisit.objects.get_or_create(appointment=appointment)
    visits = (
        ClinicVisit.objects.filter(
            appointment__slot__start__gte=day_start,
            appointment__slot__start__lt=day_end,
            appointment__cancelled=False,
        )
        .annotate(status_order=Case(
            When(status="waiting", then=Value(0)),
            When(status="in_progress", then=Value(1)),
            When(status="scheduled", then=Value(2)),
            When(status="completed", then=Value(3)),
            When(status="cancelled", then=Value(4)),
            default=Value(5),
            output_field=IntegerField(),
        ))
        .select_related("appointment", "appointment__slot__doctor", "referred_to")
        .order_by("status_order", "queue_number", "appointment__slot__start")
    )
    message = ""
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            with transaction.atomic():
                visit = get_object_or_404(
                    ClinicVisit.objects.select_for_update().select_related("appointment").filter(
                        appointment__slot__start__gte=day_start,
            appointment__slot__start__lt=day_end,
                        appointment__cancelled=False,
                    ),
                    pk=request.POST.get("visit"),
                )
                if action == "check_in":
                    first_check_in = visit.checked_in_at is None
                    visit.check_in()
                    if first_check_in:
                        enqueue_appointment_sms(visit.appointment, "checked_in")
                        AuditEvent.objects.create(
                            action="visit_checked_in", appointment=visit.appointment,
                            actor_label=request.user.get_username()[:100],
                            details={"queue_number": visit.queue_number},
                        )
                    message = "حضور بیمار ثبت شد و در صف انتظار قرار گرفت."
                elif action == "refer":
                    doctor = get_object_or_404(
                        Doctor.objects.filter(is_active=True),
                        pk=request.POST.get("doctor"),
                    )
                    if visit.status not in {"waiting", "in_progress"}:
                        message = "ابتدا حضور بیمار را ثبت کنید؛ سپس ارجاع انجام می‌شود."
                    else:
                        previous_doctor_id = visit.referred_to_id
                        visit.referred_to = doctor
                        visit.reception_note = request.POST.get("reception_note", "").strip()[:500]
                        visit.status = "waiting"
                        visit.save(update_fields=["referred_to", "reception_note", "status", "updated_at"])
                        if previous_doctor_id != doctor.pk:
                            enqueue_appointment_sms(visit.appointment, "referred")
                            AuditEvent.objects.create(
                                action="visit_referred", appointment=visit.appointment,
                                actor_label=request.user.get_username()[:100],
                                details={"doctor_id": doctor.pk},
                            )
                        message = f"بیمار با موفقیت به {doctor.name} ارجاع شد."
                elif action == "cancel":
                    if visit.status in {"completed", "cancelled"}:
                        message = "مراجعه پایان‌یافته یا لغوشده قابل لغو مجدد نیست."
                    else:
                        previous_status = visit.status
                        visit.status = "cancelled"
                        visit.save(update_fields=["status", "updated_at"])
                        enqueue_appointment_sms(visit.appointment, "visit_cancelled")
                        AuditEvent.objects.create(
                            action="visit_cancelled", appointment=visit.appointment,
                            actor_label=request.user.get_username()[:100],
                            details={"previous_status": previous_status},
                        )
                        message = "وضعیت مراجعه لغو شد."
                else:
                    message = "درخواست نامعتبر است."
        except (ValueError, TypeError):
            message = "شناسه یا اطلاعات عملیات معتبر نیست."
    return render(request, "booking/reception_queue.html", {
        "visits": visits, "message": message, "today": today,
        "doctors": Doctor.objects.filter(is_active=True).order_by("name"),
    })


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def doctor_workspace(request):
    if _role(request.user) not in {"doctor", "admin"}:
        return HttpResponseForbidden("دسترسی پزشک مجاز نیست.")
    doctor = Doctor.objects.filter(user=request.user, is_active=True).first()
    if not doctor and not request.user.is_superuser:
        return HttpResponseForbidden("پروفایل پزشک فعال به حساب شما متصل نیست.")
    if request.user.is_superuser:
        doctor_id = request.GET.get("doctor")
        doctor = get_object_or_404(Doctor, pk=doctor_id, is_active=True) if doctor_id else Doctor.objects.filter(is_active=True).first()
    if not doctor:
        return render(request, "booking/doctor_workspace.html", {"doctor": None, "appointments": [], "message": "پزشک فعالی برای نمایش وجود ندارد."})
    appointments = Appointment.objects.filter(cancelled=False).filter(
        models_q_for_doctor(doctor)
    ).select_related("slot", "clinic_visit").prefetch_related("clinical_notes", "payments").order_by("-slot__start")[:100]
    message = ""
    if request.method == "POST":
        note = request.POST.get("note", "").strip()
        if not note:
            message = "یادداشت ویزیت نمی‌تواند خالی باشد."
        else:
            with transaction.atomic():
                appointment = get_object_or_404(
                    Appointment.objects.select_for_update().select_related("slot"),
                    pk=request.POST.get("appointment"),
                    cancelled=False,
                )
                visit = ClinicVisit.objects.select_for_update().filter(appointment=appointment).first()
                assigned_doctor_id = visit.referred_to_id if visit and visit.referred_to_id else appointment.slot.doctor_id
                if assigned_doctor_id != doctor.pk:
                    raise PermissionDenied("این پرونده در حال حاضر به پزشک دیگری اختصاص دارد.")
                if visit and visit.status in {"completed", "cancelled"}:
                    message = "این مراجعه بسته شده است؛ برای ثبت اصلاحیه باید فرایند الحاقیه مستقل تعریف شود."
                else:
                    if visit is None:
                        visit, _ = ClinicVisit.objects.get_or_create(appointment=appointment)
                        visit = ClinicVisit.objects.select_for_update().get(pk=visit.pk)
                    final_note = request.POST.get("is_final") == "yes"
                    VisitNote.objects.create(
                        appointment=appointment,
                        doctor=doctor,
                        author=request.user,
                        diagnosis=request.POST.get("diagnosis", "").strip()[:500],
                        note=note,
                        prescription=request.POST.get("prescription", "").strip(),
                        is_final=final_note,
                    )
                    visit.status = "completed" if final_note else "in_progress"
                    visit.save(update_fields=["status", "updated_at"])
                    AuditEvent.objects.create(
                        action="clinical_note_created", appointment=appointment,
                        actor_label=request.user.get_username()[:100],
                        details={"doctor_id": doctor.pk, "final": final_note},
                    )
                    message = "یادداشت در پرونده ثبت شد."
    return render(request, "booking/doctor_workspace.html", {
        "doctor": doctor, "appointments": appointments, "message": message, "video_enabled": settings.JITSI_ENABLED,
    })


def models_q_for_doctor(doctor):
    # A referral transfers the active assignment to the receiving doctor.
    original_assignment = Q(slot__doctor=doctor) & (
        Q(clinic_visit__isnull=True) | Q(clinic_visit__referred_to__isnull=True)
    )
    return original_assignment | Q(clinic_visit__referred_to=doctor)


def _finance_report_queryset(request):
    """Shared, validated filters for the financial dashboard and CSV export."""
    from django.utils.dateparse import parse_date

    payment_qs = Payment.objects.filter(status="paid").select_related(
        "appointment", "appointment__slot__doctor", "invoice"
    )
    refund_qs = RefundRecord.objects.filter(status="refunded").select_related(
        "payment", "payment__appointment", "payment__appointment__slot__doctor"
    )
    refund_history = RefundRecord.objects.select_related(
        "payment", "payment__appointment", "payment__appointment__slot__doctor"
    )
    invoice_qs = PatientInvoice.objects.select_related(
        "appointment", "appointment__slot__doctor"
    )
    doctor_id = request.GET.get("doctor", "").strip()
    date_from_raw = request.GET.get("date_from", "").strip()
    date_to_raw = request.GET.get("date_to", "").strip()
    date_from, date_to = parse_date(date_from_raw), parse_date(date_to_raw)
    filter_error = ""
    if date_from_raw and not date_from:
        filter_error = "تاریخ شروع معتبر نیست."
    if date_to_raw and not date_to:
        filter_error = "تاریخ پایان معتبر نیست."
    if date_from and date_to and date_from > date_to:
        filter_error = "تاریخ شروع نباید بعد از تاریخ پایان باشد."
        date_from = date_to = None
    if not filter_error:
        if date_from:
            payment_qs = payment_qs.filter(created_at__date__gte=date_from)
            refund_qs = refund_qs.filter(processed_at__date__gte=date_from)
            refund_history = refund_history.filter(created_at__date__gte=date_from)
            invoice_qs = invoice_qs.filter(created_at__date__gte=date_from)
        if date_to:
            payment_qs = payment_qs.filter(created_at__date__lte=date_to)
            refund_qs = refund_qs.filter(processed_at__date__lte=date_to)
            refund_history = refund_history.filter(created_at__date__lte=date_to)
            invoice_qs = invoice_qs.filter(created_at__date__lte=date_to)
    if doctor_id:
        if not doctor_id.isdigit():
            filter_error = filter_error or "پزشک انتخاب‌شده معتبر نیست."
        else:
            payment_qs = payment_qs.filter(appointment__slot__doctor_id=int(doctor_id))
            refund_qs = refund_qs.filter(payment__appointment__slot__doctor_id=int(doctor_id))
            refund_history = refund_history.filter(payment__appointment__slot__doctor_id=int(doctor_id))
            invoice_qs = invoice_qs.filter(appointment__slot__doctor_id=int(doctor_id))
    return {
        "payments": payment_qs, "refunds": refund_qs, "refund_history": refund_history, "invoices": invoice_qs,
        "date_from": date_from_raw, "date_to": date_to_raw,
        "selected_doctor": doctor_id, "filter_error": filter_error,
    }


@login_required
@never_cache
def finance_dashboard(request):
    if _role(request.user) != "admin":
        raise PermissionDenied("فقط مدیر سامانه به گزارش مالی دسترسی دارد.")
    report = _finance_report_queryset(request)
    payment_qs, refund_qs, invoice_qs = report["payments"], report["refunds"], report["invoices"]
    paid_total = payment_qs.aggregate(total=Coalesce(Sum("amount"), 0))["total"]
    refunded_total = refund_qs.aggregate(total=Coalesce(Sum("amount"), 0))["total"]
    net_paid_total = max(0, paid_total - refunded_total)
    invoices = invoice_qs.order_by("-created_at")[:200]
    refunds = report["refund_history"].order_by("-created_at")[:200]
    appointments = Appointment.objects.select_related("slot", "slot__doctor").order_by("-slot__start")[:200]
    invoiceable_appointments = (
        Appointment.objects.filter(cancelled=False)
        .exclude(invoices__isnull=False)
        .select_related("slot", "slot__doctor")
        .order_by("-slot__start")
    )
    if report["selected_doctor"]:
        invoiceable_appointments = invoiceable_appointments.filter(slot__doctor_id=report["selected_doctor"])
    if report["date_from"]:
        from django.utils.dateparse import parse_date
        parsed_from = parse_date(report["date_from"])
        if parsed_from:
            invoiceable_appointments = invoiceable_appointments.filter(slot__start__date__gte=parsed_from)
    if report["date_to"]:
        from django.utils.dateparse import parse_date
        parsed_to = parse_date(report["date_to"])
        if parsed_to:
            invoiceable_appointments = invoiceable_appointments.filter(slot__start__date__lte=parsed_to)
    invoiceable_appointments = invoiceable_appointments[:200]
    doctor_totals = payment_qs.values("appointment__slot__doctor__name").annotate(
        total=Coalesce(Sum("amount"), 0)
    ).order_by("-total")
    unallocated = payment_qs.filter(invoice__isnull=True)
    context = {
        **report,
        "invoices": invoices, "refunds": refunds, "appointments": appointments,
        "invoiceable_appointments": invoiceable_appointments,
        "doctors": Doctor.objects.filter(is_active=True).order_by("name"),
        "doctor_totals": doctor_totals,
        "paid_total": paid_total, "refunded_total": refunded_total,
        "net_paid_total": net_paid_total,
        "unallocated_total": unallocated.aggregate(total=Coalesce(Sum("amount"), 0))["total"],
        "unallocated_count": unallocated.count(),
    }
    return render(request, "booking/finance_dashboard.html", context)


@login_required
@never_cache
def finance_export_csv(request):
    if _role(request.user) != "admin":
        raise PermissionDenied("فقط مدیر سامانه به خروجی مالی دسترسی دارد.")
    report = _finance_report_queryset(request)
    if report["filter_error"]:
        return HttpResponse(report["filter_error"], status=400, content_type="text/plain; charset=utf-8")
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response.write("\ufeff")
    response["Content-Disposition"] = 'attachment; filename="araman-finance-ledger.csv"'
    writer = csv.writer(response)
    writer.writerow(["نوع", "تاریخ", "بیمار", "پزشک", "شماره فاکتور", "مبلغ (ریال)", "وضعیت", "شناسه پیگیری"])
    def safe_cell(value):
        value = str(value or "")
        return "'" + value if value[:1] in {"=", "+", "-", "@", "\t", "\r"} else value
    for payment in report["payments"].order_by("created_at"):
        writer.writerow([
            "پرداخت", payment.paid_at or payment.created_at,
            safe_cell(payment.appointment.patient_name), safe_cell(payment.appointment.slot.doctor.name),
            safe_cell(payment.invoice.number if payment.invoice_id else "بدون فاکتور"),
            payment.amount, payment.get_status_display(),
            safe_cell(payment.gateway_ref or payment.reference),
        ])
    for refund in report["refunds"].order_by("processed_at"):
        writer.writerow([
            "استرداد", refund.processed_at or refund.created_at,
            safe_cell(refund.payment.appointment.patient_name),
            safe_cell(refund.payment.appointment.slot.doctor.name),
            safe_cell(refund.payment.invoice.number if refund.payment.invoice_id else "بدون فاکتور"),
            -refund.amount, refund.get_status_display(), safe_cell(refund.processor_note),
        ])
    return response


@login_required
@never_cache
@require_POST
def create_patient_invoice(request):
    if _role(request.user) != "admin":
        raise PermissionDenied
    try:
        appointment_id = int(request.POST.get("appointment", ""))
        subtotal = int(request.POST.get("subtotal", "0"))
        discount = int(request.POST.get("discount", "0"))
        if subtotal < 1 or discount < 0 or discount >= subtotal:
            raise ValueError
    except (ValueError, TypeError):
        return HttpResponseForbidden("اطلاعات نوبت یا مبلغ فاکتور معتبر نیست.")

    # Serialize invoice issuance per appointment. Invoice balances are derived
    # from that appointment's payment ledger, so a second invoice would count
    # the same payments again and make the financial position ambiguous.
    with transaction.atomic():
        appointment = get_object_or_404(
            Appointment.objects.select_for_update().select_related("slot"),
            pk=appointment_id,
        )
        if appointment.cancelled:
            return HttpResponseForbidden("برای نوبت لغوشده امکان صدور فاکتور وجود ندارد.")
        if PatientInvoice.objects.filter(appointment=appointment).exists():
            return HttpResponse("برای این نوبت قبلاً فاکتور صادر شده است؛ فاکتور جدید تکراری مجاز نیست.", status=409)
        invoice = PatientInvoice.objects.create(
            appointment=appointment,
            subtotal=subtotal,
            discount=discount,
            status="issued",
            issued_at=timezone.now(),
            created_by=request.user,
            description=request.POST.get("description", "").strip()[:500],
        )
        # Legacy booking payments are allocated only when the entire set fits
        # inside this invoice; never silently create an overpaid invoice.
        unallocated = Payment.objects.select_for_update().filter(
            appointment=appointment, invoice__isnull=True
        )
        existing_total = sum(unallocated.values_list("amount", flat=True))
        if existing_total <= invoice.total:
            unallocated.update(invoice=invoice)
            invoice.refresh_payment_status()
        AuditEvent.objects.create(
            action="invoice_issued", appointment=appointment,
            actor_label=request.user.get_username()[:100],
            details={"invoice_id": invoice.pk, "total": invoice.total},
        )
    return redirect("finance_dashboard")


@login_required
@never_cache
@require_POST
def request_refund(request, payment_id):
    is_admin = _role(request.user) == "admin"
    profile = None if is_admin else PatientProfile.objects.filter(user=request.user).first()
    if not is_admin and not profile:
        raise PermissionDenied("حساب بیمار به پرونده معتبر متصل نیست.")
    if not is_admin and not profile.phone_verified_at:
        raise PermissionDenied("برای ثبت درخواست مالی، ابتدا باید شماره تماس توسط مدیریت مرکز احراز شود.")
    reason = request.POST.get("reason", "").strip()[:1000]
    try:
        amount = int(request.POST.get("amount", "0"))
    except (TypeError, ValueError):
        amount = 0
    with transaction.atomic():
        payments = Payment.objects.select_for_update().filter(pk=payment_id, status="paid")
        if not is_admin:
            payments = payments.filter(appointment__phone=profile.phone)
        payment = get_object_or_404(payments)
        already = sum(payment.refund_records.filter(status__in=["requested", "approved", "refunded"]).values_list("amount", flat=True))
        if not reason or amount < 1 or already + amount > payment.amount:
            return HttpResponseForbidden("مبلغ یا دلیل استرداد معتبر نیست.")
        refund = RefundRecord.objects.create(payment=payment, amount=amount, reason=reason)
        AuditEvent.objects.create(
            action="refund_requested", payment=payment,
            actor_label=request.user.get_username()[:100],
            details={"refund_id": refund.pk, "amount": amount},
        )
    return redirect("finance_dashboard" if is_admin else "patient_portal")


@login_required
@never_cache
@require_POST
def process_refund(request, refund_id):
    if _role(request.user) != "admin":
        raise PermissionDenied
    action = request.POST.get("action")
    note = request.POST.get("processor_note", "").strip()[:500]
    with transaction.atomic():
        # Keep the same lock order as request_refund: payment first, refund second.
        # This serializes all refund transitions for one payment and prevents
        # concurrent invoice refreshes from observing partial refund totals.
        payment_id = RefundRecord.objects.filter(pk=refund_id).values_list("payment_id", flat=True).first()
        if payment_id is None:
            from django.http import Http404
            raise Http404
        payment = get_object_or_404(
            Payment.objects.select_for_update().select_related("invoice"),
            pk=payment_id,
        )
        refund = get_object_or_404(
            RefundRecord.objects.select_for_update(),
            pk=refund_id,
            payment_id=payment.pk,
        )
        if refund.status != "requested" and action in {"approve", "reject"}:
            return HttpResponseForbidden("این درخواست قبلاً تعیین تکلیف شده است.")
        if action == "approve":
            refund.status = "approved"
        elif action == "reject":
            refund.status = "rejected"
        elif action == "mark_refunded":
            if refund.status != "approved" or request.POST.get("external_confirmed") != "yes":
                return HttpResponseForbidden("ثبت استرداد فقط پس از انجام واقعی بازپرداخت و تأیید آن مجاز است.")
            refund.status = "refunded"
        else:
            return HttpResponseForbidden("عملیات نامعتبر است.")
        refund.processed_by = request.user
        refund.processor_note = note
        refund.processed_at = timezone.now()
        refund.save(update_fields=["status", "processed_by", "processor_note", "processed_at"])
        if payment.invoice_id:
            payment.invoice.refresh_payment_status()
        audit_action = {
            "approve": "refund_approved",
            "reject": "refund_rejected",
            "mark_refunded": "refund_completed",
        }[action]
        AuditEvent.objects.create(
            action=audit_action, payment=payment,
            actor_label=request.user.get_username()[:100],
            details={"refund_id": refund.pk, "amount": refund.amount},
        )
    return redirect("finance_dashboard")


def about_page(request):
    body = os.environ.get("CLINIC_ABOUT_TEXT", "").strip()[:3000] or (
        "آرامان بستری برای مدیریت ارتباط بیمار، پزشک و پذیرش است. شرح رسمی تاریخچه، مجوزها و معرفی مرکز باید توسط مدیریت تکمیل شود."
    )
    return render(request, "booking/public_info.html", {
        "page_key": "about", "page_title": "درباره مرکز",
        "heading": "مراقبت بهتر، با تجربه‌ای منظم‌تر", "body": body,
        "notice": "اطلاعات هویتی، مجوزها و معرفی مرکز باید پیش از انتشار توسط مدیریت تأیید شود.",
    })


def services_page(request):
    body = os.environ.get("CLINIC_SERVICES_TEXT", "").strip()[:3000] or (
        "برای مشاهده خدمات فعال، زمان‌های قابل رزرو و جزئیات هر خدمت با پذیرش مرکز هماهنگ کنید. هیچ خدمت یا تعرفه‌ای بدون تأیید مرکز اعلام نمی‌شود."
    )
    services = ClinicService.objects.filter(is_active=True, is_published=True).prefetch_related("doctors")
    service_doctors = Doctor.objects.filter(is_active=True).exclude(specialty="").order_by("specialty", "name")
    return render(request, "booking/public_info.html", {
        "page_key": "services", "page_title": "خدمات مرکز",
        "heading": "خدمات و نوبت‌دهی", "body": body,
        "services": services,
        "service_doctors": service_doctors,
        "notice": "فقط خدمات فعال و منتشرشده توسط مدیریت نمایش داده می‌شوند. قیمت و مدت فقط در صورت ثبت و تأیید مرکز نمایش داده می‌شود.",
    })


@never_cache
@require_http_methods(["GET", "POST"])
def contact_page(request):
    body = os.environ.get("CLINIC_CONTACT_TEXT", "").strip()[:2000] or (
        "برای هماهنگی نوبت، تغییر زمان یا پرسش درباره خدمات، از راه‌های ارتباطی رسمی ثبت‌شده توسط مرکز استفاده کنید."
    )
    form = ContactInquiryForm(request.POST or None)
    inquiry_saved = False
    if request.method == "POST":
        # Honeypot submissions receive a neutral confirmation but are never stored.
        if request.POST.get("website", "").strip():
            inquiry_saved = True
        elif form.is_valid():
            form.save()
            inquiry_saved = True
            form = ContactInquiryForm()
    return render(request, "booking/public_info.html", {
        "page_key": "contact", "page_title": "ارتباط با مرکز",
        "heading": "در ارتباط باشید", "body": body,
        "notice": "پیام‌های ثبت‌شده فقط در صندوق پیگیری مدیریت سامانه نگهداری می‌شوند؛ ثبت پیام به معنی ارسال ایمیل یا پیامک نیست.",
        "contact_form": form,
        "inquiry_saved": inquiry_saved,
    })


def privacy_page(request):
    return render(request, "booking/public_info.html", {
        "page_key": "privacy", "page_title": "سیاست حریم خصوصی",
        "heading": "حریم خصوصی و داده‌های شما",
        "body": (
            "سامانه برای ثبت و مدیریت نوبت، نام، شماره تماس، پزشک، زمان انتخابی و وضعیت پرداخت را پردازش می‌کند؛ نشانی ایمیل اختیاری است و فقط در صورت ورود بیمار و رضایت جداگانه برای اعلان‌های مربوط به نوبت نگهداری و استفاده می‌شود. "
            "پیوند خصوصی مدیریت نوبت مانند یک رمز دسترسی است و نباید در اختیار دیگران قرار گیرد. پذیرش سیاست حریم خصوصی و نسخه آن هنگام ثبت نوبت همراه زمان پذیرش ذخیره می‌شود. "
            "دسترسی کارکنان بر اساس نقش تعریف شده است؛ یادداشت‌های بالینی فقط در فضای مجاز پزشک نگهداری می‌شوند. "
            "پیام‌های گفت‌وگوی متنی فقط برای بیمار دارای شماره احرازشده و پزشک تخصیص‌یافته به نوبت متنیِ پرداخت‌شده قابل مشاهده است؛ پیام‌ها بدون فایل پیوست ذخیره می‌شوند و برای ممیزی رویداد ثبت می‌شود. "
            "ارسال پیامک تا زمان اتصال ارائه‌دهنده واقعی فعال نیست. اعلان ایمیلی فقط با رضایت جداگانه بیمار و پس از پیکربندی SMTP ارسال می‌شود. راهنمای AI به‌صورت پیش‌فرض خاموش است؛ "
            "در صورت فعال‌سازی، فقط پرسش عمومیِ بدون شناسه‌های رایج برای ارائه‌دهنده پیکربندی‌شده ارسال می‌شود. "
            "پیام‌های فرم تماس همراه نام، راه تماس، متن پیام، زمان و نسخه رضایت برای پیگیری در پنل مدیریت ذخیره می‌شوند؛ "
            "سیاست نگهداری، روش درخواست اصلاح یا حذف و اطلاعات مسئول پردازش باید پیش از انتشار عمومی توسط کلینیک تکمیل شود."
        ),
        "notice": "این متن پیش‌نویس فنی است، نه مشاوره حقوقی؛ پیش از استفاده واقعی باید با قوانین محل فعالیت و رویه‌های کلینیک تطبیق داده شود.",
    })


def terms_page(request):
    return render(request, "booking/public_info.html", {
        "page_key": "terms", "page_title": "شرایط استفاده",
        "heading": "شرایط استفاده از سامانه",
        "body": (
            "کاربر باید اطلاعات تماس درست وارد کند و پیوند خصوصی پیگیری نوبت را محرمانه نگه دارد. "
            "ظرفیت در لحظه ثبت دوباره بررسی می‌شود. ثبت درخواست به معنی پرداخت موفق نیست؛ "
            "پرداخت فقط پس از اتصال درگاه واقعی یا تأیید دستی رسید توسط کارکنان ثبت می‌شود. "
            "گفت‌وگوی متنی داخلی فقط برای نوبت متنیِ پرداخت‌شده و شرکت‌کنندگان مجاز فعال است؛ ویزیت تصویری فقط پس از استقرار Jitsi و آزمون عملیاتی در دسترس خواهد بود. "
            "پیام‌های متنی جایگزین خدمات فوریت پزشکی نیستند و این سامانه ابزار تشخیص یا تجویز پزشکی نیست."
        ),
        "notice": "سیاست لغو، بازپرداخت، مسئولیت‌ها و شرایط حقوقی باید پیش از بهره‌برداری توسط مالک مرکز و مشاور حقوقی بازبینی و تکمیل شود.",
    })



@never_cache
def doctor_detail(request, doctor_id):
    """Public, data-backed doctor profile; never invent credentials or biographies."""
    doctor = get_object_or_404(Doctor, pk=doctor_id, is_active=True)
    now = timezone.now()
    candidates = (
        Slot.objects.filter(
            doctor=doctor,
            start__gt=now,
            start__lt=now + timedelta(days=14),
        )
        .exclude(appointments__cancelled=False)
        .select_related("doctor")
        .order_by("start")[:200]
    )
    available_slots = []
    for candidate in candidates:
        try:
            validate_public_slot(candidate, now=now)
        except ValidationError:
            continue
        available_slots.append(candidate)
        if len(available_slots) == 8:
            break
    return render(request, "booking/doctor_detail.html", {
        "doctor": doctor,
        "available_slots": available_slots,
        "availability_checked_at": now,
    })


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def appointment_text_chat(request, appointment_id):
    """Private text consultation for the verified patient and currently assigned doctor."""
    appointment = get_object_or_404(
        Appointment.objects.select_related("slot__doctor", "clinic_visit"),
        pk=appointment_id, cancelled=False, visit_type="text",
    )
    if not Payment.objects.filter(appointment=appointment, status="paid").exists():
        return HttpResponseForbidden("گفت‌وگوی متنی فقط پس از تأیید پرداخت فعال می‌شود.")
    visit = getattr(appointment, "clinic_visit", None)
    if visit and visit.status in {"completed", "cancelled"}:
        return HttpResponseForbidden("گفت‌وگوی این مراجعه بسته شده است.")

    role = _role(request.user)
    profile = PatientProfile.objects.filter(user=request.user).first() if role is None else None
    if profile:
        if not profile.phone_verified_at or profile.phone != appointment.phone:
            raise PermissionDenied("شماره احرازشده حساب با نوبت مطابقت ندارد.")
        participant_role = "patient"
    elif role == "doctor":
        doctor = Doctor.objects.filter(user=request.user, is_active=True).first()
        visit = getattr(appointment, "clinic_visit", None)
        assigned_doctor_id = visit.referred_to_id if visit and visit.referred_to_id else appointment.slot.doctor_id
        if not doctor or doctor.pk != assigned_doctor_id:
            raise PermissionDenied("این نوبت به پزشک دیگری اختصاص دارد.")
        participant_role = "doctor"
    else:
        raise PermissionDenied("فقط بیمار احرازشده و پزشک تخصیص‌یافته به گفت‌وگو دسترسی دارند.")

    if request.method == "POST":
        body = request.POST.get("body", "").strip()
        if not body or len(body) > 2000:
            return HttpResponse("متن پیام باید بین ۱ تا ۲۰۰۰ نویسه باشد.", status=400)
        key = f"araman-chat:{request.user.pk}:{appointment.pk}"
        try:
            if not cache.add(key, 1, timeout=600):
                count = cache.incr(key)
                if count > 20:
                    return HttpResponse("محدودیت ارسال پیام فعال است؛ کمی بعد دوباره تلاش کنید.", status=429)
        except Exception:
            return HttpResponse("سامانه محدودیت ارسال موقتاً در دسترس نیست؛ ارسال پیام متوقف شد.", status=503)
        with transaction.atomic():
            AppointmentMessage.objects.create(appointment=appointment, sender=request.user, body=body)
            AuditEvent.objects.create(
                action="chat_message_sent", appointment=appointment,
                actor_label=request.user.get_username()[:100],
                details={"role": participant_role, "message_length": len(body)},
            )
        return redirect("appointment_text_chat", appointment_id=appointment.pk)

    # Fetch the newest 200 messages, then render that window chronologically.
    messages = list(
        AppointmentMessage.objects.filter(appointment=appointment)
        .select_related("sender").order_by("-created_at", "-pk")[:200]
    )
    messages.reverse()
    return render(request, "booking/appointment_text_chat.html", {
        "appointment": appointment, "messages": messages, "participant_role": participant_role,
    })
