# راه‌اندازی رایگان و وضعیت عملیاتی کلینیک

این راهنما برای اجرای محلی و آزمایشی پروژه است. برای این حالت سرویس پولی لازم نیست.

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

با `PAYMENT_TEST_MODE=False` بیمار می‌تواند نوبت ثبت کند. سیستم رکورد پرداخت را با وضعیت «در انتظار» نگه می‌دارد و بیمار را به صفحه پیگیری محرمانه نوبت هدایت می‌کند. کارکنان باید پرداخت را خارج از سامانه و طبق رویه کلینیک بررسی کنند؛ سپس پذیرش/مدیر می‌تواند پس از تطبیق رسید و مبلغ، آن را دستی تأیید کند. این نسخه وجهی دریافت نمی‌کند و هیچ پرداختی را خودکار موفق اعلام نمی‌کند.

با `PAYMENT_TEST_MODE=True` فقط در محیط توسعه، درگاه شبیه‌سازی‌شده برای آزمون فعال می‌شود. هرگز این گزینه را در محیط واقعی روشن نکنید.

## ایمیل بدون هزینه

پیش‌فرض توسعه `django.core.mail.backends.console.EmailBackend` است. این backend فقط پیام‌های فراخوانی‌شده را در ترمینال چاپ می‌کند و ایمیل واقعی ارسال نمی‌شود. رویدادهای رزرو، لغو، تغییر زمان، پذیرش، ارجاع و تأیید پرداخت به Outbox پیامکی افزوده می‌شوند. فرمان `python manage.py process_notifications --limit 100` worker صف است؛ برای پردازش خودکار باید در محیط مقصد با Task Scheduler یا cron (مثلاً هر دقیقه) اجرا شود. تا زمان پیکربندی provider پیامک، پیام‌ها ارسال نمی‌شوند و worker آن‌ها را موفق ثبت نمی‌کند. ایمیل بیمار و OTP هنوز فعال نیستند.

## زمان‌بندی پردازش اعلان‌ها

صف اعلان به‌صورت خودکار و دائمی اجرا نمی‌شود. در Windows Task Scheduler یا cron باید فرمان زیر با همان محیط مجازی و متغیرهای محیطی برنامه زمان‌بندی شود؛ برای نمونه هر یک دقیقه:

```powershell
python manage.py process_notifications --limit 100
```

تا وقتی provider پیامک مشتری تنظیم نشده است، worker پیامک را به‌عنوان ارسال‌شده ثبت نمی‌کند. برای فعال‌سازی باید provider واقعی، کلید API و سیاست retry/هزینه آن توسط مشتری تأمین و در staging آزمایش شود.

## اجرای Production با Gunicorn و فایل‌های ایستا

بسته استقرار از Gunicorn برای اجرای WSGI و WhiteNoise برای ارائه فایل‌های static نسخه‌دار استفاده می‌کند. پس از تنظیم متغیرهای Production و پیش از بالا آوردن سرویس:

```powershell
python -m pip install -r requirements.txt
python manage.py check --deploy
python manage.py collectstatic --noinput
gunicorn config.wsgi:application --bind 0.0.0.0:$env:PORT --workers 3 --timeout 60
```

در Linux/Container مقدار bind را معمولاً به شکل `0.0.0.0:${PORT:-8000}` تنظیم کنید. اجرای migration در Production باید پس از تهیه backup و بررسی روی staging، جداگانه و کنترل‌شده انجام شود؛ فرمان start نباید دیتابیس را خودکار reset یا migrate کند.

## امنیت و محیط واقعی

محیط واقعی به HTTPS معتبر، `DJANGO_DEBUG=False`، کلید حداقل ۵۰ کاراکتری، دامنه‌های مجاز صریح (بدون `*`)، `CSRF_TRUSTED_ORIGINS` با نشانی HTTPS واقعی، PostgreSQL اجباری، Redis مشترک، SMTP واقعی با `EMAIL_TIMEOUT` محدود، HSTS، پشتیبان‌گیری و آزمون بازیابی نیاز دارد. درگاه زرین‌پال فاکتور راه‌اندازی نیز در Production فقط با `ZARINPAL_SANDBOX=False` مجاز است. حساب‌های کارکنان باید گذرواژه حداقل ۱۲ کاراکتری و غیررایج داشته باشند. تنظیمات production در نبود این وابستگی‌ها fail-closed هستند.

- هرگز CSRF را خاموش نکنید و `null` را به trusted origins اضافه نکنید.
- دیتابیس و اطلاعات بیماران را در Git یا فایل‌های عمومی قرار ندهید.
- فایل `.env`، نسخه‌های پشتیبان و کلیدهای خصوصی را commit نکنید.
- پیش از هر به‌روزرسانی از دیتابیس و فایل‌های رسانه‌ای نسخه پشتیبان بگیرید و بازیابی آن را آزمایش کنید.
- این پروژه ابزار مدیریت نوبت است؛ ابزار تشخیص، تجویز یا پرونده پزشکی تأییدشده نیست.

## بررسی خودکار و پذیرش

GitHub Actions بررسی Django، تغییرات migration، نحو JavaScript و کل تست‌ها را اجرا می‌کند. تست‌های خودکار جایگزین بررسی دستی جریان رزرو در مرورگر، بررسی واقعی ایمیل، بازیابی نسخه پشتیبان، تست بار یا ممیزی امنیتی مستقل نیستند.
