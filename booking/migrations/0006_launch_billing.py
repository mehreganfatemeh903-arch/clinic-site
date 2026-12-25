import uuid
from django.conf import settings
from django.db import migrations, models
import django.core.validators
import django.db.models.deletion
import django.utils.timezone


def make_invoice_number():
    return "ARM-" + django.utils.timezone.now().strftime("%Y%m") + "-" + uuid.uuid4().hex[:8].upper()


class Migration(migrations.Migration):
    dependencies = [
        ("booking", "0005_audit_operations_and_payment_label"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name="LaunchInvoice",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("invoice_number", models.CharField(default=make_invoice_number, editable=False, max_length=32, unique=True)),
                ("public_token", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ("customer_name", models.CharField(max_length=150)),
                ("customer_phone", models.CharField(blank=True, max_length=11, validators=[django.core.validators.RegexValidator(r"^09[0-9]{9}$")])),
                ("customer_email", models.EmailField(blank=True, max_length=254)),
                ("domain_name", models.CharField(blank=True, max_length=253)),
                ("domain_amount", models.PositiveBigIntegerField(default=0, help_text="هزینه ثبت/تمدید دامنه، به ریال")),
                ("hosting_amount", models.PositiveBigIntegerField(default=0, help_text="هزینه هاست، به ریال")),
                ("ssl_amount", models.PositiveBigIntegerField(default=0, help_text="هزینه SSL و امنیت، به ریال")),
                ("setup_amount", models.PositiveBigIntegerField(default=0, help_text="هزینه نصب و راه‌اندازی، به ریال")),
                ("support_amount", models.PositiveBigIntegerField(default=0, help_text="هزینه خدمات/پشتیبانی توافق‌شده، به ریال")),
                ("other_amount", models.PositiveBigIntegerField(default=0, help_text="سایر هزینه‌های توافق‌شده، به ریال")),
                ("description", models.TextField(blank=True)),
                ("status", models.CharField(choices=[("draft", "پیش‌نویس"), ("issued", "صادرشده / در انتظار پرداخت"), ("paid", "پرداخت‌شده"), ("cancelled", "باطل‌شده")], default="issued", max_length=12)),
                ("due_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("paid_at", models.DateTimeField(blank=True, null=True)),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="launch_invoices_created", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"], "permissions": [("manage_launch_invoices", "Can manage website launch invoices")]},
        ),
        migrations.CreateModel(
            name="LaunchPayment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("authority", models.CharField(blank=True, max_length=64, null=True, unique=True)),
                ("amount", models.PositiveBigIntegerField(help_text="مبلغ ارسالی به درگاه، به ریال")),
                ("status", models.CharField(choices=[("pending", "در انتظار تأیید درگاه"), ("paid", "موفق"), ("failed", "ناموفق")], default="pending", max_length=10)),
                ("ref_id", models.CharField(blank=True, max_length=80)),
                ("gateway_code", models.IntegerField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("verified_at", models.DateTimeField(blank=True, null=True)),
                ("invoice", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="payments", to="booking.launchinvoice")),
            ],
            options={"ordering": ["-created_at"]},
        ),
    ]
