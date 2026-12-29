from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("booking", "0021_auditevent_video_room_token_issued"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="AppointmentMessage",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("body", models.CharField(max_length=2000)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("appointment", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="messages", to="booking.appointment")),
                ("sender", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="clinic_messages", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["created_at", "pk"]},
        ),
        migrations.AddIndex(
            model_name="appointmentmessage",
            index=models.Index(fields=["appointment", "created_at"], name="appt_msg_timeline_idx"),
        ),
        migrations.AlterField(
            model_name="auditevent",
            name="action",
            field=models.CharField(max_length=32, choices=[
                ("booking_created", "Booking created"),
                ("booking_cancelled", "Booking cancelled"),
                ("booking_rescheduled", "Booking rescheduled"),
                ("payment_paid", "Payment paid"),
                ("payment_failed", "Payment failed"),
                ("slot_generated", "Slot generated"),
                ("doctor_status_changed", "Doctor status changed"),
                ("visit_checked_in", "Patient checked in"),
                ("visit_referred", "Patient referred"),
                ("visit_cancelled", "Visit cancelled"),
                ("patient_phone_verified", "Patient phone verified"),
                ("patient_account_created", "Patient account created"),
                ("clinical_note_created", "Clinical note created"),
                ("invoice_issued", "Patient invoice issued"),
                ("refund_requested", "Refund requested"),
                ("refund_approved", "Refund approved"),
                ("refund_rejected", "Refund rejected"),
                ("refund_completed", "Refund completed"),
                ("video_room_token_issued", "Video room token issued"),
                ("chat_message_sent", "Appointment chat message sent"),
                ("schedule_created", "Weekly schedule created"),
                ("schedule_activated", "Weekly schedule activated"),
                ("schedule_deactivated", "Weekly schedule deactivated"),
                ("timeoff_created", "Doctor time off created"),
                ("timeoff_cancelled", "Doctor time off cancelled"),
            ]),
        ),
    ]
