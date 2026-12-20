import json
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from .models import Appointment, Doctor, Payment, Slot, book


DIGITS = str.maketrans(
    "\u06f0\u06f1\u06f2\u06f3\u06f4\u06f5\u06f6\u06f7\u06f8\u06f9"
    "\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669",
    "01234567890123456789",
)


@ensure_csrf_cookie
def index(request):
    return render(request, "booking/index.html")


@require_GET
def doctors(request):
    rows = Doctor.objects.filter(is_active=True).order_by("id")
    return JsonResponse({
        "doctors": [
            {"id": doctor.id, "name": doctor.name, "specialty": doctor.specialty}
            for doctor in rows
        ]
    })


@require_GET
def slots(request):
    try:
        doctor_id = int(request.GET.get("doctor", ""))
    except (ValueError, TypeError):
        return JsonResponse({"slots": []})

    now = timezone.now()
    rows = (
        Slot.objects.filter(
            doctor_id=doctor_id,
            doctor__is_active=True,
            start__gt=now,
            start__lt=now + timedelta(days=14),
        )
        .exclude(appointments__cancelled=False)
    )

    output = []
    for slot in rows:
        local = timezone.localtime(slot.start)
        output.append({
            "id": slot.id,
            "day": f"{local:%Y-%m-%d}",
            "time": f"{local:%H:%M}",
        })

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

    try:
        slot_id = int(data["slot"])
        slot = Slot.objects.select_related("doctor").get(pk=slot_id)
    except (ValueError, KeyError, TypeError, Slot.DoesNotExist):
        return fail("invalid")

    visit = data.get("visit")
    if visit not in dict(Appointment.VISIT):
        return fail("invalid")

    mode = data.get("payment_mode", "full")
    if mode not in {"deposit", "full"}:
        return fail("invalid")

    amount = (
        settings.PAYMENT_DEPOSIT_AMOUNT
        if mode == "deposit"
        else settings.PAYMENT_FULL_AMOUNT
    )
    if amount <= 0:
        return JsonResponse(
            {"error": "payment_not_configured"},
            status=503,
        )

    name = str(data.get("name", "")).strip()
    phone = str(data.get("phone", "")).strip().translate(DIGITS)

    if not settings.PAYMENT_TEST_MODE:
        return JsonResponse(
            {"error": "payment_gateway_unavailable"},
            status=503,
        )

    try:
        with transaction.atomic():
            appointment = book(slot, name, phone, visit)
            payment = Payment.objects.create(
                appointment=appointment,
                mode=mode,
                amount=amount,
            )
    except ValidationError:
        taken = Appointment.objects.filter(
            slot=slot,
            cancelled=False,
        ).exists()
        return fail("taken" if taken else "invalid")

    return JsonResponse({
        "ok": True,
        "id": appointment.id,
        "payment_reference": str(payment.reference),
        "checkout_url": reverse("payment_mock", args=[payment.reference]),
        "payment_test_mode": settings.PAYMENT_TEST_MODE,
    })


@require_GET
def payment_mock(request, reference):
    if not settings.PAYMENT_TEST_MODE:
        return JsonResponse(
            {"error": "test_gateway_disabled"},
            status=404,
        )

    payment = get_object_or_404(
        Payment.objects.select_related(
            "appointment",
            "appointment__slot",
            "appointment__slot__doctor",
        ),
        reference=reference,
    )

    if payment.status != "pending":
        return render(
            request,
            "booking/payment_result.html",
            {"payment": payment},
        )

    return render(
        request,
        "booking/payment_mock.html",
        {"payment": payment},
    )


@require_POST
def payment_mock_result(request, reference):
    if not settings.PAYMENT_TEST_MODE:
        return JsonResponse(
            {"error": "test_gateway_disabled"},
            status=404,
        )

    action = request.POST.get("action")
    if action not in {"success", "fail"}:
        return JsonResponse(
            {"error": "invalid_action"},
            status=400,
        )

    with transaction.atomic():
        payment = get_object_or_404(
            Payment.objects.select_for_update().select_related("appointment"),
            reference=reference,
        )

        if payment.status == "pending":
            appointment = payment.appointment

            if action == "success":
                if appointment.cancelled:
                    return JsonResponse(
                        {"error": "appointment_cancelled"},
                        status=409,
                    )

                payment.status = "paid"
                payment.paid_at = timezone.now()
                payment.save(update_fields=["status", "paid_at"])

            else:
                payment.status = "failed"
                payment.save(update_fields=["status"])

                appointment.cancelled = True
                appointment.save(update_fields=["cancelled"])

    return render(
        request,
        "booking/payment_result.html",
        {"payment": payment},
    )
