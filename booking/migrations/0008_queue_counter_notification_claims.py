from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("booking", "0007_clinic_product_workflows")]

    operations = [
        migrations.CreateModel(
            name="DailyQueueCounter",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("day", models.DateField(unique=True)),
                ("last_number", models.PositiveIntegerField(default=0)),
            ],
        ),
        migrations.AddField(
            model_name="notificationoutbox",
            name="processing_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name="notificationoutbox",
            name="status",
            field=models.CharField(choices=[("pending", "در صف"), ("processing", "در حال ارسال"), ("sent", "ارسال‌شده"), ("failed", "ناموفق")], default="pending", max_length=12),
        ),
    ]
