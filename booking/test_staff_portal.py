from datetime import timedelta
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from .models import Appointment, Doctor, Slot


class StaffPortalTests(TestCase):
    def setUp(self):
        self.User = get_user_model()
        self.reception_group, _ = Group.objects.get_or_create(name="Clinic Reception")
        self.doctor_group, _ = Group.objects.get_or_create(name="Clinic Doctor")
        self.reception = self.User.objects.create_user(username="reception", password="safe-pass")
        self.reception.groups.add(self.reception_group)
        self.doctor_user = self.User.objects.create_user(username="doctor", password="safe-pass")
        self.doctor_user.groups.add(self.doctor_group)
        self.doctor = Doctor.objects.create(name="Doctor One", specialty="General", user=self.doctor_user)
        self.other_doctor = Doctor.objects.create(name="Doctor Two", specialty="Dental")
        self.own_slot = Slot.objects.create(doctor=self.doctor, start=timezone.now() + timedelta(days=1))
        self.other_slot = Slot.objects.create(doctor=self.other_doctor, start=timezone.now() + timedelta(days=2))
        self.own_appointment = Appointment.objects.create(slot=self.own_slot, patient_name="Own Patient", phone="09120000000", visit_type="inperson")
        self.other_appointment = Appointment.objects.create(slot=self.other_slot, patient_name="Other Patient", phone="09120000001", visit_type="video")

    def test_anonymous_staff_redirected_to_login(self):
        self.assertEqual(self.client.get("/staff/").status_code, 302)

    def test_reception_sees_clinic_appointments(self):
        self.client.force_login(self.reception)
        response = self.client.get("/staff/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Own Patient")
        self.assertContains(response, "Other Patient")

    def test_doctor_sees_only_linked_doctors_appointments(self):
        self.client.force_login(self.doctor_user)
        response = self.client.get("/staff/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Own Patient")
        self.assertNotContains(response, "Other Patient")

    def test_unlinked_doctor_is_denied(self):
        self.doctor.user = None
        self.doctor.save(update_fields=["user"])
        self.client.force_login(self.doctor_user)
        self.assertEqual(self.client.get("/staff/").status_code, 403)

    def test_unprivileged_user_is_denied(self):
        user = self.User.objects.create_user(username="visitor", password="safe-pass")
        self.client.force_login(user)
        self.assertEqual(self.client.get("/staff/").status_code, 403)

    def test_role_setup_is_repeatable(self):
        call_command("setup_clinic_roles")
        call_command("setup_clinic_roles")
        self.assertTrue(Group.objects.filter(name="Clinic Reception").exists())
        self.assertTrue(Group.objects.filter(name="Clinic Doctor").exists())
