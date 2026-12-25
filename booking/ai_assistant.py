"""Optional, privacy-gated OpenAI-compatible assistant for public site guidance."""
import json
import re
import urllib.error
import urllib.request
from urllib.request import HTTPRedirectHandler, build_opener

from django.conf import settings

_DIGIT_TRANSLATION = str.maketrans(
    "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
    "01234567890123456789",
)
_EMAIL = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.IGNORECASE)
_LONG_NUMBER = re.compile(r"(?<!\d)\d{7,}(?!\d)")


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def contains_sensitive_input(value):
    normalized = str(value or "").translate(_DIGIT_TRANSLATION)
    return bool(_EMAIL.search(normalized) or _LONG_NUMBER.search(normalized))


def generate_help_answer(question):
    """Return a short generated answer, or None when AI is disabled/unavailable."""
    if not settings.AI_ASSISTANT_ENABLED:
        return None
    payload = {
        "model": settings.AI_ASSISTANT_MODEL,
        "temperature": 0.2,
        "max_tokens": 240,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are the Persian-language support assistant for a clinic appointment website. "
                    "Answer only operational questions about booking, site navigation, appointment "
                    "management, and payment status. Never diagnose, interpret symptoms, recommend "
                    "medicines, or give treatment advice. Never request personal identifiers. "
                    "Do not invent clinic contact details, doctors, services, prices, or availability. "
                    "If the answer requires clinic-specific facts not provided here, tell the user to "
                    "contact the clinic. Be concise, respectful, and answer in Persian. "
                    "Verified facts: booking requests are not proof of payment; real appointment "
                    "payment is disabled unless a real gateway is configured; online visit requests "
                    "may require staff coordination; private appointment links must be kept secret."
                ),
            },
            {"role": "user", "content": str(question)[:180]},
        ],
    }
    request = urllib.request.Request(
        settings.AI_ASSISTANT_API_URL,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {settings.AI_ASSISTANT_API_KEY}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        opener = build_opener(_NoRedirect())
        with opener.open(request, timeout=settings.AI_ASSISTANT_TIMEOUT) as response:
            if response.status != 200:
                return None
            data = json.loads(response.read(65536).decode("utf-8"))
        content = data["choices"][0]["message"]["content"]
        if not isinstance(content, str):
            return None
        answer = content.strip()[:900]
        if not answer or re.search(r"(تشخیص پزشکی|داروی مصرفی|دوز دارو|نسخه درمانی)", answer):
            return None
        return answer
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, ValueError, KeyError, IndexError, TypeError):
        return None
