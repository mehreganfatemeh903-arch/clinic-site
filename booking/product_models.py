import uuid
from datetime import timedelta
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models, transaction
from django.db.models import Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

from .models import Appointment, Doctor, Payment


class PatientProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="patient_profile")
    phone = models.CharField(max_length=11, unique=True)
    # Patient-account email is separately unique at the database layer so concurrent
    # registrations cannot bypass the form-level duplicate check.
    email = models.EmailField(max_length=254, unique=True, null=True, blank=True)
    phone_verified_at = models.DateTimeField(null=True, blank=True, help_text="زمان احراز هویت شماره تماس توسط مدیریت؛ تا پیش از آن دسترسی بیمار به سوابق مسدود است.")
    national_id = models.CharField(max_length=10, blank=True)
    birth_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if self.pk:
            previous_phone = type(self).objects.filter(pk=self.pk).values_list("phone", flat=True).first()
            if previous_phone is not None and previous_phone != self.phone:
                self.phone_verified_at = None
                update_fields = kwargs.get("update_fields")
                if update_fields is not None:
                    kwargs["update_fields"] = set(update_fields) | {"phone_verified_at"}
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.user.get_full_name() or self.user.get_username()} ({self.phone})"

 

class PatientPhoneVerificationCode(models.Model):
    profile = models.ForeignKey(
        PatientProfile, on_delete=models.CASCADE, related_name="verification_codes"
    )
    phone = models.CharField(max_length=11)
    code_hash = models.CharField(max_length=128)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    consumed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["profile", "consumed_at", "expires_at"],
                name="patient_otp_active_idx",
            )
        ]


class DailyQueueCounter(models.Model):
    day = models.DateField(unique=True)
    last_number = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f"صف {self.day}: {self.last_number}"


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
        if self.status in {"completed", "cancelled"}:
            raise ValueError("مراجعه پایان‌یافته یا لغوشده قابل پذیرش مجدد نیست.")
        if self.checked_in_at:
            return
        with transaction.atomic():
            if not self.checked_in_at:
                checked_in_at = timezone.now()
                counter, _ = DailyQueueCounter.objects.get_or_create(day=timezone.localdate(checked_in_at))
                counter = DailyQueueCounter.objects.select_for_update().get(pk=counter.pk)
                counter.last_number += 1
                counter.save(update_fields=["last_number"])
                self.checked_in_at = checked_in_at
                self.queue_number = counter.last_number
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
    def paid_amount(self):
        payments = self.payments.filter(status="paid").annotate(
            refunded=Coalesce(
                Sum("refund_records__amount", filter=Q(refund_records__status="refunded")),
                0,
            )
        )
        return sum(max(0, payment.amount - payment.refunded) for payment in payments)

    @property
    def balance(self):
        return max(0, self.total - self.paid_amount)

    def refresh_payment_status(self):
        """Synchronize the invoice state with its own verified payment allocations."""
        if self.status in {"draft", "void"}:
            return
        if self.paid_amount >= self.total:
            next_status = "paid"
        elif self.paid_amount > 0:
            next_status = "part_paid"
        else:
            next_status = "issued"
        if self.status != next_status:
            self.status = next_status
            self.save(update_fields=["status"])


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
    STATUS = [("pending", "در صف"), ("processing", "در حال ارسال"), ("sent", "ارسال‌شده"), ("failed", "ناموفق")]
    channel = models.CharField(max_length=8, choices=CHANNEL)
    recipient = models.CharField(max_length=254)
    subject = models.CharField(max_length=200, blank=True)
    body = models.TextField()
    status = models.CharField(max_length=12, choices=STATUS, default="pending")
    processing_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=5)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    last_error = models.CharField(max_length=1000, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["next_attempt_at", "created_at"]
        indexes = [models.Index(fields=["status", "next_attempt_at"], name="notif_due_idx")]


class ContactInquiry(models.Model):
    STATUS = [("new", "جدید"), ("handled", "پیگیری‌شده")]
    full_name = models.CharField(max_length=100)
    email = models.EmailField(max_length=254, blank=True)
    phone = models.CharField(max_length=11, blank=True)
    message = models.TextField(max_length=2000)
    consent_at = models.DateTimeField()
    consent_policy_version = models.CharField(max_length=20, blank=True)
    status = models.CharField(max_length=12, choices=STATUS, default="new")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(email="") | ~Q(phone=""),
                name="contact_has_email_or_phone",
            ),
        ]

    def __str__(self):
        return f"{self.full_name} / {self.created_at:%Y-%m-%d %H:%M}"


class ClinicService(models.Model):
    """A clinic-managed public service catalogue entry; unpublished by default."""
    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140, unique=True)
    short_description = models.CharField(max_length=280)
    description = models.TextField(blank=True)
    duration_minutes = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(5)]
    )
    price_amount = models.PositiveBigIntegerField(null=True, blank=True)
    price_note = models.CharField(max_length=180, blank=True)
    doctors = models.ManyToManyField(
        Doctor, blank=True, related_name="clinic_services"
    )
    is_active = models.BooleanField(default=True)
    is_published = models.BooleanField(default=False)
    sort_order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "name"]
        verbose_name = "خدمت مرکز"
        verbose_name_plural = "خدمات مرکز"

    def __str__(self):
        return self.name


class AppointmentMessage(models.Model):
    """Private, appointment-scoped text consultation messages; no attachments."""
    appointment = models.ForeignKey(Appointment, on_delete=models.PROTECT, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="clinic_messages")
    body = models.CharField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]
        indexes = [models.Index(fields=["appointment", "created_at"], name="appt_msg_timeline_idx")]

    def __str__(self):
        return f"Appointment {self.appointment_id} message {self.pk}"
