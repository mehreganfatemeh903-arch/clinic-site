from django.contrib import admin
from .launch_models import LaunchInvoice, LaunchPayment


class LaunchPaymentInline(admin.TabularInline):
    model = LaunchPayment
    extra = 0
    can_delete = False
    fields = ("amount", "status", "authority", "ref_id", "created_at", "verified_at")
    readonly_fields = fields


@admin.register(LaunchInvoice)
class LaunchInvoiceAdmin(admin.ModelAdmin):
    list_display = ("invoice_number", "customer_name", "domain_name", "total_amount", "status", "created_at", "paid_at")
    list_filter = ("status", "created_at")
    search_fields = ("invoice_number", "customer_name", "customer_phone", "customer_email", "domain_name")
    readonly_fields = ("invoice_number", "public_token", "public_path", "created_by", "created_at", "paid_at", "total_amount")
    inlines = (LaunchPaymentInline,)
    fieldsets = (
        ("مشخصات مشتری", {"fields": ("customer_name", "customer_phone", "customer_email", "domain_name")}),
        ("هزینه‌های راه‌اندازی (ریال)", {"fields": ("domain_amount", "hosting_amount", "ssl_amount", "setup_amount", "support_amount", "other_amount", "total_amount")}),
        ("شرایط فاکتور", {"fields": ("description", "status", "due_at")}),
        ("لینک پرداخت و ردیابی", {"fields": ("invoice_number", "public_token", "public_path", "created_by", "created_at", "paid_at")}),
    )

    @admin.display(description="لینک قابل ارسال برای مشتری")
    def public_path(self, obj):
        return f"/setup/invoice/{obj.public_token}/"

    def save_model(self, request, obj, form, change):
        if not change and not obj.created_by_id:
            obj.created_by = request.user
        if change:
            old = LaunchInvoice.objects.get(pk=obj.pk)
            if old.status == "paid":
                obj.status = "paid"
            elif obj.status == "paid":
                obj.status = old.status
        super().save_model(request, obj, form, change)


@admin.register(LaunchPayment)
class LaunchPaymentAdmin(admin.ModelAdmin):
    list_display = ("invoice", "amount", "status", "authority", "ref_id", "created_at", "verified_at")
    list_filter = ("status", "created_at")
    search_fields = ("invoice__invoice_number", "invoice__customer_name", "authority", "ref_id")
    readonly_fields = ("invoice", "authority", "amount", "status", "ref_id", "gateway_code", "created_at", "verified_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
