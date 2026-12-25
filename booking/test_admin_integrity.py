from django.contrib.auth import get_user_model
from django.contrib.admin.sites import AdminSite
from django.test import RequestFactory, TestCase

from .admin import ClinicVisitAdmin, PatientInvoiceAdmin, RefundRecordAdmin, VisitNoteAdmin
from .product_models import ClinicVisit, PatientInvoice, RefundRecord, VisitNote


class AdminWorkflowIntegrityTests(TestCase):
    def test_clinical_and_patient_finance_admins_are_view_only_even_for_superusers(self):
        user = get_user_model().objects.create_superuser(
            username="workflow-integrity-admin",
            email="workflow-integrity@example.test",
            password="Strong-test-password-2026!",
        )
        request = RequestFactory().get("/admin/")
        request.user = user
        protected = (
            (ClinicVisit, ClinicVisitAdmin),
            (VisitNote, VisitNoteAdmin),
            (PatientInvoice, PatientInvoiceAdmin),
            (RefundRecord, RefundRecordAdmin),
        )
        for model, admin_class in protected:
            with self.subTest(admin=admin_class.__name__):
                model_admin = admin_class(model, AdminSite())
                self.assertTrue(model_admin.has_view_permission(request))
                self.assertFalse(model_admin.has_add_permission(request))
                self.assertFalse(model_admin.has_change_permission(request))
                self.assertFalse(model_admin.has_delete_permission(request))
