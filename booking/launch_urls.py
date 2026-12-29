from django.urls import path
from . import launch_views

urlpatterns = [
    path("invoice/<uuid:token>/", launch_views.launch_invoice, name="launch_invoice"),
    path("invoice/<uuid:token>/pay/", launch_views.launch_invoice_pay, name="launch_invoice_pay"),
    path("invoice/<uuid:token>/callback/", launch_views.launch_invoice_callback, name="launch_invoice_callback"),
    path("invoice/<uuid:token>/status/", launch_views.launch_payment_status, name="launch_payment_status"),
]
