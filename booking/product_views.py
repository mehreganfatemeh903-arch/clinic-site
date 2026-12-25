from datetime import timedelta
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from .models import Appointment, AuditEvent, Doctor, Payment
from .product_models import PatientProfile, ClinicVisit, VisitNote, PatientInvoice, RefundRecord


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
    appointments = Appointment.objects.filter(phone=profile.phone).select_related("slot__doctor").prefetch_related("payments").order_by("-slot__start")
    invoices = PatientInvoice.objects.filter(appointment__phone=profile.phone).select_related("appointment", "appointment__slot__doctor").order_by("-created_at")
    refunds = RefundRecord.objects.filter(payment__appointment__phone=profile.phone).select_related("payment")
    return render(request, "booking/patient_portal.html", {"profile": profile, "appointments": appointments, "invoices": invoices, "refunds": refunds})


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
    visits = ClinicVisit.objects.filter(appointment__slot__start__date=today).select_related("appointment", "appointment__slot__doctor", "referred_to").order_by("status", "checked_in_at", "queue_number", "appointment__slot__start")
    message = ""
    if request.method == "POST":
        action = request.POST.get("action")
        visit = get_object_or_404(
            ClinicVisit.objects.select_related("appointment").filter(
                appointment__slot__start__date=today,
                appointment__cancelled=False,
            ),
            pk=request.POST.get("visit"),
        )
        if action == "check_in":
            try:
                with transaction.atomic():
                    visit = ClinicVisit.objects.select_for_update().get(pk=visit.pk)
                    visit.check_in()
                message = "حضور بیمار ثبت شد و در صف انتظار قرار گرفت."
            except ValueError as exc:
                message = str(exc)
        elif action == "cancel":
            visit.status = "cancelled"
            visit.save(update_fields=["status", "updated_at"])
            message = "وضعیت مراجعه لغو شد."
        else:
            message = "درخواست نامعتبر است."
    return render(request, "booking/reception_queue.html", {"visits": visits, "message": message, "today": today})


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
    appointments = Appointment.objects.filter(slot__doctor=doctor, cancelled=False).select_related("slot").prefetch_related("clinical_notes", "clinic_visit").order_by("-slot__start")[:100]
    message = ""
    if request.method == "POST":
        appointment = get_object_or_404(Appointment, pk=request.POST.get("appointment"), slot__doctor=doctor, cancelled=False)
        note = request.POST.get("note", "").strip()
        if not note:
            message = "یادداشت ویزیت نمی‌تواند خالی باشد."
        else:
            VisitNote.objects.create(
                appointment=appointment, doctor=doctor, author=request.user,
                diagnosis=request.POST.get("diagnosis", "").strip()[:500],
                note=note, prescription=request.POST.get("prescription", "").strip(),
                is_final=request.POST.get("is_final") == "yes",
            )
            ClinicVisit.objects.filter(appointment=appointment).update(status="completed" if request.POST.get("is_final") == "yes" else "in_progress")
            message = "یادداشت در پرونده ثبت شد."
    return render(request, "booking/doctor_workspace.html", {"doctor": doctor, "appointments": appointments, "message": message})


@login_required
@never_cache
def finance_dashboard(request):
    if _role(request.user) != "admin":
        raise PermissionDenied("فقط مدیر سامانه به گزارش مالی دسترسی دارد.")
    invoices = PatientInvoice.objects.select_related("appointment", "appointment__slot__doctor").order_by("-created_at")[:200]
    refunds = RefundRecord.objects.select_related("payment", "payment__appointment").order_by("-created_at")[:200]
    paid_total = sum(Payment.objects.filter(status="paid").values_list("amount", flat=True))
    return render(request, "booking/finance_dashboard.html", {"invoices": invoices, "refunds": refunds, "paid_total": paid_total})


@login_required
@never_cache
@require_POST
def create_patient_invoice(request):
    if _role(request.user) != "admin":
        raise PermissionDenied
    appointment = get_object_or_404(Appointment, pk=request.POST.get("appointment"))
    try:
        subtotal, discount = int(request.POST.get("subtotal", "0")), int(request.POST.get("discount", "0"))
        if subtotal < 0 or discount < 0 or discount > subtotal:
            raise ValueError
    except (ValueError, TypeError):
        return HttpResponseForbidden("مبلغ فاکتور معتبر نیست.")
    invoice = PatientInvoice.objects.create(appointment=appointment, subtotal=subtotal, discount=discount, status="issued", issued_at=timezone.now(), created_by=request.user, description=request.POST.get("description", "").strip()[:500])
    return redirect("finance_dashboard")


@login_required
@never_cache
@require_POST
def request_refund(request, payment_id):
    if _role(request.user) != "admin":
        raise PermissionDenied
    payment = get_object_or_404(Payment, pk=payment_id, status="paid")
    reason = request.POST.get("reason", "").strip()
    try:
        amount = int(request.POST.get("amount", "0"))
    except (TypeError, ValueError):
        amount = 0
    already = sum(payment.refund_records.filter(status__in=["requested", "approved", "refunded"]).values_list("amount", flat=True))
    if not reason or amount < 1 or already + amount > payment.amount:
        return HttpResponseForbidden("مبلغ یا دلیل استرداد معتبر نیست.")
    RefundRecord.objects.create(payment=payment, amount=amount, reason=reason)
    return redirect("finance_dashboard")


def about_page(request):
    return render(request, "booking/public_info.html", {"page_title": "درباره آرامان", "heading": "مراقبت بهتر، با تجربه‌ای منظم‌تر", "body": "آرامان بستری برای مدیریت ارتباط بیمار، پزشک و پذیرش است. اطلاعات پزشکان و خدمات این صفحه باید توسط مدیریت مرکز تأیید و به‌روزرسانی شود."})


def services_page(request):
    return render(request, "booking/public_info.html", {"page_title": "خدمات مرکز", "heading": "خدمات و نوبت‌دهی", "body": "برای مشاهده خدمات فعال، زمان‌های قابل رزرو و جزئیات هر خدمت با پذیرش مرکز تماس بگیرید. هیچ خدمت یا تعرفه‌ای بدون تأیید مرکز به‌صورت خودکار اعلام نمی‌شود."})


def contact_page(request):
    return render(request, "booking/public_info.html", {"page_title": "ارتباط با مرکز", "heading": "در ارتباط باشید", "body": "برای هماهنگی نوبت، تغییر زمان یا پرسش درباره خدمات، از راه‌های ارتباطی رسمی اعلام‌شده توسط مرکز استفاده کنید. اطلاعات تماس واقعی باید توسط مدیر مرکز در تنظیمات سایت ثبت شود."})
