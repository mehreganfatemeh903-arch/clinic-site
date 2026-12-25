import uuid
from datetime import timedelta
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from .models import Appointment, Doctor, Payment


class PatientProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="patient_profile")
    phone = models.CharField(max_length=11, unique=True)
    national_id = models.CharField(max_length=10, blank=True)
    birth_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user.get_full_name() or self.user.get_username()} ({self.phone})"


class ClinicVisit(models.Model):
    STATUS = [("scheduled", "برنامه‌ریزی‌شده"), ("waiting", "در صف انتظار"), ("in_progress", "در حال ویزیت"), ("completed", "پایان‌یافته"), ("cancelled", "لغوشده")]
    appointment = models.OneToOneField(Appointment, on_delete=models.PROTECT, related_name="clinic_visit")
    status = models.CharField(max_length=16, choices=STATUS, default="scheduled")
    checked_in_at = models.DateTimeField(null=True, blank=True)
    queue_number = models.PositiveIntegerField(null=True, blank=True)
    referred_to = models.ForeignKey(Doctor, null=True, blank=True, on_delete=models.PROTECT, related_name="referred_visits")
    reception_note = models.CharField(max_length=500, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["checked_in_at", "queue_number"]
        permissions = [("manage_clinic_queue", "Can check in patients and manage the clinic queue")]

    def check_in(self):
        if self.appointment.cancelled:
            raise ValueError("نوبت لغوشده قابل پذیرش نیست.")
        if self.status == "completed":
            raise ValueError("ویزیت پایان‌یافته قابل پذیرش مجدد نیست.")
        if not self.checked_in_at:
            self.checked_in_at = timezone.now()
            day_start = timezone.localtime(self.checked_in_at).replace(hour=0, minute=0, second=0, microsecond=0)
            day_end = day_start + timedelta(days=1)
            last = ClinicVisit.objects.filter(checked_in_at__gte=day_start, checked_in_at__lt=day_end).exclude(queue_number__isnull=True).order_by("-queue_number").first()
            self.queue_number = (last.queue_number if last else 0) + 1
        self.status = "waiting"
        self.save(update_fields=["checked_in_at", "queue_number", "status", "updated_at"])


class VisitNote(models.Model):
    appointment = models.ForeignKey(Appointment, on_delete=models.PROTECT, related_name="clinical_notes")
    doctor = models.ForeignKey(Doctor, on_delete=models.PROTECT, related_name="clinical_notes")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="authored_clinical_notes")
    diagnosis = models.CharField(max_length=500, blank=True)
    note = models.TextField()
    prescription = models.TextField(blank=True)
    is_final = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        permissions = [("view_clinical_record", "Can view clinical records")]


class PatientInvoice(models.Model):
    STATUS = [("draft", "پیش‌نویس"), ("issued", "صادرشده"), ("part_paid", "دارای مانده"), ("paid", "تسویه‌شده"), ("void", "باطل‌شده")]
    number = models.CharField(max_length=32, unique=True, editable=False)
    appointment = models.ForeignKey(Appointment, on_delete=models.PROTECT, related_name="invoices")
    subtotal = models.PositiveBigIntegerField(default=0)
    discount = models.PositiveBigIntegerField(default=0)
    total = models.PositiveBigIntegerField(default=0)
    status = models.CharField(max_length=12, choices=STATUS, default="draft")
    description = models.CharField(max_length=500, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    issued_at = models.DateTimeField(null=True, blank=True)

    def save(self, *args, **kwargs):
        if not self.number:
            self.number = f"PAT-{timezone.now():%Y%m%d}-{uuid.uuid4().hex[:8].upper()}"
        self.total = max(0, self.subtotal - self.discount)
        super().save(*args, **kwargs)

    @property
    def balance(self):
        paid = self.appointment.payments.filter(status="paid").aggregate(value=models.Sum("amount"))["value"] or 0
        return max(0, self.total - paid)


class RefundRecord(models.Model):
    STATUS = [("requested", "درخواست‌شده"), ("approved", "تأییدشده"), ("rejected", "ردشده"), ("refunded", "مستردشده")]
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="refund_records")
    amount = models.PositiveBigIntegerField(validators=[MinValueValidator(1)])
    reason = models.TextField()
    status = models.CharField(max_length=12, choices=STATUS, default="requested")
    processed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    processor_note = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class NotificationOutbox(models.Model):
    CHANNEL = [("email", "ایمیل"), ("sms", "پیامک")]
    STATUS = [("pending", "در صف"), ("sent", "ارسال‌شده"), ("failed", "ناموفق")]
    channel = models.CharField(max_length=8, choices=CHANNEL)
    recipient = models.CharField(max_length=254)
    subject = models.CharField(max_length=200, blank=True)
    body = models.TextField()
    status = models.CharField(max_length=8, choices=STATUS, default="pending")
    attempts = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=5)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    last_error = models.CharField(max_length=1000, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["next_attempt_at", "created_at"]
        indexes = [models.Index(fields=["status", "next_attempt_at"], name="notif_due_idx")]
