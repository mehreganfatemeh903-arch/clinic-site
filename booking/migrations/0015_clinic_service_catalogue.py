# Generated for the clinic-managed public services catalogue.
from django.core.validators import MinValueValidator
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("booking", "0014_invoice_payment_ledger"),
    ]

    operations = [
        migrations.CreateModel(
            name="ClinicService",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=120)),
                ("slug", models.SlugField(max_length=140, unique=True)),
                ("short_description", models.CharField(max_length=280)),
                ("description", models.TextField(blank=True)),
                ("duration_minutes", models.PositiveSmallIntegerField(blank=True, null=True, validators=[MinValueValidator(5)])),
                ("price_amount", models.PositiveBigIntegerField(blank=True, null=True)),
                ("price_note", models.CharField(blank=True, max_length=180)),
                ("is_active", models.BooleanField(default=True)),
                ("is_published", models.BooleanField(default=False)),
                ("sort_order", models.PositiveSmallIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("doctors", models.ManyToManyField(blank=True, related_name="clinic_services", to="booking.doctor")),
            ],
            options={
                "verbose_name": "خدمت مرکز",
                "verbose_name_plural": "خدمات مرکز",
                "ordering": ["sort_order", "name"],
            },
        ),
    ]
