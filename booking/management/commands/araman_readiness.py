import json
import uuid

from django.conf import settings
from django.core.cache import cache
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor


def _check(key, label, ok, required, success, failure):
    return {
        "key": key,
        "label": label,
        "required": required,
        "status": "ok" if ok else ("blocked" if required else "not_configured"),
        "detail": success if ok else failure,
    }


def configuration_checks():
    """Inspect local configuration only; never print secret values or call providers."""
    secret = str(settings.SECRET_KEY or "")
    hosts = list(settings.ALLOWED_HOSTS)
    csrf_origins = list(settings.CSRF_TRUSTED_ORIGINS)
    smtp = (
        settings.EMAIL_BACKEND == "django.core.mail.backends.smtp.EmailBackend"
        and bool(settings.EMAIL_HOST)
        and bool(settings.DEFAULT_FROM_EMAIL)
        and (settings.EMAIL_USE_TLS or settings.EMAIL_USE_SSL)
        and not (settings.EMAIL_USE_TLS and settings.EMAIL_USE_SSL)
        and bool(settings.EMAIL_HOST_USER) == bool(settings.EMAIL_HOST_PASSWORD)
    )
    checks = [
        _check("debug", "حالت DEBUG", not settings.DEBUG, True,
               "خاموش است", "در محیط عملیاتی باید خاموش باشد."),
        _check("deployment_env", "نوع محیط", settings.DEPLOYMENT_ENV == "production", True,
               "production", "برای پذیرش Production مقدار DEPLOYMENT_ENV باید production باشد."),
        _check("secret_key", "کلید محرمانه Django", len(secret) >= 50 and "REPLACE" not in secret.upper(), True,
               "کلید با طول مناسب تنظیم شده است؛ مقدار آن نمایش داده نمی‌شود.",
               "یک کلید تصادفی اختصاصی حداقل ۵۰ نویسه‌ای تنظیم کنید."),
        _check("allowed_hosts", "دامنه‌های مجاز", bool(hosts) and "*" not in hosts, True,
               "دامنه‌های مجاز محدود شده‌اند.", "DJANGO_ALLOWED_HOSTS باید شامل دامنه‌های واقعی و بدون wildcard باشد."),
        _check("csrf_origins", "مبدأهای مورد اعتماد CSRF",
               bool(csrf_origins) and all(origin.startswith("https://") for origin in csrf_origins), True,
               "همه مبدأها HTTPS هستند.", "DJANGO_CSRF_TRUSTED_ORIGINS باید با مبدأهای HTTPS واقعی تنظیم شود."),
        _check("payment_test_mode", "حالت پرداخت آزمایشی",
               not settings.PAYMENT_TEST_MODE and not settings.ZARINPAL_SANDBOX, True,
               "حالت آزمایشی در Production خاموش است.",
               "PAYMENT_TEST_MODE و ZARINPAL_SANDBOX باید در Production خاموش باشند."),
        _check("smtp", "تنظیمات SMTP رمزنگاری‌شده", smtp, True,
               "SMTP و TLS/SSL تنظیم شده‌اند؛ اتصال واقعی هنوز نیازمند آزمون ارسال است.",
               "SMTP، فرستنده، TLS یا SSL و جفت نام کاربری/گذرواژه را کامل کنید."),
        _check("zarinpal", "درگاه زرین‌پال",
               bool(settings.ZARINPAL_MERCHANT_ID) and not settings.PAYMENT_TEST_MODE and not settings.ZARINPAL_SANDBOX,
               False, "شناسه پذیرنده تنظیم شده؛ تراکنش واقعی هنوز باید آزمایش شود.",
               "اختیاری: شناسه پذیرنده مشتری را پس از آزمون Sandbox تنظیم کنید."),
        _check("kavenegar", "پیامک و OTP",
               bool(settings.KAVENEGAR_API_KEY and settings.KAVENEGAR_SENDER and settings.KAVENEGAR_VERIFY_TEMPLATE),
               False, "اطلاعات اتصال پیامک تنظیم شده؛ ارسال واقعی باید آزمایش شود.",
               "اختیاری: API Key، Sender و قالب Verify مشتری لازم است."),
        _check("jitsi", "تماس تصویری Jitsi",
               bool(settings.JITSI_ENABLED), False,
               "اتصال در تنظیمات فعال است؛ آزمون دوطرفه شبکه و رسانه همچنان لازم است.",
               "اختیاری: سرور Jitsi، JWT، TLS و TURN را راه‌اندازی و سپس JITSI_ENABLED را فعال کنید."),
        _check("ai", "دستیار هوشمند",
               bool(settings.AI_ASSISTANT_ENABLED and settings.AI_ASSISTANT_API_KEY and settings.AI_ASSISTANT_MODEL),
               False, "ارائه‌دهنده و مدل تنظیم شده‌اند؛ آزمون پذیرش و سیاست داده لازم است.",
               "اختیاری و پیش‌فرض خاموش: API Key و Model مشتری و تأیید سیاست پردازش لازم است."),
    ]
    return checks


def runtime_checks():
    checks = []
    database_ok = False
    try:
        if connection.vendor != "postgresql":
            raise RuntimeError("پایگاه داده عملیاتی باید PostgreSQL باشد.")
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        database_ok = True
        checks.append(_check("database", "اتصال PostgreSQL", True, True,
                             "اتصال و پرس‌وجوی ساده موفق بود.", ""))
    except Exception as exc:
        checks.append(_check("database", "اتصال PostgreSQL", False, True, "",
                             f"اتصال برقرار نشد یا موتور PostgreSQL نیست: {exc}"))

    if database_ok:
        try:
            executor = MigrationExecutor(connection)
            pending = executor.migration_plan(executor.loader.graph.leaf_nodes())
            checks.append(_check("migrations", "وضعیت Migrationها", not pending, True,
                                 "همه migrationها اعمال شده‌اند.",
                                 f"{len(pending)} migration اعمال‌نشده وجود دارد؛ ابتدا با برنامه کنترل‌شده migrate کنید."))
        except Exception as exc:
            checks.append(_check("migrations", "وضعیت Migrationها", False, True, "",
                                 f"بررسی migrationها ناموفق بود: {exc}"))
    else:
        checks.append(_check("migrations", "وضعیت Migrationها", False, True, "",
                             "به‌دلیل آماده نبودن پایگاه داده قابل بررسی نیست."))

    try:
        key = f"araman-readiness:{uuid.uuid4().hex}"
        cache.set(key, "ok", timeout=10)
        cache_ok = cache.get(key) == "ok"
        cache.delete(key)
        if not cache_ok:
            raise RuntimeError("آزمون round-trip کش ناموفق بود.")
        checks.append(_check("cache", "کش مشترک Redis", True, True,
                             "نوشتن و خواندن آزمایشی موفق بود.", ""))
    except Exception as exc:
        checks.append(_check("cache", "کش مشترک Redis", False, True, "",
                             f"کش در دسترس نیست یا آزمون آن ناموفق بود: {exc}"))
    return checks


class Command(BaseCommand):
    help = "گزارش آمادگی استقرار آرامان؛ فقط تنظیمات و اتصال‌های محلی را بررسی می‌کند."

    def add_arguments(self, parser):
        parser.add_argument("--json", action="store_true", dest="as_json",
                            help="چاپ گزارش ساخت‌یافته JSON")
        parser.add_argument("--strict", action="store_true",
                            help="در صورت وجود هر مانع ضروری، فرمان را با کد خطا متوقف می‌کند.")

    def handle(self, *args, **options):
        checks = configuration_checks() + runtime_checks()
        blockers = [item for item in checks if item["status"] == "blocked"]
        report = {
            "product": "Araman",
            "target": "production",
            "ready": not blockers,
            "required_blockers": len(blockers),
            "checks": checks,
            "notice": "این گزارش جایگزین آزمون واقعی درگاه، پیامک، ایمیل، تماس تصویری، امنیت مستقل یا پذیرش محیط مشتری نیست.",
        }
        if options["as_json"]:
            self.stdout.write(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            for item in checks:
                marker = {"ok": "OK", "blocked": "BLOCKED", "not_configured": "OPTIONAL"}[item["status"]]
                self.stdout.write(f"[{marker}] {item['label']}: {item['detail']}")
            self.stdout.write(
                f"نتیجه: {'آماده از نظر بررسی‌های محلی' if report['ready'] else 'هنوز آماده Production نیست'}؛ "
                f"{len(blockers)} مانع ضروری."
            )
            self.stdout.write(report["notice"])
        if options["strict"] and blockers:
            raise CommandError(f"Araman production readiness failed: {len(blockers)} required blocker(s).")
