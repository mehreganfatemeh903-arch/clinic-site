import json

from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings

from .models import Appointment, Doctor, Slot


@override_settings(
    PAYMENT_TEST_MODE=True,
    PAYMENT_DEPOSIT_AMOUNT=150000,
    PAYMENT_FULL_AMOUNT=500000,
    JITSI_ENABLED=True,
)
class ApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client.defaults["REMOTE_ADDR"] = "198.51.100.23"
        call_command("seed_demo", verbosity=0)
        self.doctor = Doctor.objects.first()

    def post(self, body):
        return self.client.post("/api/book/", json.dumps(body), content_type="application/json")

    def first_slot(self):
        return self.client.get(f"/api/slots/?doctor={self.doctor.id}").json()["slots"][0]

    def test_pages_and_lists(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(len(self.client.get("/api/doctors/").json()["doctors"]), 3)
        self.assertTrue(self.client.get(f"/api/slots/?doctor={self.doctor.id}").json()["slots"])
        self.assertEqual(self.client.get("/api/slots/?doctor=abc").json(), {"slots": []})

    def test_seed_is_repeatable(self):
        count = Slot.objects.count()
        call_command("seed_demo", verbosity=0)
        self.assertEqual(Slot.objects.count(), count)

    def test_book_then_taken(self):
        slot = self.first_slot()
        ok = self.post({"slot": slot["id"], "name": "x", "phone": "\u06f0\u06f9\u06f1\u06f2\u06f0\u06f0\u06f0\u06f0\u06f0\u06f0\u06f0", "visit": "video", "privacy_consent": True})
        self.assertEqual(ok.status_code, 200)
        ids = [s["id"] for s in self.client.get(f"/api/slots/?doctor={self.doctor.id}").json()["slots"]]
        self.assertNotIn(slot["id"], ids)
        again = self.post({"slot": slot["id"], "name": "y", "phone": "09120000001", "visit": "text", "privacy_consent": True})
        self.assertEqual((again.status_code, again.json()["error"]), (400, "taken"))

    def test_booking_requires_and_records_privacy_consent(self):
        slot = self.first_slot()
        payload = {
            "slot": slot["id"], "name": "Consent Patient",
            "phone": "09120000000", "visit": "inperson",
        }
        rejected = self.post(payload)
        self.assertEqual(rejected.status_code, 400)
        self.assertEqual(rejected.json()["error"], "consent_required")
        self.assertEqual(Appointment.objects.count(), 0)

        payload["privacy_consent"] = True
        accepted = self.post(payload)
        self.assertEqual(accepted.status_code, 200)
        appointment = Appointment.objects.get(pk=accepted.json()["id"])
        self.assertIsNotNone(appointment.privacy_consent_at)
        self.assertEqual(appointment.privacy_policy_version, "2026-12-25")

    def test_bad_input(self):
        slot = self.first_slot()
        for body in ({"slot": slot["id"], "name": "x", "phone": "123", "visit": "video", "privacy_consent": True},
                     {"slot": slot["id"], "name": "x", "phone": "09120000000", "visit": "zzz", "privacy_consent": True},
                     {"slot": 999999, "name": "x", "phone": "09120000000", "visit": "video", "privacy_consent": True},
                     [1, 2]):
            r = self.post(body)
            self.assertEqual((r.status_code, r.json()["error"]), (400, "invalid"))
        self.assertEqual(self.client.post("/api/book/", "nope", content_type="application/json").status_code, 400)
        self.assertEqual(Appointment.objects.count(), 0)