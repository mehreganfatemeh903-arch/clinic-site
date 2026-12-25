from django.contrib import admin
from django.urls import path, include
from booking import views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("django.contrib.auth.urls")),
    path("", views.index, name="home"),
    path("staff/", views.staff_dashboard, name="staff_dashboard"),
    path("staff/generate-slots/", views.staff_generate_slots, name="staff_generate_slots"),
    path("staff/schedule/", views.staff_schedule, name="staff_schedule"),
    path("staff/appointments/<int:appointment_id>/", views.staff_appointment_manage, name="staff_appointment_manage"),
    path("api/doctors/", views.doctors, name="doctors"),
    path("api/slots/", views.slots, name="slots"),
    path("api/book/", views.book_view, name="book"),
    path("reports/appointments.csv", views.appointment_report_csv, name="appointment_report_csv"),
    path("appointment/manage/<uuid:token>/", views.appointment_manage, name="appointment_manage"),
    path("appointment/manage/<uuid:token>/action/", views.appointment_manage_action, name="appointment_manage_action"),
    path("payment/mock/<uuid:reference>/", views.payment_mock, name="payment_mock"),
    path("payment/mock/<uuid:reference>/result/", views.payment_mock_result, name="payment_mock_result"),
    path("setup/", include("booking.launch_urls")),
]
