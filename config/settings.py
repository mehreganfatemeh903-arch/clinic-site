import os
import re
from pathlib import Path
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent.parent

def env_bool(name, default=False):
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}

DEBUG = env_bool("DJANGO_DEBUG", False)
DEPLOYMENT_ENV = os.environ.get("DEPLOYMENT_ENV", "development" if DEBUG else "production").strip().lower()
if DEPLOYMENT_ENV not in {"development", "staging", "production"}:
    raise RuntimeError("DEPLOYMENT_ENV must be development, staging, or production.")
if not DEBUG and DEPLOYMENT_ENV == "development":
    raise RuntimeError("DJANGO_DEBUG=True is required for the development deployment environment.")
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise RuntimeError("DJANGO_SECRET_KEY is required when DEBUG is disabled.")
    SECRET_KEY = "django-insecure-local-development-only"
if not DEBUG and len(SECRET_KEY) < 50:
    raise RuntimeError("Production DJANGO_SECRET_KEY must contain at least 50 characters.")

ALLOWED_HOSTS = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost" if DEBUG else "").split(",") if h.strip()]
if not DEBUG and (not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS):
    raise RuntimeError("DJANGO_ALLOWED_HOSTS must contain explicit production hostnames; wildcards are forbidden.")

INSTALLED_APPS = ["django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles", "booking"]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "booking.middleware.RequestSecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]
ROOT_URLCONF = "config.urls"
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates", "DIRS": [], "APP_DIRS": True, "OPTIONS": {"context_processors": ["django.template.context_processors.request", "django.contrib.auth.context_processors.auth", "django.contrib.messages.context_processors.messages", "booking.context_processors.clinic_branding"]}}]

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
if DATABASE_URL:
    parsed = urlparse(DATABASE_URL)
    if parsed.scheme not in {"postgres", "postgresql", "postgresql+psycopg"}:
        raise RuntimeError("DATABASE_URL must use PostgreSQL.")
    DATABASES = {"default": {"ENGINE": "django.db.backends.postgresql", "NAME": parsed.path.lstrip("/"), "USER": parsed.username or "", "PASSWORD": parsed.password or "", "HOST": parsed.hostname or "", "PORT": parsed.port or 5432, "CONN_MAX_AGE": int(os.environ.get("DB_CONN_MAX_AGE", "60")), "OPTIONS": {"sslmode": os.environ.get("DB_SSLMODE", "require")} if not DEBUG else {}}}
else:
    if not DEBUG:
        raise RuntimeError("Production requires DATABASE_URL for PostgreSQL.")
    browser_test_db = os.environ.get("ARAMAN_BROWSER_TEST_DB", "").strip()
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": browser_test_db or BASE_DIR / "db.sqlite3"}}

LANGUAGE_CODE = "fa"
TIME_ZONE = "Asia/Tehran"
USE_I18N = True
USE_TZ = True
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": (
            "django.contrib.staticfiles.storage.StaticFilesStorage"
            if DEBUG else "whitenoise.storage.CompressedManifestStaticFilesStorage"
        )
    },
}
WHITENOISE_AUTOREFRESH = DEBUG
WHITENOISE_USE_FINDERS = DEBUG
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

PRIVACY_POLICY_VERSION = os.environ.get("PRIVACY_POLICY_VERSION", "2026-12-25").strip()[:20]

AI_ASSISTANT_ENABLED = env_bool("AI_ASSISTANT_ENABLED", False)
AI_ASSISTANT_API_KEY = os.environ.get("AI_ASSISTANT_API_KEY", "").strip()
AI_ASSISTANT_MODEL = os.environ.get("AI_ASSISTANT_MODEL", "").strip()
AI_ASSISTANT_API_URL = os.environ.get(
    "AI_ASSISTANT_API_URL", "https://api.openai.com/v1/chat/completions"
).strip()
AI_ASSISTANT_TIMEOUT = int(os.environ.get("AI_ASSISTANT_TIMEOUT", "8"))
if AI_ASSISTANT_ENABLED:
    ai_url = urlparse(AI_ASSISTANT_API_URL)
    if ai_url.scheme != "https" or not ai_url.netloc:
        raise RuntimeError("AI_ASSISTANT_API_URL must use HTTPS.")
    if not AI_ASSISTANT_API_KEY or not AI_ASSISTANT_MODEL:
        raise RuntimeError("AI assistant requires AI_ASSISTANT_API_KEY and AI_ASSISTANT_MODEL.")
    if AI_ASSISTANT_TIMEOUT < 3 or AI_ASSISTANT_TIMEOUT > 15:
        raise RuntimeError("AI_ASSISTANT_TIMEOUT must be between 3 and 15 seconds.")

# Self-hosted Jitsi Meet integration. Tokens are issued only after appointment authorization.
JITSI_ENABLED = env_bool("JITSI_ENABLED", False)
JITSI_DOMAIN = os.environ.get("JITSI_DOMAIN", "").strip().lower()
JITSI_APP_ID = os.environ.get("JITSI_APP_ID", "").strip()
JITSI_APP_SECRET = os.environ.get("JITSI_APP_SECRET", "").strip()
JITSI_TOKEN_TTL_MINUTES = int(os.environ.get("JITSI_TOKEN_TTL_MINUTES", "30"))
JITSI_JOIN_BEFORE_MINUTES = int(os.environ.get("JITSI_JOIN_BEFORE_MINUTES", "15"))
JITSI_JOIN_AFTER_MINUTES = int(os.environ.get("JITSI_JOIN_AFTER_MINUTES", "60"))
if JITSI_ENABLED:
    jitsi_url = urlparse("https://" + JITSI_DOMAIN)
    if not re.fullmatch(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)(?:\.(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?))*", JITSI_DOMAIN) or jitsi_url.hostname != JITSI_DOMAIN or jitsi_url.netloc != JITSI_DOMAIN:
        raise RuntimeError("JITSI_DOMAIN must be a hostname only, without scheme, path, or port.")
    if not JITSI_APP_ID or len(JITSI_APP_SECRET) < 32:
        raise RuntimeError("Jitsi requires JITSI_APP_ID and a JITSI_APP_SECRET of at least 32 characters.")
    if not 5 <= JITSI_TOKEN_TTL_MINUTES <= 60:
        raise RuntimeError("JITSI_TOKEN_TTL_MINUTES must be between 5 and 60.")
    if not 0 <= JITSI_JOIN_BEFORE_MINUTES <= 60 or not 0 <= JITSI_JOIN_AFTER_MINUTES <= 240:
        raise RuntimeError("Jitsi appointment join windows are outside the allowed bounds.")

PAYMENT_TEST_MODE = env_bool("PAYMENT_TEST_MODE", False)
if not DEBUG and PAYMENT_TEST_MODE:
    raise RuntimeError("PAYMENT_TEST_MODE must never be enabled in production.")
PAYMENT_DEPOSIT_AMOUNT = int(os.environ.get("PAYMENT_DEPOSIT_AMOUNT", "150000"))
PAYMENT_FULL_AMOUNT = int(os.environ.get("PAYMENT_FULL_AMOUNT", "500000"))
ZARINPAL_MERCHANT_ID = os.environ.get("ZARINPAL_MERCHANT_ID", "").strip()
ZARINPAL_SANDBOX = env_bool("ZARINPAL_SANDBOX", False)
if not DEBUG and DEPLOYMENT_ENV == "production" and ZARINPAL_SANDBOX:
    raise RuntimeError("ZARINPAL_SANDBOX must be disabled in production; secure staging may use the sandbox gateway.")

KAVENEGAR_API_KEY = os.environ.get("KAVENEGAR_API_KEY", "").strip()
KAVENEGAR_SENDER = os.environ.get("KAVENEGAR_SENDER", "").strip()
KAVENEGAR_VERIFY_TEMPLATE = os.environ.get("KAVENEGAR_VERIFY_TEMPLATE", "").strip()
KAVENEGAR_TIMEOUT = int(os.environ.get("KAVENEGAR_TIMEOUT", "10"))
if KAVENEGAR_TIMEOUT < 3 or KAVENEGAR_TIMEOUT > 30:
    raise RuntimeError("KAVENEGAR_TIMEOUT must be between 3 and 30 seconds.")
if PAYMENT_DEPOSIT_AMOUNT <= 0 or PAYMENT_FULL_AMOUNT <= 0:
    raise RuntimeError("Payment amounts must be positive integers in Rial.")

CSRF_TRUSTED_ORIGINS = [x.strip() for x in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if x.strip()]
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https") if env_bool("TRUST_PROXY_SSL", False) else None
SECURE_SSL_REDIRECT = True if not DEBUG else env_bool("SECURE_SSL_REDIRECT", False)
SESSION_COOKIE_SECURE = (not DEBUG) or env_bool("SESSION_COOKIE_SECURE", False)
CSRF_COOKIE_SECURE = (not DEBUG) or env_bool("CSRF_COOKIE_SECURE", False)
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
X_FRAME_OPTIONS = "DENY"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
SECURE_HSTS_SECONDS = int(os.environ.get("SECURE_HSTS_SECONDS", "31536000" if not DEBUG else "0"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool("SECURE_HSTS_INCLUDE_SUBDOMAINS", not DEBUG)
SECURE_HSTS_PRELOAD = env_bool("SECURE_HSTS_PRELOAD", False)
if not DEBUG and SECURE_HSTS_SECONDS < 1:
    raise RuntimeError("Production requires HSTS to be enabled; use HTTPS for the entire hostname first.")

if os.environ.get("REDIS_URL"):
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": os.environ["REDIS_URL"], "KEY_PREFIX": "clinic_site", "TIMEOUT": 300}}
else:
    if not DEBUG:
        raise RuntimeError("Production requires REDIS_URL for shared rate limiting.")
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "clinic-site-local"}}

EMAIL_BACKEND = os.environ.get("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend" if DEBUG else "django.core.mail.backends.smtp.EmailBackend")
EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_TIMEOUT = int(os.environ.get("EMAIL_TIMEOUT", "15"))
if EMAIL_TIMEOUT < 1 or EMAIL_TIMEOUT > 120:
    raise RuntimeError("EMAIL_TIMEOUT must be between 1 and 120 seconds.")
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
EMAIL_USE_SSL = env_bool("EMAIL_USE_SSL", False)
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "no-reply@example.invalid")
if EMAIL_USE_TLS and EMAIL_USE_SSL:
    raise RuntimeError("Configure only one SMTP transport mode: TLS or SSL, not both.")
if not DEBUG:
    if EMAIL_BACKEND != "django.core.mail.backends.smtp.EmailBackend":
        raise RuntimeError("Production requires the SMTP email backend; console email is development-only.")
    if not EMAIL_HOST or not DEFAULT_FROM_EMAIL or DEFAULT_FROM_EMAIL.endswith(".invalid"):
        raise RuntimeError("Production SMTP requires a real EMAIL_HOST and DEFAULT_FROM_EMAIL.")
    if not EMAIL_USE_TLS and not EMAIL_USE_SSL:
        raise RuntimeError("Production SMTP must use TLS or SSL; unencrypted email transport is forbidden.")
    if bool(EMAIL_HOST_USER) != bool(EMAIL_HOST_PASSWORD):
        raise RuntimeError("Configure both EMAIL_HOST_USER and EMAIL_HOST_PASSWORD, or neither.")

DATA_UPLOAD_MAX_MEMORY_SIZE = 1_048_576
FILE_UPLOAD_MAX_MEMORY_SIZE = 1_048_576

LOGIN_REDIRECT_URL = "/staff/"
LOGOUT_REDIRECT_URL = "/"
