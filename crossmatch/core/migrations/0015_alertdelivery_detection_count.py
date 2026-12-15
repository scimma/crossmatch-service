from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0014_catalog_url_health'),
    ]

    operations = [
        migrations.AddField(
            model_name='alertdelivery',
            name='detection_count',
            field=models.IntegerField(null=True),
        ),
    ]
