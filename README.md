
# Clinic Appointment Booking System
# سامانه رزرو آنلاین نوبت کلینیک

A Persian, RTL clinic appointment booking application built with Django. Patients can browse doctors, explore available appointment slots, select a visit type, and book appointments through a simple multi-step interface.

یک سامانه رزرو آنلاین نوبت کلینیک با رابط کاربری فارسی و راست‌چین، توسعه‌یافته با Django. کاربران می‌توانند پزشکان را مشاهده کنند، زمان‌های خالی را بررسی کنند، نوع ویزیت را انتخاب کنند و نوبت خود را ثبت کنند.

## Features | امکانات

- Persian RTL user interface
- Doctor listing and specialty filtering
- Available appointment slots for the next 14 days
- Four-step appointment booking process
- In-person, video, and text consultation options
- Suggested nearest available appointment
- Booking summary and confirmation
- Persian and Arabic phone digit normalization
- Server-side input validation
- CSRF-protected booking endpoint
- Database-level prevention of duplicate active bookings
- Django admin management for doctors, slots, and appointments
- Demo data generation command

## Tech Stack | فناوری‌ها

- Python
- Django
- SQLite (development database)
- HTML5
- CSS3
- JavaScript

## Project Structure | ساختار پروژه

```text
clinic-site/
├── booking/
│   ├── management/
│   │   └── commands/
│   │       └── seed_demo.py
│   ├── migrations/
│   ├── static/booking/
│   ├── templates/booking/
│   ├── admin.py
│   ├── models.py
│   ├── tests.py
│   └── views.py
├── config/
│   ├── settings.py
│   └── urls.py
├── .env.example
├── .gitignore
├── manage.py
└── requirements.txt
```

## Installation & Setup | نصب و راه‌اندازی

### 1. Clone the repository

```bash
git clone https://github.com/mehreganfatemeh903-arch/clinic-site.git
cd clinic-site
```

### 2. Create a virtual environment

Windows PowerShell:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

Linux / macOS:

```bash
python -m venv venv
source venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Copy `.env.example` to `.env` and configure the required variables in your environment.

Note: Django does not automatically load `.env` files without an additional package.

Generate a secure Django secret key:

```bash
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Configure:

- `DJANGO_SECRET_KEY`
- `DJANGO_DEBUG`
- `DJANGO_ALLOWED_HOSTS`

For production, keep `DJANGO_DEBUG=False` and use a strong secret key.

### 5. Apply database migrations

```bash
python manage.py migrate
```

### 6. Generate demo data (optional)

```bash
python manage.py seed_demo
```

This command creates fictional sample doctors and appointment slots for demonstration purposes.

### 7. Create an administrator

```bash
python manage.py createsuperuser
```

### 8. Start the development server

```bash
python manage.py runserver
```

Open the application:

http://127.0.0.1:8000/

Admin panel:

http://127.0.0.1:8000/admin/

## API Endpoints | مسیرهای API

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/doctors/` | List active doctors |
| GET | `/api/slots/?doctor=ID` | Retrieve available slots |
| POST | `/api/book/` | Create an appointment booking |

### Example booking request

```json
{
  "slot": 1,
  "name": "Sample Patient",
  "phone": "09120000000",
  "visit": "video"
}
```

Supported visit types:

- `inperson`
- `video`
- `text`

The booking endpoint requires a valid CSRF token.

## Testing | تست‌ها

Run the Django test suite:

```bash
python manage.py test
```

Booking tests cover:

- Duplicate booking prevention
- Reusing a slot after cancellation
- Phone number validation
- Rejection of past appointment slots

## Security | امنیت

- Sensitive environment files must never be committed.
- Database files and private patient data must remain excluded from version control.
- Use a secure `DJANGO_SECRET_KEY`.
- Disable debug mode in production.
- Configure allowed hosts correctly.
- Use HTTPS and a production-ready database before real-world deployment.

## Project Status | وضعیت پروژه

This repository is a demonstration and portfolio project. It is not a certified medical system or a production-ready patient record platform.

این پروژه در حال حاضر یک نمونه نرم‌افزاری و پروژه پورتفولیو است و به‌تنهایی یک سامانه پزشکی تأییدشده یا پرونده الکترونیک سلامت محسوب نمی‌شود.

## Language | زبان

The current application interface is Persian (RTL).

این README به دو زبان فارسی و انگلیسی نوشته شده است؛ رابط فعلی خود برنامه فارسی است.

## License

No open-source license has been assigned to this repository. All rights are reserved unless a license is added.
