from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("booking", "0020_patient_profile_unique_email"),
    ]

    operations = [
        migrations.AlterField(
            model_name="auditevent",
            name="action",
            field=models.CharField(
                max_length=32,
                choices=[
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
                    ("schedule_created", "Weekly schedule created"),
                    ("schedule_activated", "Weekly schedule activated"),
                    ("schedule_deactivated", "Weekly schedule deactivated"),
                    ("timeoff_created", "Doctor time off created"),
                    ("timeoff_cancelled", "Doctor time off cancelled"),
                ],
            ),
        ),
    ]