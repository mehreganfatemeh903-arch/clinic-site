from django.conf import settings
from django.test import TestCase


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
                self.assertContains(response, "پس از تأیید رسمی مدیریت مرکز")

    def test_privacy_and_terms_pages_are_present_and_clearly_marked_for_review(self):
        for path in ("/privacy/", "/terms/"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "پیش‌نویس فنی")
                self.assertContains(response, 'name="robots" content="noindex,follow"')
