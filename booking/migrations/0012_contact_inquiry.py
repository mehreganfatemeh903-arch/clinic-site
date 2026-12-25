from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("booking", "0011_clinic_workflow_audit_events")]

    operations = [
        migrations.CreateModel(
            name="ContactInquiry",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("full_name", models.CharField(max_length=100)),
                ("email", models.EmailField(blank=True, max_length=254)),
                ("phone", models.CharField(blank=True, max_length=11)),
                ("message", models.TextField(max_length=2000)),
                ("consent_at", models.DateTimeField()),
                ("status", models.CharField(choices=[("new", "جدید"), ("handled", "پیگیری‌شده")], default="new", max_length=12)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.AddConstraint(
            model_name="contactinquiry",
            constraint=models.CheckConstraint(
                condition=~models.Q(("email", "")) | ~models.Q(("phone", "")),
                name="contact_has_email_or_phone",
            ),
        ),
    ]
