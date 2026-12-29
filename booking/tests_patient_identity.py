from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Appointment, Doctor, Payment, Slot
from .product_models import PatientProfile


User = get_user_model()


class PatientPhoneVerificationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="patient-verification",
            password="Strong-pass-12345",
        )
        self.profile = PatientProfile.objects.create(
            user=self.user,
            phone="09120000000",
        )
        doctor = Doctor.objects.create(name="پزشک آزمون", specialty="عمومی")
        slot = Slot.objects.create(
            doctor=doctor,
            start=timezone.now() + timedelta(days=1),
        )
        self.appointment = Appointment.objects.create(
            slot=slot,
            patient_name="بیمار آزمون",
            phone=self.profile.phone,
            visit_type="inperson",
        )
        self.payment = Payment.objects.create(
            appointment=self.appointment,
            mode="full",
            amount=300000,
            status="paid",
        )
        self.client.force_login(self.user)

    def test_patient_portal_denies_unverified_phone(self):
        response = self.client.get(reverse("patient_portal"))
        self.assertEqual(response.status_code, 403)
        self.assertContains(
            response,
            "شماره تماس باید ابتدا توسط مدیریت مرکز احراز شود",
            status_code=403,
        )

    def test_patient_portal_allows_verified_phone(self):
        self.profile.phone_verified_at = timezone.now()
        self.profile.save(update_fields=["phone_verified_at"])
        response = self.client.get(reverse("patient_portal"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "بیمار آزمون")

    def test_unverified_patient_cannot_request_refund(self):
        response = self.client.post(
            reverse("request_refund", args=[self.payment.pk]),
            {"amount": "100000", "reason": "درخواست بیمار"},
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(self.payment.refund_records.exists())
