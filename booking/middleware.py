import hashlib
from django.core.cache import cache
from django.http import JsonResponse


class RequestSecurityMiddleware:
    BODY_LIMIT = 16 * 1024
    WINDOW_SECONDS = 60
    BOOK_LIMIT = 8
    PAYMENT_LIMIT = 20

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path
        protected = path == "/api/book/" or path.startswith("/appointment/manage/") or (
            path.startswith("/payment/mock/") and path.endswith("/result/")
        )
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
                address = request.META.get("REMOTE_ADDR", "unknown")
                digest = hashlib.sha256(address.encode("utf-8", "ignore")).hexdigest()[:24]
                bucket = "book" if path == "/api/book/" else ("manage" if path.startswith("/appointment/manage/") else "payment")
                key = f"rate:{bucket}:{digest}"
                limit = self.BOOK_LIMIT if bucket == "book" else (10 if bucket == "manage" else self.PAYMENT_LIMIT)
                try:
                    cache.add(key, 0, timeout=self.WINDOW_SECONDS)
                    count = cache.incr(key)
                except ValueError:
                    cache.set(key, 1, timeout=self.WINDOW_SECONDS)
                    count = 1
                if count > limit:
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
        if path.startswith("/payment/mock/"):
            response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response["Pragma"] = "no-cache"
            response["Referrer-Policy"] = "no-referrer"
        return response
