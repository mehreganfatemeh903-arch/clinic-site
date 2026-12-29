import json
import jwt
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from booking.models import Appointment, AuditEvent, Doctor, Payment, Slot
from booking.product_models import ClinicVisit, PatientProfile

VIDEO_SETTINGS = {
    "JITSI_ENABLED": True, "JITSI_DOMAIN": "meet.example.test",
    "JITSI_APP_ID": "araman-test",
    "JITSI_APP_SECRET": "test-secret-that-is-long-enough-for-hmac-sha256",
    "JITSI_TOKEN_TTL_MINUTES": 30, "JITSI_JOIN_BEFORE_MINUTES": 15,
    "JITSI_JOIN_AFTER_MINUTES": 60,
}

@override_settings(**VIDEO_SETTINGS)
class VideoRoomAuthorizationTests(TestCase):
    def setUp(self):
        cache.clear()
        User = get_user_model()
        self.patient = User.objects.create_user(username="09120000001", password="Strong-test-password-2026!")
        self.doctor_user = User.objects.create_user(username="doctor-video", password="Strong-test-password-2026!")
        self.reception = User.objects.create_user(username="reception-video", password="Strong-test-password-2026!")
        doctor_group, _ = Group.objects.get_or_create(name="Clinic Doctor")
        reception_group, _ = Group.objects.get_or_create(name="Clinic Reception")
        self.doctor_user.groups.add(doctor_group)
        self.reception.groups.add(reception_group)
        self.doctor = Doctor.objects.create(name="پزشک ویزیت", specialty="آزمون", user=self.doctor_user)
        self.slot = Slot.objects.create(doctor=self.doctor, start=timezone.now() + timedelta(minutes=10))
        self.appointment = Appointment.objects.create(slot=self.slot, patient_name="بیمار ویزیت", phone="09120000001", visit_type="video")
        self.profile = PatientProfile.objects.create(user=self.patient, phone="09120000001", phone_verified_at=timezone.now())
        self.payment = Payment.objects.create(appointment=self.appointment, mode="full", amount=1000, status="paid")
        self.url = f"/appointments/{self.appointment.pk}/video/"

    def decode(self, token):
        return jwt.decode(token, VIDEO_SETTINGS["JITSI_APP_SECRET"], algorithms=["HS256"], audience="jitsi")

    def test_patient_receives_appointment_scoped_short_lived_token(self):
        self.client.force_login(self.patient)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        meeting = response.context["meeting"]
        claims = self.decode(meeting["token"])
        self.assertEqual(claims["iss"], "araman-test")
        self.assertEqual(claims["sub"], "meet.example.test")
        self.assertEqual(claims["room"], meeting["room"])
        self.assertFalse(claims["context"]["user"]["moderator"])
        self.assertLessEqual(claims["exp"] - claims["iat"], 30 * 60)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertIn("private", response["Cache-Control"])
        event = AuditEvent.objects.get(action="video_room_token_issued", appointment=self.appointment)
        self.assertEqual(event.get_action_display(), "Video room token issued")

    def test_assigned_doctor_receives_moderator_token(self):
        self.client.force_login(self.doctor_user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(self.decode(response.context["meeting"]["token"])["context"]["user"]["moderator"])
        self.assertEqual(response.context["meeting"]["back_url"], "/doctor/")

    def test_unpaid_appointment_cannot_receive_a_meeting_token(self):
        self.payment.status = "pending"
        self.payment.save(update_fields=["status"])
        self.client.force_login(self.patient)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_completed_clinic_visit_cannot_receive_a_meeting_token(self):
        ClinicVisit.objects.create(appointment=self.appointment, status="completed")
        self.client.force_login(self.patient)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_unverified_patient_cannot_receive_a_meeting_token(self):
        self.profile.phone_verified_at = None
        self.profile.save(update_fields=["phone_verified_at"])
        self.client.force_login(self.patient)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_patient_with_different_phone_is_denied(self):
        self.profile.phone = "09129999999"
        self.profile.save(update_fields=["phone"])
        self.client.force_login(self.patient)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_reception_cannot_join_video_room(self):
        self.client.force_login(self.reception)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_unassigned_doctor_cannot_join_video_room(self):
        other = get_user_model().objects.create_user(username="other-doctor", password="Strong-test-password-2026!")
        other.groups.add(Group.objects.get(name="Clinic Doctor"))
        Doctor.objects.create(name="پزشک دیگر", specialty="آزمون", user=other)
        self.client.force_login(other)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_non_video_and_cancelled_appointments_are_not_found(self):
        self.client.force_login(self.patient)
        self.appointment.visit_type = "inperson"
        self.appointment.save(update_fields=["visit_type"])
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.appointment.visit_type = "video"
        self.appointment.cancelled = True
        self.appointment.save(update_fields=["visit_type", "cancelled"])
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_join_window_is_enforced(self):
        self.slot.start = timezone.now() + timedelta(hours=3)
        self.slot.save(update_fields=["start"])
        self.client.force_login(self.patient)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    @override_settings(JITSI_ENABLED=False)
    def test_booking_api_rejects_video_when_jitsi_is_disabled(self):
        slot = Slot.objects.create(doctor=self.doctor, start=timezone.now() + timedelta(days=2))
        response = self.client.post("/api/book/", data=json.dumps({
            "privacy_consent": True, "slot": slot.pk, "visit": "video",
            "name": "بیمار آزمایشی", "phone": "09120000001",
        }), content_type="application/json")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["error"], "video_unavailable")
        self.assertFalse(Appointment.objects.filter(slot=slot).exists())

    @override_settings(JITSI_ENABLED=False)
    def test_disabled_integration_fails_closed(self):
        self.client.force_login(self.patient)
        self.assertEqual(self.client.get(self.url).status_code, 503)

    def test_video_room_security_policy_allows_only_configured_jitsi_media(self):
        self.client.force_login(self.patient)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        csp = response["Content-Security-Policy"]
        permissions = response["Permissions-Policy"]
        self.assertIn("frame-src 'self' https://meet.example.test", csp)
        self.assertIn("script-src 'self' https://meet.example.test", csp)
        self.assertIn("wss://meet.example.test", csp)
        self.assertIn('camera=(self "https://meet.example.test")', permissions)
        self.assertIn('microphone=(self "https://meet.example.test")', permissions)
        self.assertNotIn("camera=()", permissions)
