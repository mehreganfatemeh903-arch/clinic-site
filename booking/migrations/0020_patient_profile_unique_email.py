from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("booking", "0019_appointment_email_notifications"),
    ]

    operations = [
        migrations.AddField(
            model_name="patientprofile",
            name="email",
            field=models.EmailField(blank=True, max_length=254, null=True, unique=True),
        ),
    ]
