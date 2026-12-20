from django.contrib import admin
from django.urls import path

from booking import views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", views.index),
    path("api/doctors/", views.doctors),
    path("api/slots/", views.slots),
    path("api/book/", views.book_view),
    path("payment/mock/<uuid:reference>/", views.payment_mock, name="payment_mock"),
    path("payment/mock/<uuid:reference>/result/", views.payment_mock_result, name="payment_mock_result"),
]