from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase, override_settings

from booking.ai_assistant import contains_sensitive_input, is_safe_generated_answer


class AssistantPrivacyTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_sensitive_input_detects_ascii_and_persian_contact_details(self):
        self.assertTrue(contains_sensitive_input("شماره من ۰۹۱۲۳۴۵۶۷۸۹ است"))
        self.assertTrue(contains_sensitive_input("email: patient@example.test"))
        self.assertFalse(contains_sensitive_input("چطور نوبت رزرو کنم؟"))

    def test_generated_answer_rejects_medical_advice_identifiers_and_links(self):
        self.assertIsNone(is_safe_generated_answer("برای درمان این بیماری دارو مصرف کنید."))
        self.assertIsNone(is_safe_generated_answer("با این نشانی https://example.test ادامه دهید."))
        self.assertIsNone(is_safe_generated_answer("با شماره 09123456789 تماس بگیرید."))
        self.assertIsNone(is_safe_generated_answer("پاسخ" * 200))

    def test_generated_answer_accepts_short_generic_navigation_help(self):
        self.assertEqual(
            is_safe_generated_answer("برای رزرو، پزشک و زمان آزاد را انتخاب کنید."),
            "برای رزرو، پزشک و زمان آزاد را انتخاب کنید.",
        )

    @override_settings(AI_ASSISTANT_ENABLED=True)
    @patch("booking.views.generate_help_answer")
    def test_ai_is_not_called_without_explicit_per_request_consent(self, generate):
        response = self.client.post("/api/guide/", {"q": "چطور حساب کاربری بسازم؟"})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["generative_ai"])
        generate.assert_not_called()

    @override_settings(AI_ASSISTANT_ENABLED=True)
    @patch("booking.views.generate_help_answer", return_value="برای ورود از صفحه حساب استفاده کنید.")
    def test_ai_is_called_only_after_explicit_consent_for_generic_questions(self, generate):
        response = self.client.post("/api/guide/", {
            "q": "چطور حساب کاربری بسازم؟",
            "ai_consent": "yes",
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["generative_ai"])
        generate.assert_called_once_with("چطور حساب کاربری بسازم؟")

    @override_settings(AI_ASSISTANT_ENABLED=True)
    @patch("booking.views.generate_help_answer")
    def test_medical_questions_never_reach_the_ai_provider(self, generate):
        response = self.client.post("/api/guide/", {
            "q": "برای این درد چه دارویی مصرف کنم؟",
            "ai_consent": "yes",
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["source"], "safety")
        generate.assert_not_called()
