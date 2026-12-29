from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.test import TestCase

from booking.models import AuditEvent
from booking.product_models import PatientProfile


class PatientRegistrationTests(TestCase):
    def test_registration_page_is_public_branded_and_not_indexed(self):
        response = self.client.get(reverse("patient_register"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "ایجاد حساب بیمار")
        self.assertContains(response, 'name="robots" content="noindex,nofollow"')
        self.assertContains(response, reverse("login"))

    def test_patient_can_register_with_persian_digits_and_is_required_to_verify_phone(self):
        response = self.client.post(reverse("patient_register"), {
            "full_name": "بیمار تازه",
            "phone": "۰۹۱۲۳۴۵۶۷۸۹",
            "email": "Patient.New@example.test",
            "password1": "Strong-test-password-2026!",
            "password2": "Strong-test-password-2026!",
            "consent": "on",
        })
        self.assertRedirects(response, reverse("patient_phone_verification"))
        user = get_user_model().objects.get(username="09123456789")
        profile = PatientProfile.objects.get(user=user)
        self.assertEqual(user.email, "patient.new@example.test")
        self.assertEqual(user.first_name, "بیمار تازه")
        self.assertEqual(profile.phone, "09123456789")
        self.assertEqual(profile.email, "patient.new@example.test")
        self.assertIsNone(profile.phone_verified_at)
        self.assertEqual(str(self.client.session.get("_auth_user_id")), str(user.pk))
        self.assertTrue(AuditEvent.objects.filter(
            action="patient_account_created",
            actor_label="patient_self_registration",
            details__patient_profile_id=profile.pk,
        ).exists())

        verification = self.client.get(reverse("patient_phone_verification"))
        self.assertEqual(verification.status_code, 200)
        self.assertContains(verification, "مدیریت مرکز باید شماره را")

    def test_registration_rejects_missing_consent_short_password_and_invalid_phone(self):
        response = self.client.post(reverse("patient_register"), {
            "full_name": "بیمار نامعتبر",
            "phone": "123",
            "email": "invalid@example.test",
            "password1": "short",
            "password2": "short",
        })
        self.assertEqual(response.status_code, 400)
        self.assertFalse(get_user_model().objects.filter(email="invalid@example.test").exists())
        self.assertEqual(PatientProfile.objects.count(), 0)

    def test_registration_does_not_create_duplicate_phone_or_email_accounts(self):
        existing_user = get_user_model().objects.create_user(
            username="09120000000",
            email="existing@example.test",
            password="Strong-test-password-2026!",
        )
        PatientProfile.objects.create(user=existing_user, phone="09120000000")

        duplicate_phone = self.client.post(reverse("patient_register"), {
            "full_name": "حساب دوم",
            "phone": "09120000000",
            "email": "second@example.test",
            "password1": "Strong-test-password-2026!",
            "password2": "Strong-test-password-2026!",
            "consent": "on",
        })
        self.assertEqual(duplicate_phone.status_code, 400)
        self.assertEqual(get_user_model().objects.count(), 1)

        duplicate_email = self.client.post(reverse("patient_register"), {
            "full_name": "حساب ایمیل تکراری",
            "phone": "09121111111",
            "email": "EXISTING@example.test",
            "password1": "Strong-test-password-2026!",
            "password2": "Strong-test-password-2026!",
            "consent": "on",
        })
        self.assertEqual(duplicate_email.status_code, 400)
        self.assertEqual(get_user_model().objects.count(), 1)
        self.assertEqual(PatientProfile.objects.count(), 1)

    def test_patient_profile_email_is_unique_in_the_database(self):
        first_user = get_user_model().objects.create_user(
            username="09120000001", email="first@example.test", password="Strong-test-password-2026!"
        )
        second_user = get_user_model().objects.create_user(
            username="09120000002", email="second@example.test", password="Strong-test-password-2026!"
        )
        PatientProfile.objects.create(
            user=first_user, phone="09120000001", email="shared@example.test"
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PatientProfile.objects.create(
                    user=second_user, phone="09120000002", email="shared@example.test"
                )

    def test_registration_post_is_rate_limited_per_ip(self):
        for _ in range(5):
            response = self.client.post(reverse("patient_register"), {
                "full_name": "ثبت نام آزمایشی",
                "phone": "invalid",
                "email": "rate-limit@example.test",
                "password1": "Strong-test-password-2026!",
                "password2": "Strong-test-password-2026!",
                "consent": "on",
            }, REMOTE_ADDR="198.51.100.77")
            self.assertEqual(response.status_code, 400)
        limited = self.client.post(reverse("patient_register"), {
            "full_name": "ثبت نام آزمایشی",
            "phone": "invalid",
            "email": "rate-limit@example.test",
            "password1": "Strong-test-password-2026!",
            "password2": "Strong-test-password-2026!",
            "consent": "on",
        }, REMOTE_ADDR="198.51.100.77")
        self.assertEqual(limited.status_code, 429)
        self.assertEqual(get_user_model().objects.count(), 0)

    def test_authenticated_patient_is_redirected_to_verification_not_duplicate_registration(self):
        user = get_user_model().objects.create_user(
            username="09123334444",
            email="existing-patient@example.test",
            password="Strong-test-password-2026!",
        )
        PatientProfile.objects.create(user=user, phone="09123334444")
        self.client.force_login(user)
        response = self.client.get(reverse("patient_register"))
        self.assertRedirects(response, reverse("patient_phone_verification"))
