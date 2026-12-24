import unittest

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import override_settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # The regular runtime requirements intentionally omit browser tooling.
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "Install requirements-test.txt to run browser acceptance.")
class AramanBrowserAcceptanceTests(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        super().tearDownClass()

    def setUp(self):
        super().setUp()
        call_command("setup_clinic_roles", verbosity=0)
        call_command("seed_demo", verbosity=0)
        self.reception_group = Group.objects.get(name="Clinic Reception")
        self.reception = get_user_model().objects.create_user(
            username="browser-reception",
            password="Browser-Test-Only-Password-123!",
        )
        self.reception.groups.add(self.reception_group)
        self.page = self.browser.new_page(viewport={"width": 390, "height": 844})

    def tearDown(self):
        self.page.close()
        super().tearDown()

    def assert_no_horizontal_overflow(self, widths):
        for width in widths:
            self.page.set_viewport_size({"width": width, "height": 844})
            self.page.wait_for_timeout(100)
            dimensions = self.page.evaluate(
                "() => ({viewport: window.innerWidth, document: document.documentElement.scrollWidth})"
            )
            self.assertLessEqual(
                dimensions["document"],
                dimensions["viewport"],
                msg=f"Horizontal overflow at {width}px: {dimensions}",
            )

    def test_public_responsive_navigation_theme_and_booking(self):
        response = self.page.goto(self.live_server_url + "/")
        self.assertEqual(response.status, 200)
        self.page.locator("#doctor-showcase .doctor-card").first.wait_for()
        self.assert_no_horizontal_overflow([320, 360, 390, 430, 768, 1024, 1440])

        self.page.set_viewport_size({"width": 390, "height": 844})
        toggle = self.page.locator("#mobile-menu-toggle")
        toggle.click()
        self.assertEqual(toggle.get_attribute("aria-expanded"), "true")
        self.page.keyboard.press("Escape")
        self.assertEqual(toggle.get_attribute("aria-expanded"), "false")

        self.page.locator("#theme-toggle").click()
        self.assertEqual(
            self.page.locator("html").get_attribute("data-theme"),
            "dark",
        )
        self.page.locator("#theme-toggle").click()

        self.page.set_viewport_size({"width": 1280, "height": 900})
        self.page.locator("#stage .doc").first.click()
        self.page.locator("#next").click()
        self.page.locator("#stage .row button").first.click()
        self.page.locator("#next").click()
        self.page.locator("#stage .row").first.locator("button").first.click()
        self.page.locator("#stage .row").nth(1).locator("button").first.click()
        self.page.locator("#next").click()
        self.page.locator("#stage input").nth(0).fill("Browser Acceptance Patient")
        self.page.locator("#stage input").nth(1).fill("09120000000")
        self.page.locator("#next").click()

        if settings.PAYMENT_TEST_MODE:
            self.page.get_by_text("این درگاه بانکی واقعی نیست").wait_for()
            self.assert_no_horizontal_overflow([320, 360, 390, 768])
            self.page.get_by_role("button", name="شبیه‌سازی موفق").click()
            self.page.get_by_text("پرداخت آزمایشی موفق بود").wait_for()
            self.assert_no_horizontal_overflow([320, 390, 768])
        else:
            self.page.get_by_text("مدیریت نوبت شما").wait_for()

        manage_path = self.page.locator('a[href^="/appointment/manage/"]').first.get_attribute("href")
        self.assertTrue(manage_path)
        manage_response = self.page.goto(self.live_server_url + manage_path)
        self.assertEqual(manage_response.status, 200)
        self.assertIn("no-store", manage_response.headers.get("cache-control", "").lower())
        self.assertEqual(manage_response.headers.get("referrer-policy"), "no-referrer")
        self.page.get_by_text("مدیریت نوبت شما").wait_for()
        self.assert_no_horizontal_overflow([320, 360, 390, 768])

    def test_reception_login_dashboard_and_schedule_work_on_mobile(self):
        self.page.set_viewport_size({"width": 390, "height": 844})
        response = self.page.goto(self.live_server_url + "/accounts/login/")
        self.assertEqual(response.status, 200)
        self.page.locator("#id_username").fill("browser-reception")
        self.page.locator("#id_password").fill("Browser-Test-Only-Password-123!")
        self.page.locator('form button[type="submit"]').click()
        self.page.wait_for_url("**/staff/")
        self.page.get_by_role("heading", name="پنل پذیرش").wait_for()
        self.assert_no_horizontal_overflow([320, 360, 390, 768, 1024])

        self.page.goto(self.live_server_url + "/staff/schedule/")
        self.page.get_by_role("heading", name="برنامه کاری و مرخصی پزشکان").wait_for()
        self.assert_no_horizontal_overflow([320, 360, 390, 768])
        self.page.locator("#schedule-doctor").select_option(index=0)
        self.page.locator("#weekday").select_option("0")
        self.page.locator("#start-time").fill("08:00")
        self.page.locator("#end-time").fill("12:00")
        self.page.locator("#slot-minutes").fill("30")
        self.page.locator(".schedule-form button[type='submit']").click()
        self.page.get_by_text("برنامه هفتگی پزشک با موفقیت ثبت شد.").wait_for()
