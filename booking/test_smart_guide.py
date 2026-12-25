from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from .models import Doctor, Slot


class SmartGuideApiTests(TestCase):
    def test_empty_question_is_rejected(self):
        response = self.client.post("/api/guide/")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "question_required")

    def test_doctor_answer_uses_live_active_catalogue_without_patient_data(self):
        Doctor.objects.create(name="پزشک آزمون", specialty="قلب")
        response = self.client.post("/api/guide/", {"q": "چه پزشک و تخصصی دارید؟"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("1 پزشک فعال", response.json()["answer"])
        self.assertIn("قلب", response.json()["answer"])
        self.assertFalse(response.json()["personal_data_used"])
        self.assertFalse(response.json()["generative_ai"])

    def test_availability_answer_uses_validated_future_slots_only(self):
        doctor = Doctor.objects.create(name="پزشک ظرفیت", specialty="عمومی")
        Slot.objects.create(doctor=doctor, start=timezone.now() + timedelta(days=2))
        response = self.client.post("/api/guide/", {"q": "نزدیک‌ترین زمان آزاد چه موقع است؟"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["source"], "live_availability")
        self.assertIn("پزشک ظرفیت", response.json()["answer"])

    def test_medical_questions_are_safely_redirected(self):
        response = self.client.post("/api/guide/", {"q": "برای درد چه دارویی بخورم؟"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["source"], "safety")
        self.assertIn("تشخیص", response.json()["answer"])

    def test_question_length_is_bounded(self):
        response = self.client.post("/api/guide/", {"q": "x" * 1000})
        self.assertEqual(response.status_code, 400)

    def test_personal_identifiers_are_rejected_without_ai_processing(self):
        from unittest.mock import patch
        with patch("booking.views.generate_help_answer") as ai:
            response = self.client.post("/api/guide/", {"q": "شماره تماس من 09120000000"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["source"], "privacy")
        ai.assert_not_called()

    def test_optional_ai_provider_is_used_only_for_unmatched_generic_questions(self):
        from unittest.mock import patch
        with patch("booking.views.generate_help_answer", return_value="پاسخ آزمایشی") as ai:
            response = self.client.post("/api/guide/", {"q": "قابلیت ویژه‌ای در سایت چگونه کار می‌کند؟"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["answer"], "پاسخ آزمایشی")
        self.assertTrue(response.json()["generative_ai"])
        ai.assert_called_once()
