import django.core.validators
from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('vedanta', '0015_migrate_scan_treatments_and_severity')]
    operations = [
        migrations.RemoveField(
            model_name='disease',
            name='severity_level',
        ),
        migrations.RemoveField(
            model_name='treatment',
            name='application_guide',
        ),
        migrations.RemoveField(
            model_name='treatment',
            name='chemical_treatment',
        ),
        migrations.RemoveField(
            model_name='treatment',
            name='organic_treatment',
        ),
        migrations.RemoveField(
            model_name='treatment',
            name='preventive_measures',
        ),
        migrations.AlterField(
            model_name='aimodel',
            name='accuracy_score',
            field=models.FloatField(default=0.0, validators=[django.core.validators.MinValueValidator(0), django.core.validators.MaxValueValidator(100)]),
        ),
        migrations.AlterField(
            model_name='detectionresult',
            name='affected_percentage',
            field=models.FloatField(default=0.0, help_text='Percentage of leaf area affected', validators=[django.core.validators.MinValueValidator(0), django.core.validators.MaxValueValidator(100)]),
        ),
        migrations.AlterField(
            model_name='detectionresult',
            name='confidence_score',
            field=models.FloatField(help_text='Confidence percentage between 0 and 100', validators=[django.core.validators.MinValueValidator(0), django.core.validators.MaxValueValidator(100)]),
        ),
        migrations.AlterField(
            model_name='feedback',
            name='rating',
            field=models.PositiveSmallIntegerField(default=5, validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(5)]),
        ),
        migrations.AddConstraint(
            model_name='aimodel',
            constraint=models.CheckConstraint(check=models.Q(('accuracy_score__gte', 0), ('accuracy_score__lte', 100)), name='ai_accuracy_0_100'),
        ),
        migrations.AddConstraint(
            model_name='detectionresult',
            constraint=models.CheckConstraint(check=models.Q(('confidence_score__gte', 0), ('confidence_score__lte', 100)), name='confidence_0_100'),
        ),
        migrations.AddConstraint(
            model_name='detectionresult',
            constraint=models.CheckConstraint(check=models.Q(('affected_percentage__gte', 0), ('affected_percentage__lte', 100)), name='affected_0_100'),
        ),
        migrations.AddConstraint(
            model_name='feedback',
            constraint=models.CheckConstraint(check=models.Q(('rating__gte', 1), ('rating__lte', 5)), name='feedback_rating_1_5'),
        ),
    ]
