from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path, include
from django.views.generic.base import RedirectView
from booking import views, product_views, video_rooms
from booking.auth_views import ClinicLoginView

PASSWORD_RESET_TEMPLATES = {
    "template_name": "registration/password_reset.html",
}

urlpatterns = [
    path("favicon.ico", RedirectView.as_view(url="/static/booking/favicon.svg", permanent=True), name="favicon"),
    path("healthz/", views.healthz, name="healthz"),
    path("admin/", admin.site.urls),
    path("accounts/patient/register/", product_views.patient_register, name="patient_register"),
    path("accounts/login/", ClinicLoginView.as_view(), name="login"),
    path(
        "accounts/password_reset/",
        auth_views.PasswordResetView.as_view(
            **PASSWORD_RESET_TEMPLATES,
            email_template_name="registration/password_reset_email.txt",
            subject_template_name="registration/password_reset_subject.txt",
        ),
        name="password_reset",
    ),
    path(
        "accounts/password_reset/done/",
        auth_views.PasswordResetDoneView.as_view(**PASSWORD_RESET_TEMPLATES),
        name="password_reset_done",
    ),
    path(
        "accounts/reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(**PASSWORD_RESET_TEMPLATES),
        name="password_reset_confirm",
    ),
    path(
        "accounts/reset/done/",
        auth_views.PasswordResetCompleteView.as_view(**PASSWORD_RESET_TEMPLATES),
        name="password_reset_complete",
    ),
    path("accounts/", include("django.contrib.auth.urls")),
    path("", views.index, name="home"),
    path("staff/", views.staff_dashboard, name="staff_dashboard"),
    path("staff/queue/", product_views.reception_queue, name="reception_queue"),
    path("doctor/", product_views.doctor_workspace, name="doctor_workspace"),
    path("appointments/<int:appointment_id>/video/", video_rooms.video_room, name="video_room"),
    path("appointments/<int:appointment_id>/chat/", product_views.appointment_text_chat, name="appointment_text_chat"),
    path("patient/", product_views.patient_portal, name="patient_portal"),
    path("patient/verify-phone/", product_views.patient_phone_verification, name="patient_phone_verification"),
    path("finance/", product_views.finance_dashboard, name="finance_dashboard"),
    path("finance/export.csv", product_views.finance_export_csv, name="finance_export_csv"),
    path("finance/invoices/create/", product_views.create_patient_invoice, name="create_patient_invoice"),
    path("finance/payments/<int:payment_id>/refund/", product_views.request_refund, name="request_refund"),
    path("finance/refunds/<int:refund_id>/process/", product_views.process_refund, name="process_refund"),
    path("about/", product_views.about_page, name="about"),
    path("services/", product_views.services_page, name="services"),
    path("doctors/<int:doctor_id>/", product_views.doctor_detail, name="doctor_detail"),
    path("contact/", product_views.contact_page, name="contact"),
    path("privacy/", product_views.privacy_page, name="privacy"),
    path("terms/", product_views.terms_page, name="terms"),
    path("staff/generate-slots/", views.staff_generate_slots, name="staff_generate_slots"),
    path("staff/schedule/", views.staff_schedule, name="staff_schedule"),
    path("staff/appointments/<int:appointment_id>/", views.staff_appointment_manage, name="staff_appointment_manage"),
    path("api/doctors/", views.doctors, name="doctors"),
    path("api/guide/", views.smart_guide, name="smart_guide"),
    path("api/slots/", views.slots, name="slots"),
    path("api/book/", views.book_view, name="book"),
    path("reports/appointments.csv", views.appointment_report_csv, name="appointment_report_csv"),
    path("reports/analytics/", views.analytics_dashboard, name="analytics_dashboard"),
    path("appointment/manage/<uuid:token>/", views.appointment_manage, name="appointment_manage"),
    path("appointment/manage/<uuid:token>/action/", views.appointment_manage_action, name="appointment_manage_action"),
    path("payment/zarinpal/<uuid:reference>/callback/", views.payment_zarinpal_callback, name="payment_zarinpal_callback"),
    path("payment/mock/<uuid:reference>/", views.payment_mock, name="payment_mock"),
    path("payment/mock/<uuid:reference>/result/", views.payment_mock_result, name="payment_mock_result"),
    path("setup/", include("booking.launch_urls")),
]
