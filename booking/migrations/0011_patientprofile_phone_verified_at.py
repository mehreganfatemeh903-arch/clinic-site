from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("booking", "0010_appointment_privacy_consent")]

    operations = [
        migrations.AddField(
            model_name="patientprofile",
            name="phone_verified_at",
            field=models.DateTimeField(
                blank=True,
                help_text="زمان احراز هویت شماره تماس توسط مدیریت؛ تا پیش از آن دسترسی بیمار به سوابق مسدود است.",
                null=True,
            ),
        ),
    ]
