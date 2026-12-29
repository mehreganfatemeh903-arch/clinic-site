from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("booking", "0018_patient_account_created_audit"),
    ]

    operations = [
        migrations.AddField(
            model_name="appointment",
            name="email",
            field=models.EmailField(blank=True, max_length=254),
        ),
        migrations.AddField(
            model_name="appointment",
            name="email_notifications_consent",
            field=models.BooleanField(default=False),
        ),
    ]
