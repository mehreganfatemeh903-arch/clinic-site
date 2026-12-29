import os
from concurrent.futures import ThreadPoolExecutor
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
import http.client

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if os.environ.get("DATABASE_URL", "").strip():
    raise RuntimeError("Browser acceptance refuses to run against a configured PostgreSQL database.")

BROWSER_TEST_DIR = Path(tempfile.mkdtemp(prefix="araman-browser-test-"))
os.environ["ARAMAN_BROWSER_TEST_DB"] = str(BROWSER_TEST_DIR / "browser-test.sqlite3")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django

django.setup()

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.db import connections

from booking.models import Appointment, Doctor, DoctorSchedule
from booking.product_models import NotificationOutbox

from playwright.sync_api import sync_playwright


BASE_URL = "http://127.0.0.1:8765"


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def assert_no_horizontal_overflow(page, widths):
    for width in widths:
        page.set_viewport_size({"width": width, "height": 844})
        page.wait_for_timeout(100)
        dimensions = page.evaluate(
            "() => ({viewport: window.innerWidth, document: document.documentElement.scrollWidth})"
        )
        require(
            dimensions["document"] <= dimensions["viewport"],
            f"Horizontal overflow at {width}px: {dimensions}",
        )


def prepare_demo_database():
    call_command("migrate", interactive=False, verbosity=0)
    call_command("setup_clinic_roles", verbosity=0)
    call_command("seed_demo", verbosity=0)

    reception_group = Group.objects.get(name="Clinic Reception")
    user, _ = get_user_model().objects.get_or_create(username="browser-reception")
    user.is_active = True
    user.set_password("Browser-Test-Only-Password-123!")
    user.save()
    user.groups.set([reception_group])

    doctor, _ = Doctor.objects.get_or_create(
        name="Browser Acceptance Doctor",
        defaults={"specialty": "آزمون مرورگر"},
    )
    existing_days = set(
        DoctorSchedule.objects.filter(doctor=doctor).values_list("weekday", flat=True)
    )
    weekday = next((day for day in range(7) if day not in existing_days), 0)
    connections.close_all()
    return doctor.pk, weekday


def wait_for_server(server):
    for _ in range(60):
        if server.poll() is not None:
            raise RuntimeError("Django runserver exited before becoming ready.")

        connection = http.client.HTTPConnection("127.0.0.1", 8765, timeout=2)
        try:
            connection.request("GET", "/")
            response = connection.getresponse()
            response.read()
            if response.status == 200:
                return
        except (OSError, http.client.HTTPException):
            pass
        finally:
            connection.close()

        time.sleep(0.5)

    raise RuntimeError("Django runserver did not become ready within 30 seconds.")


def run_browser_acceptance(doctor_id, weekday):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844})
            page.set_default_timeout(10000)
            page.set_default_navigation_timeout(15000)
            print("Browser step: page created; timeouts configured.", flush=True)
            page.on("pageerror", lambda error: print(f"Browser page error: {error}", flush=True))
            page.on("console", lambda message: print(f"Browser console {message.type}: {message.text}", flush=True) if message.type == "error" else None)
            page.on("requestfailed", lambda request: print(f"Browser request failed: {request.url} — {request.failure}", flush=True))
            doctor_api_statuses = []
            def track_relevant_response(response):
                if "/api/doctors/" in response.url:
                    doctor_api_statuses.append(response.status)
                if "app.js" in response.url or "smart-guide.js" in response.url or "/api/doctors/" in response.url or "/api/guide/" in response.url:
                    print(f"Browser response {response.status}: {response.url}", flush=True)
            page.on("response", track_relevant_response)
            print("Browser step: opening homepage.", flush=True)
            response = page.goto(BASE_URL + "/", wait_until="domcontentloaded", timeout=30000)
            print("Browser step: homepage response received.", flush=True)
            require(response is not None and response.status == 200, "Homepage did not return HTTP 200.")
            favicon_response = page.request.get(BASE_URL + "/favicon.ico")
            require(favicon_response.status == 200, "Favicon route did not resolve to the SVG asset.")
            require("image/svg+xml" in favicon_response.headers.get("content-type", ""), "Favicon response has an unexpected content type.")
            print("Browser step: inspecting rendered smart guide DOM after DOMContentLoaded.", flush=True)
            # External resources can delay the window load event indefinitely in CI.
            # The homepage DOM is already available because goto() waits for DOMContentLoaded.
            guide_state = page.evaluate("""() => {
                const field = document.querySelector("#smart-guide-question");
                const form = document.querySelector("#smart-guide-form");
                const describe = (node) => {
                    if (!node) return null;
                    const style = getComputedStyle(node);
                    const rect = node.getBoundingClientRect();
                    return {tag: node.tagName, id: node.id, className: node.className,
                        display: style.display, visibility: style.visibility, opacity: style.opacity,
                        width: Math.round(rect.width), height: Math.round(rect.height)};
                };
                return {url: location.href, title: document.title, readyState: document.readyState,
                    field: describe(field), form: describe(form),
                    section: describe(document.querySelector("#smart-guide")),
                    bodyText: (document.body.innerText || "").slice(0, 900)};
            }""")
            print(f"Rendered smart guide state: {guide_state}", flush=True)
            require(guide_state["field"] is not None, "Smart guide field is absent from rendered homepage DOM.")
            require(guide_state["field"]["width"] > 0 and guide_state["field"]["height"] > 0,
                    f"Smart guide field has no visible layout box: {guide_state}")
            print("Browser step: smart guide field is visible.", flush=True)
            guide_field = page.locator("#smart-guide-question")
            guide_field.scroll_into_view_if_needed(timeout=5000)
            guide_field.fill("چطور نوبت رزرو کنم؟", timeout=8000)
            print("Browser step: smart guide question entered.", flush=True)
            page.locator("#smart-guide-form").dispatch_event("submit", timeout=8000)
            print("Browser step: smart guide submit dispatched.", flush=True)
            page.wait_for_function(
                """() => {
                    const answer = document.querySelector("#smart-guide-answer");
                    return answer && !answer.hasAttribute("aria-busy")
                        && answer.textContent.trim()
                        && !answer.textContent.includes("یکی از موضوع‌ها را انتخاب کنید");
                }""",
                timeout=12000,
            )
            guide_answer = page.locator("#smart-guide-answer").inner_text()
            print(f"Smart guide rendered answer: {guide_answer}", flush=True)
            require("برای ثبت درخواست" in guide_answer,
                    f"Smart guide did not return the expected booking guidance: {guide_answer}")
            for public_path in ("/about/", "/services/", "/contact/", "/privacy/", "/terms/"):
                info_response = page.request.get(BASE_URL + public_path, timeout=10000)
                require(info_response.status == 200, f"Public information page failed: {public_path}")
                page.goto(BASE_URL + public_path, wait_until="domcontentloaded")
                require(page.locator(".info-hero").is_visible(), f"Branded information hero is missing: {public_path}")
                assert_no_horizontal_overflow(page, [320, 360, 390, 768])
                if public_path == "/contact/":
                    require(page.locator("#id_full_name").is_visible(), "Contact inquiry name field is missing.")
                    page.locator("#id_full_name").fill("آزمون مرورگر آرامان")
                    page.locator("#id_phone").fill("09125551234")
                    page.locator("#id_message").fill("آزمون ثبت پیام و نمایش تأیید در فرم تماس.")
                    page.locator("#id_consent").check()
                    page.locator(".contact-submit").click()
                    require(page.get_by_role("status").filter(has_text="پیام شما ثبت شد").is_visible(),
                            "Contact inquiry did not show its successful submission state.")
                    print("Browser step: contact inquiry submitted and confirmation rendered.", flush=True)
            page.goto(BASE_URL + "/", wait_until="domcontentloaded")
            print("Browser step: verifying homepage doctor API response.", flush=True)
            require(doctor_api_statuses and doctor_api_statuses[-1] == 200,
                    f"Homepage doctors API did not return HTTP 200: {doctor_api_statuses}")
            print(f"Homepage doctors API status: {doctor_api_statuses[-1]}", flush=True)
            print("Browser step: verifying booking JavaScript loaded by the homepage.", flush=True)
            scripts = page.locator("script[src]").evaluate_all("(nodes) => nodes.map(n => n.src)")
            booking_scripts = [src for src in scripts if "/static/booking/app.js" in src]
            require(bool(booking_scripts), f"Booking JavaScript was not included by the homepage: {scripts}")
            print(f"Booking JavaScript included in homepage: {booking_scripts}", flush=True)
            print("Browser step: waiting for doctor cards.", flush=True)
            page.locator("#doctor-showcase .doctor-card").first.wait_for(timeout=12000)
            print("Browser step: doctor cards rendered.", flush=True)
            # Doctor cards are primary content, not scroll-triggered decoration.
            initial_card_state = page.locator("#doctor-showcase .doctor-card").first.evaluate(
                "(node) => ({opacity: getComputedStyle(node).opacity, visibility: getComputedStyle(node).visibility, display: getComputedStyle(node).display})"
            )
            require(initial_card_state["opacity"] == "1" and initial_card_state["visibility"] == "visible"
                    and initial_card_state["display"] != "none",
                    f"Doctor card is hidden before interaction: {initial_card_state}")
            profile_link = page.locator("#doctor-showcase .doctor-profile-link").first
            profile_href = profile_link.get_attribute("href")
            require(profile_href and profile_href.startswith("/doctors/"),
                    f"Doctor card does not link to its public profile: {profile_href}")
            profile_response = page.request.get(BASE_URL + profile_href)
            require(profile_response.status == 200, f"Doctor profile page failed: {profile_href}")
            profile_html = profile_response.text()
            require("ظرفیت‌های ثبت‌شده" in profile_html and "رزرو با این پزشک" in profile_html,
                    "Doctor profile is missing its availability or booking action.")
            page.goto(BASE_URL + profile_href, wait_until="domcontentloaded")
            page.locator(".doctor-profile-hero").wait_for()
            assert_no_horizontal_overflow(page, [320, 360, 390, 768])
            doctor_api_data = page.request.get(BASE_URL + "/api/doctors/").json()
            require(any(item["id"] == doctor_id for item in doctor_api_data.get("doctors", [])),
                    "Seeded doctor is missing from the public doctor API.")
            page.goto(BASE_URL + f"/?doctor={doctor_id}#book", wait_until="domcontentloaded")
            selected_doctor_data = next(item for item in doctor_api_data["doctors"] if item["id"] == doctor_id)
            page.get_by_text(
                f"پزشک {selected_doctor_data['name']} انتخاب شده است؛ برای دیدن زمان‌های قابل رزرو، شیوه ویزیت را انتخاب کنید."
            ).wait_for(timeout=10000)
            page.goto(BASE_URL + "/", wait_until="domcontentloaded")
            page.locator("#doctor-showcase .doctor-card").first.wait_for(timeout=12000)
            expected_doctor_count = len(doctor_api_data.get("doctors", []))
            require(expected_doctor_count > 0, "Browser acceptance fixture returned no active doctors.")
            page.locator("#spec button").nth(1).click()
            selected_specialty = page.locator("#spec button").nth(1).inner_text()
            page.wait_for_function(
                """(specialty) => {
                    const cards = [...document.querySelectorAll("#doctor-showcase .doctor-card .doctor-meta p")];
                    return cards.length > 0 && cards.every(node => node.textContent.trim() === specialty);
                }""",
                arg=selected_specialty,
                timeout=5000,
            )
            filtered_count = page.locator("#doctor-showcase .doctor-card").count()
            require(filtered_count > 0, "Selecting a specialty did not render matching doctor cards.")
            page.locator("#spec button").first.click()
            page.wait_for_function(
                "(count) => document.querySelectorAll('#doctor-showcase .doctor-card').length === count",
                arg=expected_doctor_count,
                timeout=5000,
            )
            page.wait_for_function(
                "() => document.querySelector('#theme-toggle')?.getAttribute('aria-label') === 'فعال‌سازی حالت تاریک'",
                timeout=15000,
            )
            assert_no_horizontal_overflow(page, [320, 360, 390, 430, 768, 1024, 1440])

            page.set_viewport_size({"width": 390, "height": 844})
            toggle = page.locator("#mobile-menu-toggle")
            toggle.click()
            require(toggle.get_attribute("aria-expanded") == "true", "Mobile menu did not open.")
            page.keyboard.press("Escape")
            require(toggle.get_attribute("aria-expanded") == "false", "Escape did not close the mobile menu.")

            page.locator("#theme-toggle").click()
            require(page.locator("html").get_attribute("data-theme") == "dark", "Dark theme did not activate.")
            page.locator("#theme-toggle").click()

            page.set_viewport_size({"width": 1280, "height": 900})
            doctor_card = page.locator("#doctor-showcase .doctor-card").first
            selected_doctor_name = doctor_card.locator(".doctor-meta h3").inner_text()
            doctor_card.locator("button.doctor-action").click()
            page.get_by_text(
                f"پزشک {selected_doctor_name} انتخاب شده است؛ برای دیدن زمان‌های قابل رزرو، شیوه ویزیت را انتخاب کنید."
            ).wait_for()
            page.get_by_role("button", name="ویزیت حضوری").wait_for()
            if settings.JITSI_ENABLED:
                page.get_by_role("button", name="درخواست مشاوره تصویری").wait_for()
            else:
                require(page.get_by_role("button", name="درخواست مشاوره تصویری").count() == 0, "Video booking must stay hidden until Jitsi is configured.")
            page.get_by_role("button", name="درخواست مشاوره متنی").wait_for()
            page.get_by_role("button", name="ویزیت حضوری").click()
            page.locator("#next").click()
            page.locator("#stage .row").first.locator("button").first.click()
            page.locator("#stage .row").nth(1).locator("button").first.click()
            page.locator("#next").click()
            page.locator("#stage input").nth(0).fill("Browser Acceptance Patient")
            page.locator("#stage input").nth(1).fill("09120000000")
            page.locator("#stage input").nth(2).fill("browser.patient@example.test")
            page.locator("#email-notifications-consent").check()
            page.locator("#privacy-consent").check()
            page.locator("#next").click()

            if settings.PAYMENT_TEST_MODE:
                page.get_by_text("این درگاه بانکی واقعی نیست").wait_for()
                assert_no_horizontal_overflow(page, [320, 360, 390, 768])
                payment_form_state = page.evaluate("""() => {
                    const form = document.querySelector('form[action*="/result/"]');
                    return {
                        href: location.href,
                        origin: location.origin,
                        referrer: document.referrer,
                        frameElement: window.frameElement ? {
                            tag: window.frameElement.tagName,
                            sandbox: window.frameElement.getAttribute("sandbox")
                        } : null,
                        formAction: form?.action || null,
                        formMethod: form?.method || null,
                        csrfFieldPresent: Boolean(form?.querySelector('input[name="csrfmiddlewaretoken"]')),
                        cookiePresent: document.cookie.split(";").some(item => item.trim().startsWith("csrftoken="))
                    };
                }""")
                print(f"Payment form browser context: {payment_form_state}", flush=True)
                def trace_payment_post(request):
                    if request.method == "POST" and "/payment/mock/" in request.url and request.url.endswith("/result/"):
                        try:
                            headers = request.all_headers()
                        except Exception:
                            headers = {}
                        print(
                            "Payment POST trace: "
                            f"url={request.url}; frame_url={request.frame.url}; "
                            f"origin={headers.get('origin')}; referer={headers.get('referer')}; "
                            f"sec_fetch_site={headers.get('sec-fetch-site')}",
                            flush=True,
                        )
                page.on("request", trace_payment_post)
                page.get_by_role("button", name="شبیه‌سازی موفق").click()
                page.get_by_text("پرداخت آزمایشی موفق بود").wait_for()
                assert_no_horizontal_overflow(page, [320, 390, 768])
            else:
                page.get_by_text("مدیریت نوبت شما").wait_for()

            def inspect_email_notification_state():
                try:
                    booked_appointment = Appointment.objects.get(
                        patient_name="Browser Acceptance Patient",
                        phone="09120000000",
                    )
                    queued = NotificationOutbox.objects.filter(
                        channel="email",
                        recipient=booked_appointment.email,
                    ).exists()
                    return (
                        booked_appointment.email,
                        booked_appointment.email_notifications_consent,
                        queued,
                    )
                finally:
                    connections.close_all()

            with ThreadPoolExecutor(max_workers=1) as executor:
                booked_email, email_consent, email_queued = executor.submit(
                    inspect_email_notification_state
                ).result()
            require(booked_email == "browser.patient@example.test", "Optional patient email was not saved.")
            require(email_consent, "Explicit email notification consent was not saved.")
            require(email_queued, "Consented email notification was not queued.")

            manage_path = page.locator('a[href^="/appointment/manage/"]').first.get_attribute("href")
            require(bool(manage_path), "Patient appointment-management link was not rendered.")
            manage_response = page.goto(BASE_URL + manage_path)
            require(manage_response is not None and manage_response.status == 200, "Patient page did not return HTTP 200.")
            require(
                "no-store" in manage_response.headers.get("cache-control", "").lower(),
                "Patient page is missing no-store cache protection.",
            )
            require(
                manage_response.headers.get("referrer-policy") == "no-referrer",
                "Patient page is missing no-referrer protection.",
            )
            page.get_by_text("مدیریت نوبت شما").wait_for()
            assert_no_horizontal_overflow(page, [320, 360, 390, 768])

            page.set_viewport_size({"width": 390, "height": 844})
            login = page.goto(BASE_URL + "/accounts/login/")
            require(login is not None and login.status == 200, "Staff login did not return HTTP 200.")
            page.locator("#id_username").fill("browser-reception")
            page.locator("#id_password").fill("Browser-Test-Only-Password-123!")
            page.locator('form button[type="submit"]').click()
            page.wait_for_url("**/staff/")
            page.get_by_role("heading", name="پنل پذیرش").wait_for()
            assert_no_horizontal_overflow(page, [320, 360, 390, 768, 1024])

            page.goto(BASE_URL + "/staff/schedule/")
            page.get_by_role("heading", name="برنامه کاری و مرخصی پزشکان").wait_for()
            assert_no_horizontal_overflow(page, [320, 360, 390, 768])
            page.locator("#schedule-doctor").select_option(str(doctor_id))
            page.locator("#weekday").select_option(str(weekday))
            page.locator("#start-time").fill("08:00")
            page.locator("#end-time").fill("12:00")
            page.locator("#slot-minutes").fill("30")
            page.get_by_role("button", name="ثبت برنامه هفتگی").click()
            page.get_by_text("برنامه هفتگی پزشک با موفقیت ثبت شد.").wait_for()

            # Verify the public booking flow fails closed when the clinic has no active doctors.
            with ThreadPoolExecutor(max_workers=1) as executor:
                executor.submit(Doctor.objects.update, is_active=False).result()
            page.goto(BASE_URL + "/", wait_until="domcontentloaded")
            page.wait_for_function("""() => {
                const stage = document.querySelector("#stage");
                return document.querySelector("#next")?.disabled
                    && document.querySelector("#fast")?.disabled
                    && stage?.innerText.includes("هنوز پزشک فعالی برای رزرو ثبت نشده است");
            }""", timeout=12000)
            require("پزشکی با این مشخصات پیدا نشد" in page.locator("#doctor-showcase").inner_text(),
                    "Empty doctor showcase did not show its safe empty state.")
            require(page.locator("#next").is_disabled(), "Booking continued with no active doctors.")
            require(page.locator("#fast").is_disabled(), "Fast booking remained available with no active doctors.")
            print("Browser step: empty-clinic booking safely disabled with an explicit explanation.", flush=True)
            print("Browser acceptance passed: responsive layouts, mobile navigation, theme, booking, private follow-up, reception login, schedule creation, and empty-clinic booking guard.")
        except Exception as exc:
            artifact_dir = ROOT / "artifacts"
            artifact_dir.mkdir(exist_ok=True)
            print(f"Browser acceptance failed at URL {page.url if 'page' in locals() else 'browser launch'}: {type(exc).__name__}: {exc}", flush=True)
            if "page" in locals():
                try:
                    page.screenshot(path=str(artifact_dir / "browser-acceptance-failure.png"), full_page=True, timeout=5000)
                except Exception as capture_error:
                    print(f"Could not capture browser screenshot: {capture_error}", flush=True)
                try:
                    (artifact_dir / "browser-acceptance-failure.html").write_text(page.content(), encoding="utf-8")
                except Exception as capture_error:
                    print(f"Could not capture browser HTML: {capture_error}", flush=True)
            raise
        finally:
            browser.close()


def main():
    doctor_id, weekday = prepare_demo_database()
    print(f"Active demo doctors before browser launch: {Doctor.objects.filter(is_active=True).count()}", flush=True)
    env = os.environ.copy()
    server = subprocess.Popen(
        [sys.executable, "manage.py", "runserver", "127.0.0.1:8765", "--noreload"],
        cwd=ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
    )
    try:
        wait_for_server(server)
        run_browser_acceptance(doctor_id, weekday)
    finally:
        if server.poll() is None:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=5)
        connections.close_all()
        shutil.rmtree(BROWSER_TEST_DIR, ignore_errors=True)


if __name__ == "__main__":
    main()
