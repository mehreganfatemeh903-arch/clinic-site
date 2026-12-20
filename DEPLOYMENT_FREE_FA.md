# راه‌اندازی رایگان و وضعیت عملیاتی کلینیک

این راهنما برای اجرای محلی و آزمایشی پروژه است. هیچ سرویس پولی لازم نیست.

## اجرای محلی در ویندوز

در PowerShell از ریشه پروژه:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

مقدار تولیدشده را در `DJANGO_SECRET_KEY` قرار دهید. فایل `.env` به‌صورت خودکار توسط Django خوانده نمی‌شود؛ متغیرها را در نشست PowerShell تنظیم کنید یا از روش امن مدیریت متغیرهای محیطی سیستم استفاده کنید.

```powershell
$env:DJANGO_DEBUG = "True"
$env:DJANGO_SECRET_KEY = "یک-کلید-تصادفی-طولانی-و-خصوصی"
$env:DJANGO_ALLOWED_HOSTS = "127.0.0.1,localhost"
$env:PAYMENT_TEST_MODE = "False"
python manage.py migrate
python manage.py check
python manage.py test
python manage.py runserver
```

## رزرو بدون پرداخت آنلاین

با `PAYMENT_TEST_MODE=False` بیمار می‌تواند نوبت ثبت کند. سیستم یک رکورد پرداخت با وضعیت «در انتظار» می‌سازد و بیمار را به صفحه پیگیری محرمانه نوبت هدایت می‌کند. کارکنان باید پرداخت را خارج از سامانه و طبق رویه کلینیک بررسی کنند. این نسخه هیچ وجهی دریافت نمی‌کند و پرداخت دستی را خودکار «موفق» نمی‌کند.

با `PAYMENT_TEST_MODE=True` فقط در محیط توسعه، درگاه شبیه‌سازی‌شده برای آزمون فعال می‌شود. هرگز این گزینه را در محیط واقعی روشن نکنید.

## ایمیل بدون هزینه

پیش‌فرض توسعه `django.core.mail.backends.console.EmailBackend` است. پیام‌های ارسالی Django در ترمینال چاپ می‌شوند و ایمیل واقعی ارسال نمی‌شود. برای ارسال واقعی باید سرویس ایمیل معتبر و تنظیمات محرمانه آن فراهم شود؛ هیچ رمز یا کلید سرویس را داخل Git ثبت نکنید.

## امنیت و محیط واقعی

محیط واقعی به HTTPS معتبر، `DJANGO_DEBUG=False`، کلید محرمانه قوی، دامنه‌های مجاز دقیق، `CSRF_TRUSTED_ORIGINS` با نشانی HTTPS واقعی، PostgreSQL، کش اشتراکی مانند Redis، ایمیل عملیاتی، پشتیبان‌گیری و آزمون بازیابی نیاز دارد. تنظیمات production عمداً در نبود این وابستگی‌ها fail-closed هستند.

- هرگز CSRF را خاموش نکنید و `null` را به trusted origins اضافه نکنید.
- دیتابیس و اطلاعات بیماران را در Git یا فایل‌های عمومی قرار ندهید.
- فایل `.env`، نسخه‌های پشتیبان و کلیدهای خصوصی را commit نکنید.
- پیش از هر به‌روزرسانی از دیتابیس و فایل‌های رسانه‌ای نسخه پشتیبان بگیرید و بازیابی آن را آزمایش کنید.
- این پروژه ابزار مدیریت نوبت است؛ ابزار تشخیص، تجویز یا پرونده پزشکی تأییدشده نیست.

## بررسی خودکار

GitHub Actions پس از push و Pull Request این موارد را اجرا می‌کند: بررسی Django، کنترل تغییرات migration، بررسی نحوی JavaScript و کل مجموعه تست‌ها. سبز شدن CI جایگزین آزمون عملی روی سرور و ارزیابی امنیتی مستقل نیست.
