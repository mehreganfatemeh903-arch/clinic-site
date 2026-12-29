import django.db.models.deletion
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("booking", "0002_payment")]

    operations = [
        migrations.AddField(
            model_name="appointment",
            name="manage_token",
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
        ),
        migrations.CreateModel(
            name="DoctorSchedule",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("weekday", models.PositiveSmallIntegerField()),
                ("start_time", models.TimeField()),
                ("end_time", models.TimeField()),
                ("slot_minutes", models.PositiveSmallIntegerField(default=30)),
                ("is_active", models.BooleanField(default=True)),
                ("doctor", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="schedules", to="booking.doctor")),
            ],
            options={"ordering": ["doctor_id", "weekday", "start_time"]},
        ),
        migrations.AddConstraint(model_name="doctorschedule", constraint=models.CheckConstraint(condition=models.Q(("weekday__gte", 0), ("weekday__lte", 6)), name="schedule_weekday_range")),
        migrations.AddConstraint(model_name="doctorschedule", constraint=models.CheckConstraint(condition=models.Q(("end_time__gt", models.F("start_time"))), name="schedule_end_after_start")),
        migrations.AddConstraint(model_name="doctorschedule", constraint=models.CheckConstraint(condition=models.Q(("slot_minutes__gte", 5), ("slot_minutes__lte", 240)), name="schedule_slot_duration_range")),
        migrations.AddConstraint(model_name="doctorschedule", constraint=models.UniqueConstraint(fields=("doctor", "weekday", "start_time"), name="unique_doctor_weekly_schedule")),
        migrations.CreateModel(
            name="DoctorTimeOff",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("start", models.DateTimeField()),
                ("end", models.DateTimeField()),
                ("reason", models.CharField(blank=True, max_length=200)),
                ("doctor", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="time_off", to="booking.doctor")),
            ],
            options={"ordering": ["start"]},
        ),
        migrations.AddConstraint(model_name="doctortimeoff", constraint=models.CheckConstraint(condition=models.Q(("end__gt", models.F("start"))), name="timeoff_end_after_start")),
        migrations.CreateModel(
            name="AuditEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("action", models.CharField(choices=[("booking_created", "Booking created"), ("booking_cancelled", "Booking cancelled"), ("booking_rescheduled", "Booking rescheduled"), ("payment_paid", "Payment paid"), ("payment_failed", "Payment failed"), ("slot_generated", "Slot generated")], max_length=32)),
                ("actor_label", models.CharField(blank=True, max_length=100)),
                ("details", models.JSONField(blank=True, default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("appointment", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="audit_events", to="booking.appointment")),
                ("payment", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="audit_events", to="booking.payment")),
            ],
            options={"ordering": ["-created_at"]},
        ),
    ]
