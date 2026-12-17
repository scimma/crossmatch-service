from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0015_alertdelivery_detection_count'),
    ]

    operations = [
        migrations.AddField(
            model_name='catalogurlhealth',
            name='last_failure_at',
            field=models.DateTimeField(null=True),
        ),
    ]
