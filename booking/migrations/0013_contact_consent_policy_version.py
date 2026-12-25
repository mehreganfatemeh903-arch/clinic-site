from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("booking", "0012_contact_inquiry")]

    operations = [
        migrations.AddField(
            model_name="contactinquiry",
            name="consent_policy_version",
            field=models.CharField(blank=True, max_length=20),
        ),
    ]
