import os
import re


_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
_STATIC_LOGO = re.compile(r"^[A-Za-z0-9_/-]+\.(?:svg|png|webp)$")


def clinic_branding(request):
    """Expose validated, environment-driven white-label identity to templates."""
    primary = os.environ.get("CLINIC_BRAND_PRIMARY", "#123D43").strip()
    accent = os.environ.get("CLINIC_BRAND_ACCENT", "#D2A66D").strip()
    logo = os.environ.get("CLINIC_BRAND_LOGO", "").strip().lstrip("/")
    if not _HEX.fullmatch(primary):
        primary = "#123D43"
    if not _HEX.fullmatch(accent):
        accent = "#D2A66D"
    if not _STATIC_LOGO.fullmatch(logo) or ".." in logo.split("/"):
        logo = ""
    name = os.environ.get("CLINIC_BRAND_NAME", "آرامان").strip()[:60] or "آرامان"
    subtitle = os.environ.get("CLINIC_BRAND_SUBTITLE", "مرکز خدمات سلامت").strip()[:80] or "مرکز خدمات سلامت"
    return {
        "brand": {
            "name": name,
            "subtitle": subtitle,
            "primary": primary,
            "accent": accent,
            "logo": logo,
        }
    }
