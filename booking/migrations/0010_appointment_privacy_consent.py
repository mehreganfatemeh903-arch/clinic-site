from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("booking", "0009_refund_audit_actions")]

    operations = [
        migrations.AddField(model_name="appointment", name="privacy_consent_at", field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="appointment", name="privacy_policy_version", field=models.CharField(blank=True, max_length=20)),
    ]
