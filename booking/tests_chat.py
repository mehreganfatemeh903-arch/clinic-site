from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from booking.models import Appointment, AuditEvent, Doctor, Payment, Slot
from booking.product_models import AppointmentMessage, PatientProfile


class AppointmentTextChatTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.patient = User.objects.create_user(username="chat-patient", password="Strong-test-password-2026!")
        self.doctor_user = User.objects.create_user(username="chat-doctor", password="Strong-test-password-2026!")
        self.doctor_user.groups.add(Group.objects.create(name="Clinic Doctor"))
        self.doctor = Doctor.objects.create(name="پزشک گفت‌وگو", specialty="آزمون", user=self.doctor_user)
        self.profile = PatientProfile.objects.create(
            user=self.patient, phone="09120000001", phone_verified_at=timezone.now()
        )
        self.slot = Slot.objects.create(doctor=self.doctor, start=timezone.now() + timedelta(days=2))
        self.appointment = Appointment.objects.create(
            slot=self.slot, patient_name="بیمار گفت‌وگو", phone=self.profile.phone, visit_type="text"
        )
        self.payment = Payment.objects.create(
            appointment=self.appointment, mode="full", amount=100000, status="paid"
        )
        cache.clear()

    def test_verified_patient_can_send_and_assigned_doctor_can_read(self):
        self.client.force_login(self.patient)
        response = self.client.post(f"/appointments/{self.appointment.pk}/chat/", {"body": "سلام، پرسش درباره نوبت"})
        self.assertEqual(response.status_code, 302)
        message = AppointmentMessage.objects.get(appointment=self.appointment)
        self.assertEqual(message.sender, self.patient)
        self.assertEqual(message.body, "سلام، پرسش درباره نوبت")
        event = AuditEvent.objects.get(action="chat_message_sent", appointment=self.appointment)
        self.assertEqual(event.details["role"], "patient")

        self.client.force_login(self.doctor_user)
        response = self.client.get(f"/appointments/{self.appointment.pk}/chat/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "سلام، پرسش درباره نوبت")

    def test_unverified_or_mismatched_patient_is_denied(self):
        self.profile.phone_verified_at = None
        self.profile.save(update_fields=["phone_verified_at"])
        self.client.force_login(self.patient)
        self.assertEqual(self.client.get(f"/appointments/{self.appointment.pk}/chat/").status_code, 403)

    def test_unassigned_doctor_is_denied(self):
        other = get_user_model().objects.create_user(username="other-chat-doctor", password="Strong-test-password-2026!")
        other.groups.add(Group.objects.get(name="Clinic Doctor"))
        Doctor.objects.create(name="پزشک دیگر", specialty="آزمون", user=other)
        self.client.force_login(other)
        self.assertEqual(self.client.get(f"/appointments/{self.appointment.pk}/chat/").status_code, 403)

    def test_reception_and_unpaid_or_non_text_appointments_are_denied(self):
        reception = get_user_model().objects.create_user(username="chat-reception", password="Strong-test-password-2026!")
        reception.groups.add(Group.objects.create(name="Clinic Reception"))
        self.client.force_login(reception)
        self.assertEqual(self.client.get(f"/appointments/{self.appointment.pk}/chat/").status_code, 403)

        self.client.force_login(self.patient)
        self.payment.status = "pending"
        self.payment.save(update_fields=["status"])
        self.assertEqual(self.client.get(f"/appointments/{self.appointment.pk}/chat/").status_code, 403)
        self.payment.status = "paid"
        self.payment.save(update_fields=["status"])
        self.appointment.visit_type = "video"
        self.appointment.save(update_fields=["visit_type"])
        self.assertEqual(self.client.get(f"/appointments/{self.appointment.pk}/chat/").status_code, 404)

    def test_chat_displays_messages_in_chronological_order(self):
        AppointmentMessage.objects.create(appointment=self.appointment, sender=self.patient, body="پیام اول")
        AppointmentMessage.objects.create(appointment=self.appointment, sender=self.doctor_user, body="پیام دوم")
        AppointmentMessage.objects.create(appointment=self.appointment, sender=self.patient, body="پیام سوم")
        self.client.force_login(self.patient)
        response = self.client.get(f"/appointments/{self.appointment.pk}/chat/")
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertLess(content.index("پیام اول"), content.index("پیام دوم"))
        self.assertLess(content.index("پیام دوم"), content.index("پیام سوم"))

    def test_message_length_is_limited(self):
        self.client.force_login(self.patient)
        response = self.client.post(
            f"/appointments/{self.appointment.pk}/chat/", {"body": "x" * 2001}
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(AppointmentMessage.objects.filter(appointment=self.appointment).exists())
