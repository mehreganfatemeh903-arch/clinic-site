from datetime import datetime, timedelta
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from booking.models import Doctor, DoctorSchedule, DoctorTimeOff, Slot, AuditEvent


class Command(BaseCommand):
    help = "Generate future appointment slots from weekly doctor schedules."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=30)

    def handle(self, *args, **options):
        days = options["days"]
        if days < 1 or days > 180:
            raise CommandError("--days must be between 1 and 180")
        start_day = timezone.localdate()
        created = 0
        with transaction.atomic():
            for schedule in DoctorSchedule.objects.filter(is_active=True, doctor__is_active=True).select_related("doctor"):
                for offset in range(days + 1):
                    day = start_day + timedelta(days=offset)
                    if day.weekday() != schedule.weekday:
                        continue
                    start_dt = timezone.make_aware(datetime.combine(day, schedule.start_time))
                    end_dt = timezone.make_aware(datetime.combine(day, schedule.end_time))
                    cursor = start_dt
                    while cursor + timedelta(minutes=schedule.slot_minutes) <= end_dt:
                        slot_end = cursor + timedelta(minutes=schedule.slot_minutes)
                        if cursor > timezone.now() and not DoctorTimeOff.objects.filter(
                            doctor=schedule.doctor, start__lt=slot_end, end__gt=cursor
                        ).exists():
                            slot, was_created = Slot.objects.get_or_create(doctor=schedule.doctor, start=cursor)
                            if was_created:
                                created += 1
                                AuditEvent.objects.create(action="slot_generated", details={"slot_id": slot.id, "doctor_id": schedule.doctor_id})
                        cursor = slot_end
        self.stdout.write(self.style.SUCCESS(f"Created {created} slots. Existing slots and appointments were preserved."))
