import os
import re


_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
_STATIC_LOGO = re.compile(r"^[A-Za-z0-9_/-]+\.(?:svg|png|webp)$")


def _luminance(color):
    channels = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(first, second):
    lighter, darker = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def clinic_branding(request):
    """Expose validated, contrast-checked, environment-driven white-label identity."""
    primary = os.environ.get("CLINIC_BRAND_PRIMARY", "#123D43").strip()
    accent = os.environ.get("CLINIC_BRAND_ACCENT", "#D2A66D").strip()
    secondary_accent = os.environ.get("CLINIC_BRAND_ACCENT_SECONDARY", "#B45345").strip()
    logo = os.environ.get("CLINIC_BRAND_LOGO", "").strip().lstrip("/")
    if not _HEX.fullmatch(primary) or _contrast(primary, "#FFFFFF") < 4.5:
        primary = "#123D43"
    if not _HEX.fullmatch(accent) or _contrast(accent, "#263432") < 4.5:
        accent = "#D2A66D"
    if not _HEX.fullmatch(secondary_accent) or _contrast(secondary_accent, "#FFFFFF") < 4.5:
        secondary_accent = "#B45345"
    if not _STATIC_LOGO.fullmatch(logo) or ".." in logo.split("/"):
        logo = ""
    font_options = {
        "Vazirmatn": '"Vazirmatn", "IRANSansX", Tahoma, sans-serif',
        "Tahoma": "Tahoma, sans-serif",
        "System": "system-ui, Tahoma, sans-serif",
    }
    font_family = font_options.get(os.environ.get("CLINIC_BRAND_FONT", "Vazirmatn").strip(), font_options["Vazirmatn"])
    name = os.environ.get("CLINIC_BRAND_NAME", "آرامان").strip()[:60] or "آرامان"
    subtitle = os.environ.get("CLINIC_BRAND_SUBTITLE", "مرکز خدمات سلامت").strip()[:80] or "مرکز خدمات سلامت"
    phone = os.environ.get("CLINIC_PHONE", "").strip()[:40]
    phone_uri = re.sub(r"[^0-9+]", "", phone)
    if phone and not re.fullmatch(r"\+?[0-9]{7,16}", phone_uri):
        phone, phone_uri = "", ""
    email = os.environ.get("CLINIC_EMAIL", "").strip()[:254]
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        email = ""
    clinic = {
        "phone": phone, "phone_uri": phone_uri,
        "email": email,
        "address": os.environ.get("CLINIC_ADDRESS", "").strip()[:300],
        "working_hours": os.environ.get("CLINIC_WORKING_HOURS", "").strip()[:200],
    }
    return {
        "clinic": clinic,
        "brand": {
            "name": name,
            "subtitle": subtitle,
            "primary": primary,
            "accent": accent,
            "secondary_accent": secondary_accent,
            "logo": logo,
            "font_family": font_family,
        }
    }
