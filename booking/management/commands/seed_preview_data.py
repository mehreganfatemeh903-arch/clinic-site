import os

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from booking.models import Doctor, DoctorSchedule


DEMO_DOCTORS = (
    {
        "name": "دکتر نمونه عمومی",
        "specialty": "پزشکی عمومی",
    },
    {
        "name": "دکتر نمونه داخلی",
        "specialty": "بیماری‌های داخلی",
    },
)


class Command(BaseCommand):
    help = "Create clearly fictional clinic demo doctors and weekly schedules."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=30)

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Demo seeding is allowed only when DEBUG=True.")
        if os.environ.get("CLINIC_DEMO_MODE", "").strip().lower() not in {"1", "true", "yes", "on"}:
            raise CommandError("Set CLINIC_DEMO_MODE=1 explicitly in the isolated preview environment.")
        if not settings.PAYMENT_TEST_MODE:
            raise CommandError("Set PAYMENT_TEST_MODE=1 in the isolated preview environment.")
        if connection.vendor != "sqlite":
            raise CommandError("Demo seeding is restricted to the isolated SQLite preview database.")
        days = options["days"]
        if not 1 <= days <= 90:
            raise CommandError("--days must be between 1 and 90.")

        with transaction.atomic():
            for doctor_data in DEMO_DOCTORS:
                doctor, _ = Doctor.objects.get_or_create(
                    name=doctor_data["name"],
                    specialty=doctor_data["specialty"],
                    defaults={"is_active": True},
                )
                if not doctor.is_active:
                    doctor.is_active = True
                    doctor.save(update_fields=["is_active"])
                for weekday in range(5):
                    DoctorSchedule.objects.update_or_create(
                        doctor=doctor,
                        weekday=weekday,
                        start_time="09:00",
                        defaults={
                            "end_time": "13:00",
                            "slot_minutes": 30,
                            "is_active": True,
                        },
                    )

        call_command("generate_slots", days=days)
        self.stdout.write(self.style.SUCCESS(
            "Preview data is ready: 2 fictional doctors, weekday schedules, and future slots. "
            "No patient, appointment, or payment records were created."
        ))
