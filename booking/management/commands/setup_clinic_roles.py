from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Create the standard Clinic Reception and Clinic Doctor groups idempotently."

    def handle(self, *args, **options):
        reception, _ = Group.objects.get_or_create(name="Clinic Reception")
        doctor, _ = Group.objects.get_or_create(name="Clinic Doctor")
        permissions = Permission.objects.filter(content_type__app_label="booking")
        reception.permissions.set(permissions.filter(codename__in=[
            "view_appointment", "view_payment", "view_doctor", "view_slot",
            "view_doctorschedule", "add_doctorschedule", "change_doctorschedule",
            "view_doctortimeoff", "add_doctortimeoff", "change_doctortimeoff",
        ]))
        doctor.permissions.set(permissions.filter(codename__in=["view_doctor", "view_slot"]))
        self.stdout.write(self.style.SUCCESS(
            "Clinic roles ready. Assign reception users to Clinic Reception; link each doctor login to Doctor.user and assign Clinic Doctor."
        ))
