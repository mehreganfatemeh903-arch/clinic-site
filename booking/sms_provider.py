import json
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from django.conf import settings


class SmsProviderError(RuntimeError):
    pass


_DIGITS = str.maketrans(
    "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
    "01234567890123456789",
)


def send_sms(recipient, message):
    """Send one server-side SMS through Kavenegar; never expose API credentials to clients."""
    api_key = settings.KAVENEGAR_API_KEY
    if not api_key:
        raise SmsProviderError("درگاه پیامک کاوه‌نگار پیکربندی نشده است.")
    phone = str(recipient or "").strip().translate(_DIGITS)
    if len(phone) != 11 or not phone.startswith("09") or not phone.isdigit():
        raise SmsProviderError("شماره گیرنده پیامک معتبر نیست.")
    body = str(message or "").strip()
    if not body or len(body) > 2000:
        raise SmsProviderError("متن پیامک خالی یا بیش از حد مجاز است.")

    params = {"receptor": phone, "message": body}
    if settings.KAVENEGAR_SENDER:
        params["sender"] = settings.KAVENEGAR_SENDER
    url = f"https://api.kavenegar.com/v1/{quote(api_key, safe='')}/sms/send.json"
    request = Request(
        url,
        data=urlencode(params).encode("utf-8"),
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "User-Agent": "AramanClinic/1.0",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=settings.KAVENEGAR_TIMEOUT) as response:
            result = json.loads(response.read(65536).decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, ValueError, UnicodeDecodeError):
        # Do not include the request URL in errors: Kavenegar's API key is part of the path.
        raise SmsProviderError("ارتباط امن با سرویس پیامک برقرار نشد.") from None

    status = (result.get("return") or {}).get("status") if isinstance(result, dict) else None
    entries = result.get("entries") if isinstance(result, dict) else None
    if status != 200 or not entries:
        raise SmsProviderError("سرویس پیامک درخواست را نپذیرفت.")
    return entries


def send_verification_code(recipient, code):
    """Send an OTP using a Kavenegar-approved Verify Lookup template."""
    api_key = settings.KAVENEGAR_API_KEY
    template = settings.KAVENEGAR_VERIFY_TEMPLATE
    if not api_key or not template:
        raise SmsProviderError("تنظیمات پیامک تأیید شماره تماس کامل نیست.")
    phone = str(recipient or "").strip().translate(_DIGITS)
    if len(phone) != 11 or not phone.startswith("09") or not phone.isdigit():
        raise SmsProviderError("شماره گیرنده پیامک معتبر نیست.")
    params = {"receptor": phone, "token": str(code), "template": template, "type": "sms"}
    url = f"https://api.kavenegar.com/v1/{quote(api_key, safe='')}/verify/lookup.json"
    request = Request(
        url,
        data=urlencode(params).encode("utf-8"),
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "User-Agent": "AramanClinic/1.0",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=settings.KAVENEGAR_TIMEOUT) as response:
            result = json.loads(response.read(65536).decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, ValueError, UnicodeDecodeError):
        raise SmsProviderError("ارتباط امن با سرویس تأیید شماره برقرار نشد.") from None
    status = (result.get("return") or {}).get("status") if isinstance(result, dict) else None
    entries = result.get("entries") if isinstance(result, dict) else None
    if status != 200 or not entries:
        raise SmsProviderError("سرویس تأیید شماره درخواست را نپذیرفت.")
    return entries
