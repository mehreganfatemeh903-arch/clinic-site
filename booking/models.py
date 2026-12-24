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
    visit_type = models.CharField(max_length=10, choices=VISIT)
    cancelled = models.BooleanField(default=False)
    manage_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["slot"], condition=models.Q(cancelled=False), name="one_active_per_slot")]

    def __str__(self):
        return f"{self.patient_name} / {self.slot}"


def validate_public_slot(slot, now=None):
    """Apply the public booking window and doctor eligibility to every patient-facing booking path."""
    now = now or timezone.now()
    local_start = timezone.localtime(slot.start)
    has_weekly_rules = DoctorSchedule.objects.filter(
        doctor_id=slot.doctor_id, weekday=local_start.weekday()
    ).exists()
    active_rule = DoctorSchedule.objects.filter(
        doctor_id=slot.doctor_id, weekday=local_start.weekday(), is_active=True,
        start_time__lte=local_start.time(), end_time__gt=local_start.time(),
    ).order_by("start_time").first()
    matches_active_rule = not has_weekly_rules or active_rule is not None
    slot_minutes = active_rule.slot_minutes if active_rule else 1
    is_time_off = DoctorTimeOff.objects.filter(
        doctor_id=slot.doctor_id,
        start__lt=slot.start + timedelta(minutes=slot_minutes),
        end__gt=slot.start,
    ).exists()
    if (
        slot.start <= now or slot.start >= now + timedelta(days=14)
        or not slot.doctor.is_active or is_time_off or not matches_active_rule
    ):
        raise ValidationError("This time cannot be booked.")


def book(slot, patient_name, phone, visit_type):
    validate_public_slot(slot)
    item = Appointment(slot=slot, patient_name=patient_name, phone=phone, visit_type=visit_type)
    item.full_clean(validate_constraints=False)
    try:
        with transaction.atomic():
            item.save()
    except IntegrityError:
        raise ValidationError("This time is already booked.")
    return item


# Local payment ledger. The test gateway never communicates with a bank.
class Payment(models.Model):
    MODE_CHOICES = [("deposit", "بیعانه"), ("full", "پرداخت کامل")]
    STATUS_CHOICES = [("pending", "در انتظار پرداخت"), ("paid", "پرداخت موفق"), ("failed", "ناموفق")]
    appointment = models.ForeignKey(Appointment, on_delete=models.PROTECT, related_name="payments")
    reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    mode = models.CharField(max_length=10, choices=MODE_CHOICES)
    amount = models.PositiveBigIntegerField(help_text="مبلغ به ریال")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="pending")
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
