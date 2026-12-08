import json
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from .models import Appointment, Doctor, Slot, book

DIGITS = str.maketrans("\u06f0\u06f1\u06f2\u06f3\u06f4\u06f5\u06f6\u06f7\u06f8\u06f9\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669", "01234567890123456789")


@ensure_csrf_cookie
def index(request):
    return render(request, "booking/index.html")


@require_GET
def doctors(request):
    rows = Doctor.objects.filter(is_active=True).order_by("id")
    return JsonResponse({"doctors": [{"id": d.id, "name": d.name, "specialty": d.specialty} for d in rows]})


@require_GET
def slots(request):
    try:
        doctor_id = int(request.GET.get("doctor", ""))
    except ValueError:
        return JsonResponse({"slots": []})
    now = timezone.now()
    rows = (Slot.objects.filter(doctor_id=doctor_id, doctor__is_active=True,
                                start__gt=now, start__lt=now + timedelta(days=14))
            .exclude(appointments__cancelled=False))
    out = []
    for s in rows:
        local = timezone.localtime(s.start)
        out.append({"id": s.id, "day": f"{local:%Y-%m-%d}", "time": f"{local:%H:%M}"})
    return JsonResponse({"slots": out})


def fail(code):
    return JsonResponse({"error": code}, status=400)


@require_POST
def book_view(request):
    try:
        data = json.loads(request.body)
        slot = Slot.objects.select_related("doctor").get(pk=int(data["slot"]))
    except (ValueError, KeyError, TypeError, Slot.DoesNotExist):
        return fail("invalid")
    visit = data.get("visit")
    if visit not in dict(Appointment.VISIT):
        return fail("invalid")
    name = str(data.get("name", "")).strip()
    phone = str(data.get("phone", "")).strip().translate(DIGITS)
    try:
        item = book(slot, name, phone, visit)
    except ValidationError:
        taken = Appointment.objects.filter(slot=slot, cancelled=False).exists()
        return fail("taken" if taken else "invalid")
    return JsonResponse({"ok": True, "id": item.id})