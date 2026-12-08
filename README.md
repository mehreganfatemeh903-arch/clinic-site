
# Clinic Appointment Booking System
# ط³ط§ظ…ط§ظ†ظ‡ ط±ط²ط±ظˆ ط¢ظ†ظ„ط§غŒظ† ظ†ظˆط¨طھ ع©ظ„غŒظ†غŒع©

A Persian, RTL clinic appointment booking application built with Django. Patients can browse doctors, explore available appointment slots, select a visit type, and book appointments through a simple multi-step interface.

غŒع© ط³ط§ظ…ط§ظ†ظ‡ ط±ط²ط±ظˆ ط¢ظ†ظ„ط§غŒظ† ظ†ظˆط¨طھ ع©ظ„غŒظ†غŒع© ط¨ط§ ط±ط§ط¨ط· ع©ط§ط±ط¨ط±غŒ ظپط§ط±ط³غŒ ظˆ ط±ط§ط³طھâ€Œع†غŒظ†طŒ طھظˆط³ط¹ظ‡â€ŒغŒط§ظپطھظ‡ ط¨ط§ Django. ع©ط§ط±ط¨ط±ط§ظ† ظ…غŒâ€Œطھظˆط§ظ†ظ†ط¯ ظ¾ط²ط´ع©ط§ظ† ط±ط§ ظ…ط´ط§ظ‡ط¯ظ‡ ع©ظ†ظ†ط¯طŒ ط²ظ…ط§ظ†â€Œظ‡ط§غŒ ط®ط§ظ„غŒ ط±ط§ ط¨ط±ط±ط³غŒ ع©ظ†ظ†ط¯طŒ ظ†ظˆط¹ ظˆغŒط²غŒطھ ط±ط§ ط§ظ†طھط®ط§ط¨ ع©ظ†ظ†ط¯ ظˆ ظ†ظˆط¨طھ ط®ظˆط¯ ط±ط§ ط«ط¨طھ ع©ظ†ظ†ط¯.

## Features | ط§ظ…ع©ط§ظ†ط§طھ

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

## Tech Stack | ظپظ†ط§ظˆط±غŒâ€Œظ‡ط§

- Python
- Django
- SQLite (development database)
- HTML5
- CSS3
- JavaScript

## Project Structure | ط³ط§ط®طھط§ط± ظ¾ط±ظˆعکظ‡

```text
clinic-site/
â”œâ”€â”€ booking/
â”‚   â”œâ”€â”€ management/
â”‚   â”‚   â””â”€â”€ commands/
â”‚   â”‚       â””â”€â”€ seed_demo.py
â”‚   â”œâ”€â”€ migrations/
â”‚   â”œâ”€â”€ static/booking/
â”‚   â”œâ”€â”€ templates/booking/
â”‚   â”œâ”€â”€ admin.py
â”‚   â”œâ”€â”€ models.py
â”‚   â”œâ”€â”€ tests.py
â”‚   â””â”€â”€ views.py
â”œâ”€â”€ config/
â”‚   â”œâ”€â”€ settings.py
â”‚   â””â”€â”€ urls.py
â”œâ”€â”€ .env.example
â”œâ”€â”€ .gitignore
â”œâ”€â”€ manage.py
â””â”€â”€ requirements.txt
```

## Installation & Setup | ظ†طµط¨ ظˆ ط±ط§ظ‡â€Œط§ظ†ط¯ط§ط²غŒ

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

## API Endpoints | ظ…ط³غŒط±ظ‡ط§غŒ API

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

## Testing | طھط³طھâ€Œظ‡ط§

Run the Django test suite:

```bash
python manage.py test
```

Booking tests cover:

- Duplicate booking prevention
- Reusing a slot after cancellation
- Phone number validation
- Rejection of past appointment slots

## Security | ط§ظ…ظ†غŒطھ

- Sensitive environment files must never be committed.
- Database files and private patient data must remain excluded from version control.
- Use a secure `DJANGO_SECRET_KEY`.
- Disable debug mode in production.
- Configure allowed hosts correctly.
- Use HTTPS and a production-ready database before real-world deployment.

## Project Status | ظˆط¶ط¹غŒطھ ظ¾ط±ظˆعکظ‡

This repository is a demonstration and portfolio project. It is not a certified medical system or a production-ready patient record platform.

ط§غŒظ† ظ¾ط±ظˆعکظ‡ ط¯ط± ط­ط§ظ„ ط­ط§ط¶ط± غŒع© ظ†ظ…ظˆظ†ظ‡ ظ†ط±ظ…â€Œط§ظپط²ط§ط±غŒ ظˆ ظ¾ط±ظˆعکظ‡ ظ¾ظˆط±طھظپظˆظ„غŒظˆ ط§ط³طھ ظˆ ط¨ظ‡â€Œطھظ†ظ‡ط§غŒغŒ غŒع© ط³ط§ظ…ط§ظ†ظ‡ ظ¾ط²ط´ع©غŒ طھط£غŒغŒط¯ط´ط¯ظ‡ غŒط§ ظ¾ط±ظˆظ†ط¯ظ‡ ط§ظ„ع©طھط±ظˆظ†غŒع© ط³ظ„ط§ظ…طھ ظ…ط­ط³ظˆط¨ ظ†ظ…غŒâ€Œط´ظˆط¯.

## Language | ط²ط¨ط§ظ†

The current application interface is Persian (RTL).

ط§غŒظ† README ط¨ظ‡ ط¯ظˆ ط²ط¨ط§ظ† ظپط§ط±ط³غŒ ظˆ ط§ظ†ع¯ظ„غŒط³غŒ ظ†ظˆط´طھظ‡ ط´ط¯ظ‡ ط§ط³طھط› ط±ط§ط¨ط· ظپط¹ظ„غŒ ط®ظˆط¯ ط¨ط±ظ†ط§ظ…ظ‡ ظپط§ط±ط³غŒ ط§ط³طھ.

## License

No open-source license has been assigned to this repository. All rights are reserved unless a license is added.

