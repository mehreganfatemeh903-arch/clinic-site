import os
from unittest.mock import patch

from django.test import TestCase

from .context_processors import clinic_branding


class ClinicBrandingTests(TestCase):
    def test_white_label_values_are_exposed(self):
        values = {
            "CLINIC_BRAND_NAME": "مرکز نمونه",
            "CLINIC_BRAND_SUBTITLE": "خدمات تخصصی",
            "CLINIC_BRAND_PRIMARY": "#224466",
            "CLINIC_BRAND_ACCENT": "#DDAA77",
            "CLINIC_BRAND_ACCENT_SECONDARY": "#B45345",
            "CLINIC_BRAND_LOGO": "booking/brand.svg",
            "CLINIC_BRAND_FONT": "Tahoma",
        }
        with patch.dict(os.environ, values):
            brand = clinic_branding(None)["brand"]
        self.assertEqual(brand["name"], "مرکز نمونه")
        self.assertEqual(brand["subtitle"], "خدمات تخصصی")
        self.assertEqual(brand["primary"], "#224466")
        self.assertEqual(brand["accent"], "#DDAA77")
        self.assertEqual(brand["secondary_accent"], "#B45345")
        self.assertEqual(brand["logo"], "booking/brand.svg")
        self.assertEqual(brand["font_family"], "Tahoma, sans-serif")

    def test_invalid_colors_and_logo_path_fall_back_safely(self):
        values = {
            "CLINIC_BRAND_PRIMARY": "red; background:url(https://invalid)",
            "CLINIC_BRAND_ACCENT": "var(--secret)",
            "CLINIC_BRAND_ACCENT_SECONDARY": "#EEEEEE",
            "CLINIC_BRAND_LOGO": "../private.svg",
        }
        with patch.dict(os.environ, values):
            brand = clinic_branding(None)["brand"]
        self.assertEqual(brand["primary"], "#123D43")
        self.assertEqual(brand["accent"], "#D2A66D")
        self.assertEqual(brand["secondary_accent"], "#B45345")
        self.assertEqual(brand["logo"], "")

    def test_public_homepage_renders_brand_and_booking_contract(self):
        with patch.dict(os.environ, {"CLINIC_BRAND_NAME": "آرامان آزمایشی"}):
            response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "آرامان آزمایشی")
        for element_id in ("doctor-showcase", "doctor-search", "bar", "stage", "msg", "sum", "back", "next", "fast"):
            self.assertContains(response, f'id="{element_id}"')

    def test_low_contrast_brand_colors_fall_back_to_accessible_defaults(self):
        values = {
            "CLINIC_BRAND_PRIMARY": "#EEEEEE",
            "CLINIC_BRAND_ACCENT": "#123D43",
        }
        with patch.dict(os.environ, values):
            brand = clinic_branding(None)["brand"]
        self.assertEqual(brand["primary"], "#123D43")
        self.assertEqual(brand["accent"], "#D2A66D")
