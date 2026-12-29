import json
from django.conf import settings
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class GatewayError(Exception):
    pass


def _config():
    merchant_id = settings.ZARINPAL_MERCHANT_ID
    sandbox = settings.ZARINPAL_SANDBOX
    if not merchant_id:
        raise GatewayError("درگاه زرین‌پال هنوز با شناسه پذیرنده پیکربندی نشده است.")
    host = "https://sandbox.zarinpal.com" if sandbox else "https://api.zarinpal.com"
    return merchant_id, sandbox, host


def _post_json(url, payload):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = Request(url, data=body, headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "AramanClinic/1.0"}, method="POST")
    try:
        with urlopen(request, timeout=12) as response:
            data = json.loads(response.read(65536).decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
        raise GatewayError("ارتباط امن با درگاه پرداخت برقرار نشد؛ وضعیت فاکتور تغییر نکرده است.") from exc
    if not isinstance(data, dict):
        raise GatewayError("پاسخ درگاه معتبر نیست.")
    return data


def request_payment(payment, callback_url, invoice):
    merchant_id, sandbox, host = _config()
    metadata = {}
    if invoice.customer_phone:
        metadata["mobile"] = invoice.customer_phone
    if invoice.customer_email:
        metadata["email"] = invoice.customer_email
    payload = {
        "merchant_id": merchant_id,
        "amount": payment.amount,
        "callback_url": callback_url,
        "description": f"هزینه راه‌اندازی وب‌سایت آرامان - {invoice.invoice_number}"[:240],
        "metadata": metadata,
    }
    result = _post_json(host + "/pg/v4/payment/request.json", payload)
    data = result.get("data") or {}
    code = data.get("code")
    authority = data.get("authority")
    if code != 100 or not authority:
        errors = result.get("errors") or {}
        raise GatewayError(str(errors.get("message") or "درگاه درخواست پرداخت را نپذیرفت.")[:300])
    payment.authority = str(authority)
    payment.gateway_code = int(code)
    payment.save(update_fields=["authority", "gateway_code"])
    payment_url = f"{host}/pg/StartPay/{authority}" if sandbox else f"https://www.zarinpal.com/pg/StartPay/{authority}"
    return payment_url


def request_appointment_payment(payment, callback_url, appointment):
    """Create a server-side Zarinpal checkout for an appointment payment."""
    merchant_id, sandbox, host = _config()
    metadata = {}
    if appointment.phone:
        metadata["mobile"] = appointment.phone
    payload = {
        "merchant_id": merchant_id,
        "amount": payment.amount,
        "callback_url": callback_url,
        "description": f"پرداخت نوبت آرامان - {appointment.pk}"[:240],
        "metadata": metadata,
    }
    result = _post_json(host + "/pg/v4/payment/request.json", payload)
    data = result.get("data") or {}
    code = data.get("code")
    authority = data.get("authority")
    if code != 100 or not authority:
        errors = result.get("errors") or {}
        raise GatewayError(str(errors.get("message") or "درگاه درخواست پرداخت را نپذیرفت.")[:300])
    payment.provider = "zarinpal"
    payment.authority = str(authority)
    payment.gateway_code = int(code)
    payment.save(update_fields=["provider", "authority", "gateway_code"])
    return f"{host}/pg/StartPay/{authority}" if sandbox else f"https://www.zarinpal.com/pg/StartPay/{authority}"


def verify_payment(payment):
    merchant_id, _sandbox, host = _config()
    result = _post_json(host + "/pg/v4/payment/verify.json", {
        "merchant_id": merchant_id,
        "amount": payment.amount,
        "authority": payment.authority,
    })
    data = result.get("data") or {}
    code = data.get("code")
    if code in (100, 101):
        return {"paid": True, "code": int(code), "ref_id": str(data.get("ref_id") or "")}
    errors = result.get("errors") or {}
    return {"paid": False, "code": int(code) if isinstance(code, int) else None, "message": str(errors.get("message") or "پرداخت توسط درگاه تأیید نشد.")[:300]}
