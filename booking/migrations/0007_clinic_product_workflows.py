import uuid
from django.conf import settings
from django.db import migrations, models
import django.core.validators
import django.db.models.deletion
import django.utils.timezone


class Migration(migrations.Migration):
    dependencies = [
        ("booking", "0006_launch_billing"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(name="PatientProfile", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("phone", models.CharField(max_length=11, unique=True)),
            ("national_id", models.CharField(blank=True, max_length=10)),
            ("birth_date", models.DateField(blank=True, null=True)),
            ("created_at", models.DateTimeField(auto_now_add=True)),
            ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="patient_profile", to=settings.AUTH_USER_MODEL)),
        ]),
        migrations.CreateModel(name="ClinicVisit", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("status", models.CharField(choices=[("scheduled", "برنامه‌ریزی‌شده"), ("waiting", "در صف انتظار"), ("in_progress", "در حال ویزیت"), ("completed", "پایان‌یافته"), ("cancelled", "لغوشده")], default="scheduled", max_length=16)),
            ("checked_in_at", models.DateTimeField(blank=True, null=True)),
            ("queue_number", models.PositiveIntegerField(blank=True, null=True)),
            ("reception_note", models.CharField(blank=True, max_length=500)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("appointment", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="clinic_visit", to="booking.appointment")),
            ("referred_to", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="referred_visits", to="booking.doctor")),
        ], options={"ordering": ["checked_in_at", "queue_number"], "permissions": [("manage_clinic_queue", "Can check in patients and manage the clinic queue")]}),
        migrations.CreateModel(name="VisitNote", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("diagnosis", models.CharField(blank=True, max_length=500)),
            ("note", models.TextField()),
            ("prescription", models.TextField(blank=True)),
            ("is_final", models.BooleanField(default=False)),
            ("created_at", models.DateTimeField(auto_now_add=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("appointment", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="clinical_notes", to="booking.appointment")),
            ("author", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="authored_clinical_notes", to=settings.AUTH_USER_MODEL)),
            ("doctor", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="clinical_notes", to="booking.doctor")),
        ], options={"ordering": ["-created_at"], "permissions": [("view_clinical_record", "Can view clinical records")]}),
        migrations.CreateModel(name="PatientInvoice", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("number", models.CharField(editable=False, max_length=32, unique=True)),
            ("subtotal", models.PositiveBigIntegerField(default=0)),
            ("discount", models.PositiveBigIntegerField(default=0)),
            ("total", models.PositiveBigIntegerField(default=0)),
            ("status", models.CharField(choices=[("draft", "پیش‌نویس"), ("issued", "صادرشده"), ("part_paid", "دارای مانده"), ("paid", "تسویه‌شده"), ("void", "باطل‌شده")], default="draft", max_length=12)),
            ("description", models.CharField(blank=True, max_length=500)),
            ("created_at", models.DateTimeField(auto_now_add=True)),
            ("issued_at", models.DateTimeField(blank=True, null=True)),
            ("appointment", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="invoices", to="booking.appointment")),
            ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL)),
        ]),
        migrations.CreateModel(name="RefundRecord", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("amount", models.PositiveBigIntegerField(validators=[django.core.validators.MinValueValidator(1)])),
            ("reason", models.TextField()),
            ("status", models.CharField(choices=[("requested", "درخواست‌شده"), ("approved", "تأییدشده"), ("rejected", "ردشده"), ("refunded", "مستردشده")], default="requested", max_length=12)),
            ("processor_note", models.CharField(blank=True, max_length=500)),
            ("created_at", models.DateTimeField(auto_now_add=True)),
            ("processed_at", models.DateTimeField(blank=True, null=True)),
            ("payment", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="refund_records", to="booking.payment")),
            ("processed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL)),
        ], options={"ordering": ["-created_at"]}),
        migrations.CreateModel(name="NotificationOutbox", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("channel", models.CharField(choices=[("email", "ایمیل"), ("sms", "پیامک")], max_length=8)),
            ("recipient", models.CharField(max_length=254)),
            ("subject", models.CharField(blank=True, max_length=200)),
            ("body", models.TextField()),
            ("status", models.CharField(choices=[("pending", "در صف"), ("sent", "ارسال‌شده"), ("failed", "ناموفق")], default="pending", max_length=8)),
            ("attempts", models.PositiveSmallIntegerField(default=0)),
            ("max_attempts", models.PositiveSmallIntegerField(default=5)),
            ("next_attempt_at", models.DateTimeField(default=django.utils.timezone.now)),
            ("last_error", models.CharField(blank=True, max_length=1000)),
            ("sent_at", models.DateTimeField(blank=True, null=True)),
            ("created_at", models.DateTimeField(auto_now_add=True)),
        ], options={"ordering": ["next_attempt_at", "created_at"], "indexes": [models.Index(fields=["status", "next_attempt_at"], name="notif_due_idx")]}),
    ]
