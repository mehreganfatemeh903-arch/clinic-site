from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.core.management.base import BaseCommand

from booking.models import Doctor, Slot

DOCTORS = [("\u062f\u06a9\u062a\u0631 \u0646\u0645\u0648\u0646\u0647 \u06cc\u06a9", "\u0642\u0644\u0628 \u0648 \u0639\u0631\u0648\u0642"), ("\u062f\u06a9\u062a\u0631 \u0646\u0645\u0648\u0646\u0647 \u062f\u0648", "\u067e\u0648\u0633\u062a \u0648 \u0645\u0648"), ("\u062f\u06a9\u062a\u0631 \u0646\u0645\u0648\u0646\u0647 \u0633\u0647", "\u062f\u0627\u062e\u0644\u06cc")]
TIMES = [time(9, 0), time(9, 30), time(10, 0), time(10, 30), time(11, 0), time(16, 0), time(16, 30), time(17, 0)]


class Command(BaseCommand):
    help = "Create demo doctors and 14 days of slots (safe to run again)"

    def handle(self, *args, **options):
        tz = ZoneInfo("Asia/Tehran")
        today = datetime.now(tz).date()
        created = 0
        for name, specialty in DOCTORS:
            doctor, _ = Doctor.objects.get_or_create(name=name, defaults={"specialty": specialty})
            for offset in range(1, 15):
                day = today + timedelta(days=offset)
                if day.weekday() == 4:
                    continue
                for t in TIMES:
                    _, new = Slot.objects.get_or_create(doctor=doctor, start=datetime.combine(day, t, tzinfo=tz))
                    created += new
        self.stdout.write(f"slots created: {created}")