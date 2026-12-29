from django.db import migrations, models
import django.db.models.deletion


def allocate_unambiguous_legacy_payments(apps, schema_editor):
    PatientInvoice = apps.get_model("booking", "PatientInvoice")
    Payment = apps.get_model("booking", "Payment")
    db = schema_editor.connection.alias
    for invoice in PatientInvoice.objects.using(db).all().iterator():
        payments = Payment.objects.using(db).filter(
            appointment_id=invoice.appointment_id, invoice__isnull=True
        )
        total = sum(payments.values_list("amount", flat=True))
        if total <= invoice.total:
            payments.update(invoice_id=invoice.pk)


class Migration(migrations.Migration):
    dependencies = [("booking", "0013_contact_consent_policy_version")]
    operations = [
        migrations.AddField(
            model_name="payment",
            name="invoice",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="payments", to="booking.patientinvoice",
            ),
        ),
        migrations.AddField(
            model_name="payment",
            name="provider",
            field=models.CharField(default="manual", max_length=16),
        ),
        migrations.AddField(
            model_name="payment",
            name="authority",
            field=models.CharField(blank=True, max_length=64, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="payment",
            name="gateway_ref",
            field=models.CharField(blank=True, max_length=80),
        ),
        migrations.AddField(
            model_name="payment",
            name="gateway_code",
            field=models.IntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="payment",
            name="gateway_verified_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RunPython(allocate_unambiguous_legacy_payments, migrations.RunPython.noop),
    ]
