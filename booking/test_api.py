import json

from django.core.management import call_command
from django.test import TestCase, override_settings

from .models import Appointment, Doctor, Slot


@override_settings(
    PAYMENT_TEST_MODE=True,
    PAYMENT_DEPOSIT_AMOUNT=150000,
    PAYMENT_FULL_AMOUNT=500000,
)
class ApiTests(TestCase):
    def setUp(self):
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
        ok = self.post({"slot": slot["id"], "name": "x", "phone": "\u06f0\u06f9\u06f1\u06f2\u06f0\u06f0\u06f0\u06f0\u06f0\u06f0\u06f0", "visit": "video"})
        self.assertEqual(ok.status_code, 200)
        ids = [s["id"] for s in self.client.get(f"/api/slots/?doctor={self.doctor.id}").json()["slots"]]
        self.assertNotIn(slot["id"], ids)
        again = self.post({"slot": slot["id"], "name": "y", "phone": "09120000001", "visit": "text"})
        self.assertEqual((again.status_code, again.json()["error"]), (400, "taken"))

    def test_bad_input(self):
        slot = self.first_slot()
        for body in ({"slot": slot["id"], "name": "x", "phone": "123", "visit": "video"},
                     {"slot": slot["id"], "name": "x", "phone": "09120000000", "visit": "zzz"},
                     {"slot": 999999, "name": "x", "phone": "09120000000", "visit": "video"},
                     [1, 2]):
            r = self.post(body)
            self.assertEqual((r.status_code, r.json()["error"]), (400, "invalid"))
        self.assertEqual(self.client.post("/api/book/", "nope", content_type="application/json").status_code, 400)
        self.assertEqual(Appointment.objects.count(), 0)