from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from .models import Doctor, Slot


class SmartGuideApiTests(TestCase):
    def test_empty_question_is_rejected(self):
        response = self.client.get("/api/guide/")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "question_required")

    def test_doctor_answer_uses_live_active_catalogue_without_patient_data(self):
        Doctor.objects.create(name="پزشک آزمون", specialty="قلب")
        response = self.client.get("/api/guide/", {"q": "چه پزشک و تخصصی دارید؟"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("1 پزشک فعال", response.json()["answer"])
        self.assertIn("قلب", response.json()["answer"])
        self.assertFalse(response.json()["personal_data_used"])
        self.assertFalse(response.json()["generative_ai"])

    def test_availability_answer_uses_validated_future_slots_only(self):
        doctor = Doctor.objects.create(name="پزشک ظرفیت", specialty="عمومی")
        Slot.objects.create(doctor=doctor, start=timezone.now() + timedelta(days=2))
        response = self.client.get("/api/guide/", {"q": "نزدیک‌ترین زمان آزاد چه موقع است؟"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["source"], "live_availability")
        self.assertIn("پزشک ظرفیت", response.json()["answer"])

    def test_medical_questions_are_safely_redirected(self):
        response = self.client.get("/api/guide/", {"q": "برای درد چه دارویی بخورم؟"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["source"], "safety")
        self.assertIn("تشخیص", response.json()["answer"])

    def test_question_is_bounded_and_never_reflected(self):
        response = self.client.get("/api/guide/", {"q": "x" * 1000})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("x" * 1000, response.json()["answer"])
