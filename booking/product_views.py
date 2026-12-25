from datetime import timedelta
import os
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q, Sum, Case, When, Value, IntegerField
from django.db.models.functions import Coalesce
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from .models import Appointment, AuditEvent, Doctor, Payment, Slot, validate_public_slot
from .product_models import PatientProfile, ClinicVisit, VisitNote, PatientInvoice, RefundRecord
from .notifications import enqueue_appointment_sms
from .product_forms import ContactInquiryForm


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
    appointments = Appointment.objects.filter(phone=profile.phone).select_related("slot__doctor", "clinic_visit").prefetch_related("payments").order_by("-slot__start")
    invoices = PatientInvoice.objects.filter(appointment__phone=profile.phone).select_related("appointment", "appointment__slot__doctor").order_by("-created_at")
    refunds = RefundRecord.objects.filter(payment__appointment__phone=profile.phone).select_related("payment")
    return render(request, "booking/patient_portal.html", {"profile": profile, "appointments": appointments, "invoices": invoices, "refunds": refunds, "now": timezone.now()})


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def reception_queue(request):
    if _role(request.user) not in {"admin", "reception"}:
        return HttpResponseForbidden("دسترسی پذیرش مجاز نیست.")
    today = timezone.localdate()
    todays_appointments = Appointment.objects.filter(slot__start__date=today, cancelled=False)
    for appointment in todays_appointments.iterator():
        ClinicVisit.objects.get_or_create(appointment=appointment)
    visits = (
        ClinicVisit.objects.filter(
            appointment__slot__start__date=today,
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
                        appointment__slot__start__date=today,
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
    ).select_related("slot", "clinic_visit").prefetch_related("clinical_notes").order_by("-slot__start")[:100]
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
        "doctor": doctor, "appointments": appointments, "message": message,
    })


def models_q_for_doctor(doctor):
    # A referral transfers the active assignment to the receiving doctor.
    original_assignment = Q(slot__doctor=doctor) & (
        Q(clinic_visit__isnull=True) | Q(clinic_visit__referred_to__isnull=True)
    )
    return original_assignment | Q(clinic_visit__referred_to=doctor)


@login_required
@never_cache
def finance_dashboard(request):
    if _role(request.user) != "admin":
        raise PermissionDenied("فقط مدیر سامانه به گزارش مالی دسترسی دارد.")
    invoices = PatientInvoice.objects.select_related("appointment", "appointment__slot__doctor").order_by("-created_at")[:200]
    refunds = RefundRecord.objects.select_related("payment", "payment__appointment").order_by("-created_at")[:200]
    appointments = Appointment.objects.select_related("slot", "slot__doctor").order_by("-slot__start")[:200]
    invoiceable_appointments = (
        Appointment.objects.filter(cancelled=False)
        .exclude(invoices__isnull=False)
        .select_related("slot", "slot__doctor")
        .order_by("-slot__start")[:200]
    )
    paid_payments = Payment.objects.filter(status="paid").annotate(
        refunded=Coalesce(
            Sum("refund_records__amount", filter=Q(refund_records__status="refunded")),
            0,
        )
    )
    paid_total = sum(item.amount for item in paid_payments)
    refunded_total = sum(item.refunded for item in paid_payments)
    net_paid_total = max(0, paid_total - refunded_total)
    return render(request, "booking/finance_dashboard.html", {
        "invoices": invoices, "refunds": refunds, "appointments": appointments,
        "invoiceable_appointments": invoiceable_appointments,
        "paid_total": paid_total, "refunded_total": refunded_total,
        "net_paid_total": net_paid_total,
    })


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
        if subtotal < 0 or discount < 0 or discount > subtotal:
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
        refund = get_object_or_404(RefundRecord.objects.select_for_update().select_related("payment"), pk=refund_id)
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
        audit_action = {
            "approve": "refund_approved",
            "reject": "refund_rejected",
            "mark_refunded": "refund_completed",
        }[action]
        AuditEvent.objects.create(
            action=audit_action, payment=refund.payment,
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
    service_doctors = Doctor.objects.filter(is_active=True).exclude(specialty="").order_by("specialty", "name")
    return render(request, "booking/public_info.html", {
        "page_key": "services", "page_title": "خدمات مرکز",
        "heading": "خدمات و نوبت‌دهی", "body": body,
        "service_doctors": service_doctors,
        "notice": "فهرست تخصص‌ها از پزشکان فعال ثبت‌شده ساخته می‌شود. شرح خدمات، تعرفه‌ها و شرایط ارائه هر خدمت باید توسط مرکز تأیید شود.",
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
            "سامانه برای ثبت و مدیریت نوبت، نام، شماره تماس، پزشک و زمان انتخابی و وضعیت پرداخت را پردازش می‌کند. "
            "پیوند خصوصی مدیریت نوبت مانند یک رمز دسترسی است و نباید در اختیار دیگران قرار گیرد. پذیرش سیاست حریم خصوصی و نسخه آن هنگام ثبت نوبت همراه زمان پذیرش ذخیره می‌شود. "
            "دسترسی کارکنان بر اساس نقش تعریف شده است؛ یادداشت‌های بالینی فقط در فضای مجاز پزشک نگهداری می‌شوند. "
            "ارسال پیامک تا زمان اتصال ارائه‌دهنده واقعی فعال نیست. راهنمای AI به‌صورت پیش‌فرض خاموش است؛ "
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
            "درخواست ویزیت تصویری یا متنی در این نسخه به معنی ارائه تماس یا گفت‌وگوی آنلاین داخل سامانه نیست "
            "و ممکن است به هماهنگی جداگانه نیاز داشته باشد. این سامانه ابزار تشخیص، تجویز یا خدمات فوریت پزشکی نیست."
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
