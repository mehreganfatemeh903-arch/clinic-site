from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("booking", "0004_doctor_user_link"),
    ]

    operations = [
        migrations.AlterField(
            model_name="auditevent",
            name="action",
            field=models.CharField(
                choices=[
                    ("booking_created", "Booking created"),
                    ("booking_cancelled", "Booking cancelled"),
                    ("booking_rescheduled", "Booking rescheduled"),
                    ("payment_paid", "Payment paid"),
                    ("payment_failed", "Payment failed"),
                    ("slot_generated", "Slot generated"),
                    ("doctor_status_changed", "Doctor status changed"),
                    ("schedule_created", "Weekly schedule created"),
                    ("schedule_activated", "Weekly schedule activated"),
                    ("schedule_deactivated", "Weekly schedule deactivated"),
                    ("timeoff_created", "Doctor time off created"),
                    ("timeoff_cancelled", "Doctor time off cancelled"),
                ],
                max_length=32,
            ),
        ),
        migrations.AlterField(
            model_name="payment",
            name="status",
            field=models.CharField(
                choices=[
                    ("pending", "در انتظار پرداخت"),
                    ("paid", "پرداخت تأییدشده"),
                    ("failed", "ناموفق"),
                ],
                default="pending",
                max_length=10,
            ),
        ),
    ]
