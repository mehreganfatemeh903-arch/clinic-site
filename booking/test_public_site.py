from django.conf import settings
from django.core import mail
from django.test import TestCase, override_settings


class PublicExperienceTests(TestCase):
    def test_homepage_preserves_booking_contract_and_local_guide(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        for required_id in ("spec", "doctor-search", "doctor-showcase", "bar", "stage", "msg", "sum", "back", "next", "fast"):
            self.assertIn(f'id="{required_id}"', html)
        self.assertIn('id="smart-guide-form"', html)
        self.assertIn(f'data-payment-test-mode="{str(settings.PAYMENT_TEST_MODE).lower()}"', html)
        self.assertIn('id="smart-guide-answer"', html)
        self.assertIn('name="robots" content="index,follow', html)

    def test_password_recovery_routes_render_and_reject_invalid_tokens(self):
        from django.urls import reverse

        login = self.client.get(reverse("login"))
        self.assertEqual(login.status_code, 200)
        self.assertContains(login, reverse("password_reset"))

        reset = self.client.get(reverse("password_reset"))
        self.assertEqual(reset.status_code, 200)
        self.assertContains(reset, 'name="email"')
        self.assertContains(reset, "نشانی ایمیل حساب")

        done = self.client.get(reverse("password_reset_done"))
        self.assertEqual(done.status_code, 200)
        self.assertContains(done, "درخواست بررسی شد")

        invalid = self.client.get(reverse(
            "password_reset_confirm",
            kwargs={"uidb64": "MQ", "token": "invalid-token"},
        ))
        self.assertEqual(invalid.status_code, 200)
        self.assertContains(invalid, "پیوند معتبر نیست")

        complete = self.client.get(reverse("password_reset_complete"))
        self.assertEqual(complete.status_code, 200)
        self.assertContains(complete, reverse("login"))

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        DEFAULT_FROM_EMAIL="no-reply@example.test",
    )
    def test_password_reset_sends_email_without_account_enumeration(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse

        mail.outbox.clear()
        user = get_user_model().objects.create_user(
            username="recovery-user",
            email="recovery-user@example.test",
            password="Strong-test-password-2026!",
        )
        reset_url = reverse("password_reset")
        response = self.client.post(reset_url, {"email": user.email})
        self.assertRedirects(response, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].from_email, "no-reply@example.test")
        self.assertIn("recovery-user", mail.outbox[0].body)
        self.assertIn("/accounts/reset/", mail.outbox[0].body)

        response = self.client.post(reset_url, {"email": "missing@example.test"})
        self.assertRedirects(response, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)

    def test_private_pages_remain_noindex(self):
        from django.contrib.auth import get_user_model
        user = get_user_model().objects.create_user(username="public-site-test", password="test-only-password")
        self.client.force_login(user)
        response = self.client.get("/staff/")
        self.assertEqual(response.status_code, 403)

    def test_motion_theme_and_modular_design_assets_are_present(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('id="theme-toggle"', html)
        self.assertIn('data-interactive-title', html)
        self.assertIn('data-parallax="svg"', html)
        self.assertIn("booking/motion.css", html)
        self.assertIn("booking/motion.js", html)
        self.assertIn("booking/smart-guide.js", html)
        self.assertIn('id="guide-status"', html)
        self.assertIn('data-api-url="/api/guide/"', html)
        from django.contrib.staticfiles import finders
        self.assertTrue(finders.find("booking/design-content.json"))
        self.assertIn('data-counter-source="doctor-showcase"', html)

    def test_about_services_and_contact_pages_render_as_unverified_content(self):
        for path in ("/about/", "/services/", "/contact/"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'name="robots" content="noindex,follow"')
                self.assertContains(response, 'class="info-notice"')

    def test_privacy_and_terms_pages_are_present_and_clearly_marked_for_review(self):
        for path in ("/privacy/", "/terms/"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'class="info-notice"')
                self.assertContains(response, 'name="robots" content="noindex,follow"')


    def test_public_information_pages_use_branded_accessible_layout(self):
        for path in ("/about/", "/services/", "/contact/", "/privacy/", "/terms/"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'class="info-hero"')
                self.assertContains(response, 'class="site-footer"')
                self.assertContains(response, 'class="info-breadcrumb"')
                self.assertContains(response, 'class="skip-link"')
                self.assertContains(response, 'name="robots" content="noindex,follow"')

    def test_services_page_uses_only_active_registered_doctors(self):
        from datetime import timedelta
        from django.utils import timezone
        from booking.models import Doctor

        active = Doctor.objects.create(name="پزشک فعال خدمات", specialty="قلب و عروق")
        inactive = Doctor.objects.create(name="پزشک غیرفعال", specialty="تخصص آزمایشی", is_active=False)
        response = self.client.get("/services/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, active.name)
        self.assertContains(response, active.specialty)
        self.assertContains(response, f'href="/doctors/{active.pk}/"')
        self.assertNotContains(response, inactive.name)
        self.assertNotContains(response, inactive.specialty)

    def test_services_page_lists_only_published_active_clinic_services(self):
        from booking.models import Doctor
        from booking.product_models import ClinicService

        doctor = Doctor.objects.create(name="پزشک خدمت تأییدشده", specialty="داخلی")
        published = ClinicService.objects.create(
            name="ویزیت تخصصی",
            slug="specialist-visit",
            short_description="ویزیت با پزشک متخصص",
            description="شرح تأییدشده خدمت برای نمایش عمومی.",
            duration_minutes=30,
            price_amount=2500000,
            is_published=True,
        )
        published.doctors.add(doctor)
        ClinicService.objects.create(
            name="خدمت پیش‌نویس",
            slug="draft-service",
            short_description="این خدمت هنوز تأیید نشده است.",
            is_published=False,
        )
        ClinicService.objects.create(
            name="خدمت غیرفعال",
            slug="inactive-service",
            short_description="این خدمت غیرفعال است.",
            is_active=False,
            is_published=True,
        )

        response = self.client.get("/services/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "ویزیت تخصصی")
        self.assertContains(response, "ویزیت با پزشک متخصص")
        self.assertContains(response, "2500000 ریال")
        self.assertContains(response, f'href="/doctors/{doctor.pk}/"')
        self.assertNotContains(response, "خدمت پیش‌نویس")
        self.assertNotContains(response, "خدمت غیرفعال")

    def test_contact_page_does_not_invent_unconfigured_contact_details(self):
        import os
        from unittest.mock import patch

        values = {
            "CLINIC_PHONE": "",
            "CLINIC_EMAIL": "",
            "CLINIC_ADDRESS": "",
            "CLINIC_WORKING_HOURS": "",
        }
        with patch.dict(os.environ, values):
            response = self.client.get("/contact/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "اطلاعات تماس هنوز ثبت نشده است.")
        self.assertNotContains(response, "0912")

    def test_staff_and_patient_workspaces_are_noindex_and_keyboard_skippable(self):
        from django.contrib.auth import get_user_model
        from django.contrib.auth.models import Group
        from booking.models import Doctor
        from booking.product_models import PatientProfile

        user_model = get_user_model()

        def assert_private_workspace(path):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            html = response.content.decode()
            self.assertIn('name="robots" content="noindex,nofollow"', html, path)
            self.assertIn('class="skip-link"', html, path)
            self.assertIn('id="main-content"', html, path)

        patient = user_model.objects.create_user(username="a11y-patient", password="test-only-password")
        PatientProfile.objects.create(user=patient, phone="09125550001", phone_verified_at=__import__("django.utils.timezone", fromlist=["now"]).now())
        self.client.force_login(patient)
        assert_private_workspace("/patient/")

        reception = user_model.objects.create_user(username="a11y-reception", password="test-only-password")
        reception_group, _ = Group.objects.get_or_create(name="Clinic Reception")
        reception.groups.add(reception_group)
        self.client.force_login(reception)
        assert_private_workspace("/staff/queue/")

        doctor_user = user_model.objects.create_user(username="a11y-doctor", password="test-only-password")
        doctor_group, _ = Group.objects.get_or_create(name="Clinic Doctor")
        doctor_user.groups.add(doctor_group)
        doctor = Doctor.objects.create(name="پزشک دسترس‌پذیری", specialty="عمومی", user=doctor_user)
        self.client.force_login(doctor_user)
        assert_private_workspace("/doctor/")

        admin = user_model.objects.create_superuser(username="a11y-admin", email="a11y@example.com", password="test-only-password")
        self.client.force_login(admin)
        for path in ("/finance/", "/reports/analytics/", "/staff/", "/staff/schedule/"):
            assert_private_workspace(path)

        public_response = self.client.get("/about/")
        self.assertEqual(public_response.status_code, 200)
        self.assertContains(public_response, 'class="skip-link"')
        self.assertContains(public_response, 'id="main-content"')


    def test_contact_inquiry_is_validated_and_saved_without_claiming_email_delivery(self):
        from .product_models import ContactInquiry

        response = self.client.post("/contact/", {
            "full_name": "مراجع آزمایشی",
            "phone": "09125551234",
            "email": "",
            "message": "برای دریافت اطلاعات بیشتر تماس بگیرید.",
            "consent": "on",
            "website": "",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "پیام شما ثبت شد.")
        inquiry = ContactInquiry.objects.get(full_name="مراجع آزمایشی")
        self.assertEqual(inquiry.phone, "09125551234")
        self.assertTrue(inquiry.consent_at)
        self.assertEqual(inquiry.consent_policy_version, settings.PRIVACY_POLICY_VERSION)
        self.assertEqual(inquiry.status, "new")
        self.assertNotContains(response, "ایمیل ارسال شد")

    def test_contact_inquiry_requires_consent_and_a_valid_contact_method(self):
        from .product_models import ContactInquiry

        response = self.client.post("/contact/", {
            "full_name": "مراجع بدون راه تماس",
            "phone": "",
            "email": "",
            "message": "پیام آزمایشی",
            "website": "",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "برای پیگیری پیام، شماره همراه یا ایمیل را وارد کنید.")
        self.assertEqual(ContactInquiry.objects.count(), 0)

        response = self.client.post("/contact/", {
            "full_name": "مراجع بدون رضایت",
            "phone": "09125551234",
            "email": "",
            "message": "پیام آزمایشی",
            "website": "",
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(ContactInquiry.objects.count(), 0)

    def test_contact_honeypot_is_not_persisted(self):
        from .product_models import ContactInquiry

        response = self.client.post("/contact/", {
            "full_name": "ربات آزمایشی",
            "phone": "09125551234",
            "message": "پیام ربات",
            "consent": "on",
            "website": "https://spam.invalid",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "پیام شما ثبت شد.")
        self.assertEqual(ContactInquiry.objects.count(), 0)


    def test_shared_header_has_one_services_link_and_complete_footer_structure(self):
        for path in ("/", "/about/", "/services/", "/contact/"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                html = response.content.decode()
                self.assertIn('class="footer-grid"', html)
                self.assertIn('aria-label="راهنمای مراجعه‌کنندگان"', html)
                self.assertIn("شبکه‌های اجتماعی", html)
                for platform in ("اینستاگرام", "تلگرام", "واتساپ", "بله", "سروش", "روبیکا"):
                    self.assertIn(platform, html)
                self.assertNotIn('<div class="footer-map"></div>', html)
                if path == "/":
                    self.assertNotIn("پیوند نقشه پس از ثبت نشانی مرکز فعال می‌شود.", html)
                if path == "/":
                    self.assertEqual(html.count('<a href="#services">خدمات</a>'), 1)
                    self.assertNotIn('<a href="/services/">خدمات</a>', html)

    def test_shared_footer_uses_only_validated_https_social_and_map_urls(self):
        import os
        from unittest.mock import patch
        values = {
            "CLINIC_SOCIAL_INSTAGRAM": "https://instagram.com/araman.example",
            "CLINIC_SOCIAL_TELEGRAM": "javascript:alert(1)",
            "CLINIC_SOCIAL_WHATSAPP": "https://wa.me/989120000000",
            "CLINIC_SOCIAL_BALE": "",
            "CLINIC_SOCIAL_SOROUSH": "http://soroush.example/clinic",
            "CLINIC_SOCIAL_RUBIKA": "https://rubika.ir/araman.example",
            "CLINIC_MAP_URL": "https://maps.google.com/?q=clinic",
        }
        with patch.dict(os.environ, values):
            response = self.client.get("/contact/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'href="https://instagram.com/araman.example"')
        self.assertContains(response, 'href="https://wa.me/989120000000"')
        self.assertContains(response, 'href="https://rubika.ir/araman.example"')
        self.assertContains(response, 'href="https://maps.google.com/?q=clinic"')
        self.assertNotContains(response, "javascript:alert(1)")
        self.assertNotContains(response, "http://soroush.example/clinic")


    def test_doctor_profile_uses_the_same_public_header_and_footer(self):
        from booking.models import Doctor
        doctor = Doctor.objects.create(name="پزشک نمونه پروفایل", specialty="پزشکی عمومی")
        response = self.client.get(f"/doctors/{doctor.pk}/")
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('class="footer-grid"', html)
        self.assertIn('class="public-site info-site"', html)
        self.assertIn('aria-label="منوی اصلی"', html)
        self.assertIn('href="/?doctor=', html)
        self.assertIn("شبکه‌های اجتماعی", html)
        self.assertIn("بازگشت به بالا", html)
