from django.contrib import admin
from django.urls import path

from booking import views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", views.index),
    path("api/doctors/", views.doctors),
    path("api/slots/", views.slots),
    path("api/book/", views.book_view),
    path("admin/reports/appointments.csv", views.appointment_report_csv, name="appointment_report_csv"),
    path("appointment/manage/<uuid:token>/", views.appointment_manage, name="appointment_manage"),
    path("appointment/manage/<uuid:token>/action/", views.appointment_manage_action, name="appointment_manage_action"),
    path("payment/mock/<uuid:reference>/", views.payment_mock, name="payment_mock"),
    path("payment/mock/<uuid:reference>/result/", views.payment_mock_result, name="payment_mock_result"),
]
