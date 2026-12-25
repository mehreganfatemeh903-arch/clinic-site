import uuid
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone


def make_invoice_number():
    return "ARM-" + timezone.now().strftime("%Y%m") + "-" + uuid.uuid4().hex[:8].upper()


class LaunchInvoice(models.Model):
    STATUS_CHOICES = [
        ("draft", "پیش‌نویس"),
        ("issued", "صادرشده / در انتظار پرداخت"),
        ("paid", "پرداخت‌شده"),
        ("cancelled", "باطل‌شده"),
    ]
    invoice_number = models.CharField(max_length=32, unique=True, default=make_invoice_number, editable=False)
    public_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    customer_name = models.CharField(max_length=150)
    customer_phone = models.CharField(max_length=11, blank=True, validators=[RegexValidator(r"^09[0-9]{9}$")])
    customer_email = models.EmailField(blank=True)
    domain_name = models.CharField(max_length=253, blank=True)
    domain_amount = models.PositiveBigIntegerField(default=0, help_text="هزینه ثبت/تمدید دامنه، به ریال")
    hosting_amount = models.PositiveBigIntegerField(default=0, help_text="هزینه هاست، به ریال")
    ssl_amount = models.PositiveBigIntegerField(default=0, help_text="هزینه SSL و امنیت، به ریال")
    setup_amount = models.PositiveBigIntegerField(default=0, help_text="هزینه نصب و راه‌اندازی، به ریال")
    support_amount = models.PositiveBigIntegerField(default=0, help_text="هزینه خدمات/پشتیبانی توافق‌شده، به ریال")
    other_amount = models.PositiveBigIntegerField(default=0, help_text="سایر هزینه‌های توافق‌شده، به ریال")
    description = models.TextField(blank=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="issued")
    due_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="launch_invoices_created")
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        permissions = [("manage_launch_invoices", "Can manage website launch invoices")]

    @property
    def total_amount(self):
        return sum((self.domain_amount, self.hosting_amount, self.ssl_amount, self.setup_amount, self.support_amount, self.other_amount))

    @property
    def is_payable(self):
        return self.status == "issued" and self.total_amount >= 1000 and (self.due_at is None or self.due_at >= timezone.now())

    def clean(self):
        super().clean()
        if self.total_amount < 1000:
            raise ValidationError("مبلغ فاکتور باید حداقل ۱۰۰۰ ریال باشد.")
        if self.status == "paid" and not self.paid_at:
            raise ValidationError("وضعیت پرداخت فقط پس از تأیید درگاه قابل ثبت است.")

    def __str__(self):
        return f"{self.invoice_number} - {self.customer_name}"


class LaunchPayment(models.Model):
    STATUS_CHOICES = [("pending", "در انتظار تأیید درگاه"), ("paid", "موفق"), ("failed", "ناموفق")]
    invoice = models.ForeignKey(LaunchInvoice, on_delete=models.PROTECT, related_name="payments")
    authority = models.CharField(max_length=64, unique=True, null=True, blank=True)
    amount = models.PositiveBigIntegerField(help_text="مبلغ ارسالی به درگاه، به ریال")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="pending")
    ref_id = models.CharField(max_length=80, blank=True)
    gateway_code = models.IntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.invoice.invoice_number} / {self.get_status_display()}"
