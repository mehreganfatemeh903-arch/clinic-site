from datetime import timedelta
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone
from .models import Doctor, Slot, book


class BookingTests(TestCase):
    def setUp(self):
        self.doctor = Doctor.objects.create(name="a", specialty="b")
        self.slot = Slot.objects.create(doctor=self.doctor, start=timezone.now() + timedelta(days=1))

    def test_no_double_booking(self):
        book(self.slot, "x", "09120000000", "video")
        with self.assertRaises(ValidationError):
            book(self.slot, "y", "09120000001", "text")

    def test_cancel_frees_slot(self):
        first = book(self.slot, "x", "09120000000", "video")
        first.cancelled = True
        first.save()
        book(self.slot, "y", "09120000001", "inperson")

    def test_bad_phone(self):
        with self.assertRaises(ValidationError):
            book(self.slot, "x", "123", "video")

    def test_past_slot(self):
        self.slot.start = timezone.now() - timedelta(hours=1)
        with self.assertRaises(ValidationError):
            book(self.slot, "x", "09120000000", "video")