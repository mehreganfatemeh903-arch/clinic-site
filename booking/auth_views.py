from django.contrib.auth.views import LoginView
from django.urls import reverse

class ClinicLoginView(LoginView):
    template_name = "registration/login.html"
    redirect_authenticated_user = True

    def get_success_url(self):
        requested = self.get_redirect_url()
        if requested:
            return requested
        user = self.request.user
        if user.is_superuser or user.groups.filter(
            name__in=["Clinic Reception", "Clinic Doctor"]
        ).exists():
            return reverse("staff_dashboard")
        from .product_models import PatientProfile
        if PatientProfile.objects.filter(user=user).exists():
            return reverse("patient_portal")
        return reverse("home")
