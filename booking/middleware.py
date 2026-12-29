import hashlib
from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse, JsonResponse


def _rate_limit_client_address(request):
    """Use Caddy's appended client address only when proxy headers are trusted."""
    address = request.META.get("REMOTE_ADDR") or "unknown"
    if settings.SECURE_PROXY_SSL_HEADER:
        forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR", "")
        forwarded_addresses = [part.strip() for part in forwarded_for.split(",") if part.strip()]
        # Caddy appends the socket peer address after any client-supplied values.
        # The rightmost value is therefore the address observed by the trusted proxy.
        if forwarded_addresses:
            address = forwarded_addresses[-1]
    return address


class RequestSecurityMiddleware:
    BODY_LIMIT = 16 * 1024
    WINDOW_SECONDS = 60
    BOOK_LIMIT = 8
    PAYMENT_LIMIT = 20
    LOGIN_LIMIT = 10
    AUTH_POST_PATHS = {
        "/accounts/login/",
        "/accounts/password_reset/",
        "/admin/login/",
    }

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path
        auth_post = request.method == "POST" and path in self.AUTH_POST_PATHS
        guide_post = request.method == "POST" and path == "/api/guide/"
        patient_verify_post = request.method == "POST" and path == "/patient/verify-phone/"
        patient_register_post = request.method == "POST" and path == "/accounts/patient/register/"
        protected = path in {"/api/book/", "/contact/"} or path.startswith("/appointment/manage/") or (
            path.startswith("/payment/mock/") and path.endswith("/result/")
        ) or auth_post or guide_post or patient_verify_post or patient_register_post
        if protected:
            try:
                declared_length = int(request.META.get("CONTENT_LENGTH") or 0)
            except (TypeError, ValueError):
                return JsonResponse({"error": "invalid_content_length"}, status=400)
            if declared_length > self.BODY_LIMIT:
                return JsonResponse({"error": "request_too_large"}, status=413)
            if request.method == "POST" and len(request.body) > self.BODY_LIMIT:
                return JsonResponse({"error": "request_too_large"}, status=413)
            if request.method == "POST":
                address = _rate_limit_client_address(request)
                digest = hashlib.sha256(address.encode("utf-8", "ignore")).hexdigest()[:24]
                if path == "/api/book/":
                    bucket, limit = "book", self.BOOK_LIMIT
                elif path == "/contact/":
                    bucket, limit = "contact", 5
                elif path == "/api/guide/":
                    bucket, limit = "guide", 20
                elif path == "/patient/verify-phone/":
                    bucket, limit = "patient_verify", 5
                elif path == "/accounts/patient/register/":
                    bucket, limit = "patient_register", 5
                elif path.startswith("/appointment/manage/"):
                    bucket, limit = "manage", 10
                elif path.startswith("/payment/mock/"):
                    bucket, limit = "payment", self.PAYMENT_LIMIT
                else:
                    bucket, limit = "auth", self.LOGIN_LIMIT
                key = f"rate:{bucket}:{digest}"
                try:
                    cache.add(key, 0, timeout=self.WINDOW_SECONDS)
                    count = cache.incr(key)
                except ValueError:
                    cache.set(key, 1, timeout=self.WINDOW_SECONDS)
                    count = 1
                if count > limit:
                    if path == "/contact/":
                        return HttpResponse("تعداد ارسال پیام بیش از حد مجاز است. کمی بعد دوباره تلاش کنید.", status=429)
                    return JsonResponse({"error": "rate_limited"}, status=429)

        response = self.get_response(request)
        headers = {
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "strict-origin-when-cross-origin",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
            "Content-Security-Policy": "default-src 'self'; base-uri 'self'; object-src 'none'; frame-ancestors 'none'; form-action 'self'; img-src 'self' data:; script-src 'self'; style-src 'self' 'unsafe-inline'",
        }
        for name, value in headers.items():
            if name not in response:
                response[name] = value

        # The default site policy intentionally denies camera/microphone and
        # third-party frames. A Jitsi room is the sole exception, and only
        # when the self-hosted meeting service is explicitly enabled.
        if path.startswith("/appointments/") and path.endswith("/video/") and settings.JITSI_ENABLED:
            jitsi_origin = f"https://{settings.JITSI_DOMAIN}"
            response["Content-Security-Policy"] = (
                "default-src 'self'; base-uri 'self'; object-src 'none'; "
                f"frame-src 'self' {jitsi_origin}; "
                "frame-ancestors 'none'; form-action 'self'; "
                f"img-src 'self' data: blob: {jitsi_origin}; "
                f"script-src 'self' {jitsi_origin}; "
                f"connect-src 'self' {jitsi_origin} wss://{settings.JITSI_DOMAIN} blob:; "
                f"media-src 'self' blob: {jitsi_origin}; worker-src 'self' blob:; "
                "style-src 'self' 'unsafe-inline'"
            )
            response["Permissions-Policy"] = (
                f'camera=(self "{jitsi_origin}"), '
                f'microphone=(self "{jitsi_origin}"), '
                f'display-capture=(self "{jitsi_origin}"), '
                f'autoplay=(self "{jitsi_origin}")'
            )

        if path.startswith("/appointment/manage/"):
            response["Referrer-Policy"] = "no-referrer"
            response["Cache-Control"] = "private, no-store, no-cache, max-age=0"
            response["Pragma"] = "no-cache"
        if path.startswith(("/payment/mock/", "/payment/zarinpal/")):
            response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response["Pragma"] = "no-cache"
            response["Referrer-Policy"] = "no-referrer"
        private_prefixes = (
            "/admin/", "/accounts/", "/staff/", "/doctor/", "/patient/",
            "/finance/", "/reports/", "/appointment/manage/",
            "/payment/mock/", "/payment/zarinpal/", "/setup/invoice/",
        )
        if path.startswith(private_prefixes):
            response["X-Robots-Tag"] = "noindex, nofollow, noarchive"
        return response
