from django.contrib import admin
from .models import Appointment, Doctor, Slot, Payment

admin.site.register([Doctor, Slot])


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ["patient_name", "phone", "slot", "visit_type", "cancelled"]
    list_filter = ["visit_type", "cancelled"]

@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ["reference", "appointment", "mode", "amount", "status", "created_at", "paid_at"]
    list_filter = ["mode", "status", "created_at"]
    search_fields = ["reference", "appointment__patient_name", "appointment__phone"]
    readonly_fields = ["reference", "created_at", "paid_at"]
