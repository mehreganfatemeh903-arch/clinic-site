from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import IntegrityError, models, transaction
from django.utils import timezone


class Doctor(models.Model):
    name = models.CharField(max_length=100)
    specialty = models.CharField(max_length=100)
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

    class Meta:
        constraints = [models.UniqueConstraint(fields=["slot"], condition=models.Q(cancelled=False), name="one_active_per_slot")]


def book(slot, patient_name, phone, visit_type):
    if slot.start <= timezone.now() or not slot.doctor.is_active:
        raise ValidationError("This time cannot be booked.")
    item = Appointment(slot=slot, patient_name=patient_name, phone=phone, visit_type=visit_type)
    item.full_clean(validate_constraints=False)
    try:
        with transaction.atomic():
            item.save()
    except IntegrityError:
        raise ValidationError("This time is already booked.")
    return item

# Local payment ledger. The test gateway never communicates with a bank.
import uuid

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
