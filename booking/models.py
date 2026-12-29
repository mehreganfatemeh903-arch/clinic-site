from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import IntegrityError, models, transaction
from django.utils import timezone
import uuid


class Doctor(models.Model):
    name = models.CharField(max_length=100)
    specialty = models.CharField(max_length=100)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="clinic_doctor_profile")
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class Slot(models.Model):
    doctor = models.ForeignKey(Doctor, on_delete=models.CASCADE, related_name="slots")
    start = models.DateTimeField()

    class Meta:
        ordering = ["start"]
        constraints = [models.UniqueConstraint(fields=["doctor", "start"], name="unique_doctor_start")]

    def __str__(self):
        return f"{self.doctor} - {timezone.localtime(self.start):%Y-%m-%d %H:%M}"


class Appointment(models.Model):
    VISIT = [("inperson", "In person"), ("video", "Video"), ("text", "Text chat")]
    slot = models.ForeignKey(Slot, on_delete=models.PROTECT, related_name="appointments")
    patient_name = models.CharField(max_length=100)
    phone = models.CharField(max_length=11, validators=[RegexValidator(r"^09[0-9]{9}$")])
    email = models.EmailField(max_length=254, blank=True)
    email_notifications_consent = models.BooleanField(default=False)
    visit_type = models.CharField(max_length=10, choices=VISIT)
    cancelled = models.BooleanField(default=False)
    privacy_consent_at = models.DateTimeField(null=True, blank=True)
    privacy_policy_version = models.CharField(max_length=20, blank=True)
    manage_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["slot"], condition=models.Q(cancelled=False), name="one_active_per_slot")]

    def __str__(self):
        return f"{self.patient_name} / {self.slot}"


def validate_public_slot(slot, now=None):
    """Apply booking-window, weekly schedule, duration and time-off rules to every public booking path."""
    now = now or timezone.now()
    local_start = timezone.localtime(slot.start)
    weekly_rules_exist = DoctorSchedule.objects.filter(doctor_id=slot.doctor_id).exists()
    matching_rules = DoctorSchedule.objects.filter(
        doctor_id=slot.doctor_id,
        weekday=local_start.weekday(),
        start_time__lte=local_start.time(),
        end_time__gt=local_start.time(),
    ).order_by("start_time")
    active_rule = matching_rules.filter(is_active=True).first()
    duration_rule = matching_rules.first()

    # Legacy doctors without any weekly schedule retain their existing slot flow.
    # Once a doctor has configured a weekly schedule, only explicitly active days
    # and slots that fit completely inside an active interval may be booked.
    if active_rule:
        local_end = local_start + timedelta(minutes=active_rule.slot_minutes)
        elapsed_minutes = (
            (local_start.hour * 60 + local_start.minute)
            - (active_rule.start_time.hour * 60 + active_rule.start_time.minute)
        )
        aligned_to_slot_grid = (
            elapsed_minutes >= 0
            and elapsed_minutes % active_rule.slot_minutes == 0
            and local_start.second == 0
            and local_start.microsecond == 0
        )
        fits_schedule = (
            local_end.date() == local_start.date()
            and local_end.time() <= active_rule.end_time
            and aligned_to_slot_grid
        )
    else:
        fits_schedule = not weekly_rules_exist

    # Use the configured slot duration even when its schedule is inactive so
    # partial time-off overlaps cannot slip through. Legacy slots use 30 minutes.
    slot_minutes = duration_rule.slot_minutes if duration_rule else 30
    is_time_off = DoctorTimeOff.objects.filter(
        doctor_id=slot.doctor_id,
        start__lt=slot.start + timedelta(minutes=slot_minutes),
        end__gt=slot.start,
    ).exists()

    if (
        slot.start <= now
        or slot.start >= now + timedelta(days=14)
        or not slot.doctor.is_active
        or is_time_off
        or not fits_schedule
    ):
        raise ValidationError("This time cannot be booked.")


def book(slot, patient_name, phone, visit_type, email="", email_notifications_consent=False):
    try:
        with transaction.atomic():
            # Serialize booking against concurrent schedule/time-off changes for this doctor.
            Doctor.objects.select_for_update().get(pk=slot.doctor_id)
            locked_slot = Slot.objects.select_for_update().select_related("doctor").get(pk=slot.pk)
            validate_public_slot(locked_slot)
            item = Appointment(
                slot=locked_slot, patient_name=patient_name, phone=phone, visit_type=visit_type,
                email=email, email_notifications_consent=email_notifications_consent,
            )
            item.full_clean(validate_constraints=False)
            item.save()
    except IntegrityError:
        raise ValidationError("This time is already booked.")
    except Slot.DoesNotExist:
        raise ValidationError("This time is no longer available.")
    return item


# Local payment ledger. The test gateway never communicates with a bank.
class Payment(models.Model):
    MODE_CHOICES = [("deposit", "بیعانه"), ("full", "پرداخت کامل")]
    STATUS_CHOICES = [("pending", "در انتظار پرداخت"), ("paid", "پرداخت تأییدشده"), ("failed", "ناموفق")]
    appointment = models.ForeignKey(Appointment, on_delete=models.PROTECT, related_name="payments")
    # Explicit allocation prevents payments for one visit from settling another invoice.
    invoice = models.ForeignKey(
        "booking.PatientInvoice", null=True, blank=True,
        on_delete=models.PROTECT, related_name="payments",
    )
    reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    mode = models.CharField(max_length=10, choices=MODE_CHOICES)
    amount = models.PositiveBigIntegerField(help_text="مبلغ به ریال")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="pending")
    provider = models.CharField(max_length=16, default="manual")
    authority = models.CharField(max_length=64, unique=True, null=True, blank=True)
    gateway_ref = models.CharField(max_length=80, blank=True)
    gateway_code = models.IntegerField(null=True, blank=True)
    gateway_verified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.reference} - {self.get_status_display()}"


class DoctorSchedule(models.Model):
    """Recurring weekly availability. weekday: Monday=0 ... Sunday=6."""
    doctor = models.ForeignKey(Doctor, on_delete=models.CASCADE, related_name="schedules")
    weekday = models.PositiveSmallIntegerField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    slot_minutes = models.PositiveSmallIntegerField(default=30)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["doctor_id", "weekday", "start_time"]
        constraints = [
            models.CheckConstraint(condition=models.Q(weekday__gte=0, weekday__lte=6), name="schedule_weekday_range"),
            models.CheckConstraint(condition=models.Q(end_time__gt=models.F("start_time")), name="schedule_end_after_start"),
            models.CheckConstraint(condition=models.Q(slot_minutes__gte=5, slot_minutes__lte=240), name="schedule_slot_duration_range"),
            models.UniqueConstraint(fields=["doctor", "weekday", "start_time"], name="unique_doctor_weekly_schedule"),
        ]

    def clean(self):
        super().clean()
        if not self.is_active or not self.doctor_id or not self.start_time or not self.end_time:
            return
        conflicts = DoctorSchedule.objects.filter(
            doctor_id=self.doctor_id,
            weekday=self.weekday,
            is_active=True,
            start_time__lt=self.end_time,
            end_time__gt=self.start_time,
        )
        if self.pk:
            conflicts = conflicts.exclude(pk=self.pk)
        if conflicts.exists():
            raise ValidationError({
                "start_time": "برنامه فعال این پزشک با بازه دیگری هم‌پوشانی دارد."
            })

    def __str__(self):
        return f"{self.doctor} / {self.weekday} / {self.start_time}"


class DoctorTimeOff(models.Model):
    doctor = models.ForeignKey(Doctor, on_delete=models.CASCADE, related_name="time_off")
    start = models.DateTimeField()
    end = models.DateTimeField()
    reason = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["start"]
        constraints = [models.CheckConstraint(condition=models.Q(end__gt=models.F("start")), name="timeoff_end_after_start")]

    def __str__(self):
        return f"{self.doctor}: {self.start} - {self.end}"


class AuditEvent(models.Model):
    ACTIONS = [
        ("booking_created", "Booking created"),
        ("booking_cancelled", "Booking cancelled"),
        ("booking_rescheduled", "Booking rescheduled"),
        ("payment_paid", "Payment paid"),
        ("payment_failed", "Payment failed"),
        ("slot_generated", "Slot generated"),
        ("doctor_status_changed", "Doctor status changed"),
        ("visit_checked_in", "Patient checked in"),
        ("visit_referred", "Patient referred"),
        ("visit_cancelled", "Visit cancelled"),
        ("patient_phone_verified", "Patient phone verified"),
        ("patient_account_created", "Patient account created"),
        ("clinical_note_created", "Clinical note created"),
        ("invoice_issued", "Patient invoice issued"),
        ("refund_requested", "Refund requested"),
        ("refund_approved", "Refund approved"),
        ("refund_rejected", "Refund rejected"),
        ("refund_completed", "Refund completed"),
        ("video_room_token_issued", "Video room token issued"),
        ("chat_message_sent", "Appointment chat message sent"),
        ("schedule_created", "Weekly schedule created"),
        ("schedule_activated", "Weekly schedule activated"),
        ("schedule_deactivated", "Weekly schedule deactivated"),
        ("timeoff_created", "Doctor time off created"),
        ("timeoff_cancelled", "Doctor time off cancelled"),
    ]
    action = models.CharField(max_length=32, choices=ACTIONS)
    appointment = models.ForeignKey(Appointment, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_events")
    payment = models.ForeignKey(Payment, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_events")
    actor_label = models.CharField(max_length=100, blank=True)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.action} @ {self.created_at:%Y-%m-%d %H:%M}"


# Additional customer-facing invoices for hosting, domain and launch services.
from .launch_models import LaunchInvoice, LaunchPayment
from .product_models import PatientProfile, ClinicVisit, VisitNote, PatientInvoice, RefundRecord, NotificationOutbox
