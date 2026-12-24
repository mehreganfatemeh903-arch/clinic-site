from django.contrib import admin
from .models import Appointment, AuditEvent, Doctor, DoctorSchedule, DoctorTimeOff, Slot, Payment


@admin.register(Doctor)
class DoctorAdmin(admin.ModelAdmin):
    list_display = ["name", "specialty", "user", "is_active"]
    list_filter = ["specialty", "is_active"]
    search_fields = ["name", "specialty", "user__username"]

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        old_active = Doctor.objects.select_for_update().get(pk=obj.pk).is_active if change else None
        super().save_model(request, obj, form, change)
        if change and old_active != obj.is_active:
            AuditEvent.objects.create(
                action="doctor_status_changed",
                actor_label=request.user.get_username()[:100],
                details={"doctor_id": obj.id, "old_active": old_active, "new_active": obj.is_active},
            )


@admin.register(Slot)
class SlotAdmin(admin.ModelAdmin):
    list_display = ["doctor", "start"]
    list_filter = ["doctor"]
    date_hierarchy = "start"


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ["patient_name", "phone", "slot", "visit_type", "cancelled"]
    list_filter = ["visit_type", "cancelled"]
    search_fields = ["patient_name", "phone"]
    readonly_fields = ["patient_name", "phone", "slot", "visit_type", "cancelled", "manage_token"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ["reference", "appointment", "mode", "amount", "status", "created_at", "paid_at"]
    list_filter = ["mode", "status", "created_at"]
    search_fields = ["reference", "appointment__patient_name", "appointment__phone"]
    readonly_fields = ["reference", "appointment", "mode", "amount", "status", "created_at", "paid_at"]
    ordering = ["-created_at"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_view_permission(self, request, obj=None):
        return request.user.is_active and request.user.is_staff


@admin.register(DoctorSchedule)
class DoctorScheduleAdmin(admin.ModelAdmin):
    list_display = ["doctor", "weekday", "start_time", "end_time", "slot_minutes", "is_active"]
    list_filter = ["doctor", "weekday", "is_active"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DoctorTimeOff)
class DoctorTimeOffAdmin(admin.ModelAdmin):
    list_display = ["doctor", "start", "end", "reason"]
    list_filter = ["doctor"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = ["action", "appointment", "payment", "actor_label", "created_at"]
    list_filter = ["action", "created_at"]
    readonly_fields = ["action", "appointment", "payment", "actor_label", "details", "created_at"]
    ordering = ["-created_at"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
