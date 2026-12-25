from datetime import timedelta
import os

from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .launch_models import LaunchInvoice, LaunchPayment
from .launch_payments import GatewayError, request_payment, verify_payment


@never_cache
@require_GET
def launch_invoice(request, token):
    invoice = get_object_or_404(LaunchInvoice, public_token=token, status__in=["issued", "paid"])
    response = render(request, "booking/launch_invoice.html", {"invoice": invoice, "payable": invoice.is_payable})
    response["Cache-Control"] = "private, no-store, no-cache, max-age=0"
    response["Referrer-Policy"] = "no-referrer"
    return response


@never_cache
@require_POST
def launch_invoice_pay(request, token):
    with transaction.atomic():
        invoice = get_object_or_404(LaunchInvoice.objects.select_for_update(), public_token=token)
        if not invoice.is_payable:
            return HttpResponse("این فاکتور در حال حاضر قابل پرداخت نیست.", status=409)
        now = timezone.now()
        recent = invoice.payments.filter(
            status="pending", created_at__gte=now - timedelta(minutes=20)
        ).first()
        if recent and recent.authority and recent.amount == invoice.total_amount:
            host = "https://sandbox.zarinpal.com" if os.environ.get("ZARINPAL_SANDBOX", "").lower() in {"1", "true", "yes", "on"} else "https://www.zarinpal.com"
            return redirect(f"{host}/pg/StartPay/{recent.authority}")
        if recent and recent.created_at >= now - timedelta(minutes=2):
            return HttpResponse("درخواست پرداخت قبلی در حال آماده‌سازی است؛ از ایجاد درخواست تکراری خودداری کنید و کمی بعد دوباره بررسی کنید.", status=409)
        if recent:
            recent.status = "failed"
            recent.save(update_fields=["status"])
        payment = LaunchPayment.objects.create(invoice=invoice, amount=invoice.total_amount)
    callback_url = request.build_absolute_uri(reverse("launch_invoice_callback", args=[token]))
    try:
        payment_url = request_payment(payment, callback_url, invoice)
    except GatewayError as exc:
        payment.status = "failed"
        payment.save(update_fields=["status"])
        return render(request, "booking/launch_payment_result.html", {"invoice": invoice, "success": False, "message": str(exc)}, status=503)
    return redirect(payment_url)


@never_cache
@require_GET
def launch_invoice_callback(request, token):
    authority = request.GET.get("Authority", "").strip()
    callback_status = request.GET.get("Status", "").strip().upper()
    invoice = get_object_or_404(LaunchInvoice, public_token=token)
    payment = get_object_or_404(LaunchPayment, invoice=invoice, authority=authority)
    if callback_status != "OK":
        with transaction.atomic():
            locked = LaunchPayment.objects.select_for_update().get(pk=payment.pk)
            if locked.status == "pending":
                locked.status = "failed"
                locked.save(update_fields=["status"])
        return render(request, "booking/launch_payment_result.html", {"invoice": invoice, "success": False, "message": "پرداخت در درگاه تکمیل نشد."})
    if payment.status == "paid" and invoice.status == "paid":
        return render(request, "booking/launch_payment_result.html", {"invoice": invoice, "success": True, "message": "این فاکتور قبلاً با موفقیت پرداخت شده است."})
    try:
        verification = verify_payment(payment)
    except GatewayError as exc:
        return render(request, "booking/launch_payment_result.html", {"invoice": invoice, "success": False, "message": str(exc)}, status=503)
    with transaction.atomic():
        locked_invoice = LaunchInvoice.objects.select_for_update().get(pk=invoice.pk)
        locked_payment = LaunchPayment.objects.select_for_update().get(pk=payment.pk)
        if verification["paid"]:
            if locked_payment.amount != locked_invoice.total_amount or locked_invoice.status not in {"issued", "paid"}:
                return HttpResponse("مبلغ تراکنش یا وضعیت فاکتور معتبر نیست؛ پرداخت نیازمند بررسی پشتیبانی است.", status=409)
            locked_payment.status = "paid"
            locked_payment.gateway_code = verification["code"]
            locked_payment.ref_id = verification["ref_id"]
            locked_payment.verified_at = timezone.now()
            locked_payment.save(update_fields=["status", "gateway_code", "ref_id", "verified_at"])
            if locked_invoice.status != "paid":
                locked_invoice.status = "paid"
                locked_invoice.paid_at = timezone.now()
                locked_invoice.save(update_fields=["status", "paid_at"])
        elif locked_payment.status == "pending":
            locked_payment.status = "failed"
            locked_payment.gateway_code = verification["code"]
            locked_payment.save(update_fields=["status", "gateway_code"])
    success = verification["paid"]
    message = "پرداخت با موفقیت تأیید شد." if success else verification.get("message", "پرداخت تأیید نشد.")
    return render(request, "booking/launch_payment_result.html", {"invoice": invoice, "success": success, "message": message})


@never_cache
@require_GET
def launch_payment_status(request, token):
    invoice = get_object_or_404(LaunchInvoice, public_token=token, status__in=["issued", "paid"])
    return render(request, "booking/launch_payment_result.html", {
        "invoice": invoice,
        "success": invoice.status == "paid",
        "message": "پرداخت تأیید شده است." if invoice.status == "paid" else "وضعیت فاکتور هنوز پرداخت‌شده نیست.",
    })
