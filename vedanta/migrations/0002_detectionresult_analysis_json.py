from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("vedanta", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="detectionresult",
            name="analysis_json",
            field=models.JSONField(blank=True, default=dict, help_text="Image-specific diagnosis and Groq guidance"),
        ),
    ]
