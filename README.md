# Araman Clinic — Appointment & Clinic Operations

سامانه فارسی و راست‌چین آرامان برای نمایش خدمات کلینیک، رزرو نوبت و مدیریت عملیات نوبت‌دهی.

## قابلیت‌های پیاده‌سازی‌شده

- وب‌سایت عمومی با هویت بصری قابل تنظیم، معرفی پزشکان و تخصص‌ها، FAQ و راهنمای محلی کار با سامانه.
- فرایند رزرو چندمرحله‌ای، نمایش ظرفیت‌های آزاد، انتخاب نوع ویزیت و ثبت نوبت.
- نرمال‌سازی ارقام فارسی/عربی شماره تلفن و اعتبارسنجی سمت سرور.
- جلوگیری از رزرو هم‌زمان یک ظرفیت با قید یکتایی پایگاه داده.
- صفحه محرمانه پیگیری نوبت با امکان لغو یا تغییر زمان، مشروط به وضعیت پرداخت.
- برنامه هفتگی پزشک، مرخصی و تولید تکرارپذیر ظرفیت.
- پنل کارکنان با نقش‌های مدیر، پذیرش و پزشک؛ محدودسازی مشاهده پزشک به پروفایل متصل.
- گزارش CSV با کنترل مجوز و خنثی‌سازی ورودی‌های خطرناک spreadsheet.
- دفتر ثبت پرداخت و درگاه Mock صرفاً برای توسعه و آزمون.
- ثبت رخدادهای عملیاتی، محدودیت نرخ، هدرهای امنیتی و محافظت CSRF.
- CI برای بررسی تنظیمات Django، migrationها، JavaScript و تست‌ها.

## وضعیت پرداخت و اعلان‌ها — مهم

این شاخه در حال حاضر **درگاه بانکی واقعی ندارد**. در حالت عادی، ثبت نوبت یک رکورد پرداخت با وضعیت `pending` ایجاد می‌کند؛ این وضعیت به معنی دریافت وجه نیست. درگاه Mock فقط با `PAYMENT_TEST_MODE=True` در توسعه قابل استفاده است و در Production ممنوع است.

گردش ارسال عملیاتی ایمیل/پیامک، تأیید شماره تلفن و صف retry در این نسخه پیاده‌سازی نشده است. تنظیم SMTP به‌تنهایی به معنی ارسال اعلان نیست. هیچ پیام موفقیت ارسال‌شده‌ای نباید به بیمار نمایش داده شود مگر ارسال و تحویل توسط provider واقعاً تأیید شود.

## فناوری‌ها

- Python 3.12
- Django 6.1
- SQLite برای توسعه محلی
- PostgreSQL و Redis برای Production
- HTML, CSS, JavaScript

## راه‌اندازی محلی در Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:DJANGO_DEBUG = "True"
$env:DJANGO_SECRET_KEY = "local-development-secret-change-me"
$env:DJANGO_ALLOWED_HOSTS = "127.0.0.1,localhost"
$env:PAYMENT_TEST_MODE = "False"
python manage.py migrate
python manage.py check
python manage.py test
python manage.py runserver
```

برای اجرای کامل رابط، ابتدا از پنل Django Admin پزشکان، برنامه هفتگی و مرخصی را ثبت کنید؛ سپس ظرفیت‌ها را از پنل کارکنان یا فرمان `generate_slots` بسازید. فرمان `seed_demo` فقط داده ساختگی تولید می‌کند.

## نقش‌ها

```powershell
python manage.py setup_clinic_roles
```

- حساب پذیرش را به گروه `Clinic Reception` اضافه کنید.
- حساب پزشک را به گروه `Clinic Doctor` اضافه و در پروفایل Doctor به فیلد User متصل کنید.
- حساب مدیر باید مجوزهای staff/superuser مناسب داشته باشد.
- از حساب‌های ساختگی و داده غیرواقعی در آزمون استفاده کنید.

## Production

Production فقط با پیکربندی کامل و secrets امن قابل راه‌اندازی است. تنظیمات در نبود PostgreSQL، Redis، کلید محرمانه، میزبان مجاز و SMTP پیکربندی‌شده fail-closed هستند. پیش از استفاده واقعی، HTTPS، دامنه، backup/restore، پایش خطا، کنترل دسترسی، سیاست نگهداری داده، آزمون بار و بررسی امنیت مستقل باید در محیط مقصد تکمیل شوند.

جزئیات و گیت‌های پذیرش در [راهنمای پذیرش انتشار](RELEASE_GATE_FA.md)، [راهنمای امنیت](README_SECURITY_FA.md) و [راهنمای استقرار رایگان/محلی](DEPLOYMENT_FREE_FA.md) آمده است.

## محدوده محصول

این نرم‌افزار سامانه مدیریت نوبت است؛ پرونده الکترونیک سلامت، ابزار تشخیص/تجویز یا سامانه پزشکی دارای گواهی انطباق نیست. تا زمان تکمیل گیت‌های Production از اطلاعات واقعی بیمار در محیط آزمایشی یا دموی عمومی استفاده نکنید.

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/doctors/` | فهرست پزشکان فعال |
| GET | `/api/slots/?doctor=ID` | ظرفیت‌های آزاد ۱۴ روز آینده |
| POST | `/api/book/` | ثبت نوبت با CSRF |
| GET | `/appointment/manage/<token>/` | پیگیری محرمانه نوبت |
| POST | `/appointment/manage/<token>/action/` | لغو یا تغییر نوبت |
| GET | `/staff/` | پنل کارکنان |
| GET | `/reports/appointments.csv` | گزارش CSV با مجوز |

## License

No open-source license has been assigned. All rights are reserved unless a license is added.
