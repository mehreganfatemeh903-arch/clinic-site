from django.contrib import admin
from .models import Appointment, Doctor, Slot

admin.site.register([Doctor, Slot])


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ["patient_name", "phone", "slot", "visit_type", "cancelled"]
    list_filter = ["visit_type", "cancelled"]