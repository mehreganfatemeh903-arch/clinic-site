"""Appointment-scoped, short-lived JWT access to a self-hosted Jitsi Meet room."""
import uuid
from datetime import timedelta
import jwt
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.urls import reverse
from django.views.decorators.cache import never_cache
from .models import Appointment, AuditEvent, Doctor
from .product_models import PatientProfile

def _authorized_meeting_role(user, appointment):
    if user.is_superuser:
        return (user.get_full_name() or "مدیر مرکز", True)
    if user.groups.filter(name="Clinic Reception").exists():
        raise PermissionDenied("حساب پذیرش مجوز ورود به اتاق ویزیت ندارد.")
    if user.groups.filter(name="Clinic Doctor").exists():
        doctor = Doctor.objects.filter(user=user, is_active=True).first()
        if not doctor:
            raise PermissionDenied("پروفایل پزشک فعال به حساب شما متصل نیست.")
        visit = getattr(appointment, "clinic_visit", None)
        assigned = visit.referred_to_id if visit and visit.referred_to_id else appointment.slot.doctor_id
        if assigned != doctor.pk:
            raise PermissionDenied("این نوبت به پزشک دیگری اختصاص دارد.")
        return (doctor.name, True)
    profile = PatientProfile.objects.filter(user=user, phone_verified_at__isnull=False).first()
    if not profile or profile.phone != appointment.phone:
        raise PermissionDenied("برای ورود به جلسه باید حساب بیمار با شماره این نوبت احراز شده باشد.")
    return (user.get_full_name() or "بیمار", False)

@login_required
@never_cache
def video_room(request, appointment_id):
    if not settings.JITSI_ENABLED:
        return HttpResponse("سرویس ویزیت تصویری این مرکز هنوز پیکربندی نشده است.", status=503)
    appointment = get_object_or_404(Appointment.objects.select_related("slot", "slot__doctor", "clinic_visit"), pk=appointment_id, cancelled=False, visit_type="video")
    display_name, moderator = _authorized_meeting_role(request.user, appointment)
    visit = getattr(appointment, "clinic_visit", None)
    if visit and visit.status in {"completed", "cancelled"}:
        raise PermissionDenied("این مراجعه پایان یافته یا لغو شده است.")
    if not appointment.payments.filter(status="paid").exists():
        raise PermissionDenied("ورود به ویزیت تصویری پس از تأیید پرداخت امکان‌پذیر است.")
    throttle_key = f"jitsi-token:{appointment.pk}:{request.user.pk}"
    try:
        if not cache.add(throttle_key, 1, timeout=60):
            issued_count = cache.incr(throttle_key)
        else:
            issued_count = 1
    except Exception:
        return HttpResponse("سرویس کنترل دسترسی موقتاً در دسترس نیست.", status=503)
    if issued_count > 8:
        return HttpResponse("درخواست‌های ورود بیش از حد مجاز است؛ یک دقیقه بعد دوباره تلاش کنید.", status=429)
    now = timezone.now()
    earliest = appointment.slot.start - timedelta(minutes=settings.JITSI_JOIN_BEFORE_MINUTES)
    latest = appointment.slot.start + timedelta(minutes=settings.JITSI_JOIN_AFTER_MINUTES)
    if now < earliest or now > latest:
        raise PermissionDenied("اتاق ویزیت فقط در بازه زمانی تعیین‌شده برای نوبت در دسترس است.")
    room_name = "araman-" + uuid.uuid5(uuid.NAMESPACE_URL, str(appointment.manage_token)).hex
    issued_at = timezone.now()
    expires_at = min(issued_at + timedelta(minutes=settings.JITSI_TOKEN_TTL_MINUTES), latest)
    if expires_at <= issued_at:
        raise PermissionDenied("مهلت ورود به این جلسه پایان یافته است.")
    token = jwt.encode({
        "iss": settings.JITSI_APP_ID, "aud": "jitsi", "sub": settings.JITSI_DOMAIN,
        "room": room_name, "iat": int(issued_at.timestamp()),
        "nbf": int((issued_at - timedelta(seconds=5)).timestamp()),
        "exp": int(expires_at.timestamp()), "jti": uuid.uuid4().hex,
        "context": {"user": {"id": str(request.user.pk), "name": display_name[:80], "moderator": moderator}},
    }, settings.JITSI_APP_SECRET, algorithm="HS256")
    AuditEvent.objects.create(action="video_room_token_issued", appointment=appointment, actor_label=request.user.get_username()[:100], details={"role": "moderator" if moderator else "patient", "expires_at": expires_at.isoformat()})
    response = render(request, "booking/video_room.html", {"meeting": {"domain": settings.JITSI_DOMAIN, "room": room_name, "token": token, "display_name": display_name[:80], "appointment_time": timezone.localtime(appointment.slot.start), "back_url": reverse("doctor_workspace") if moderator else reverse("patient_portal")}})
    response["Cache-Control"] = "no-store, private"
    response["Pragma"] = "no-cache"
    response["Referrer-Policy"] = "no-referrer"
    return response