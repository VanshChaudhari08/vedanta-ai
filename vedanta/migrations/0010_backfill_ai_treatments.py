from django.db import migrations


def backfill(apps, schema_editor):
    Result = apps.get_model('vedanta', 'DetectionResult')
    Treatment = apps.get_model('vedanta', 'Treatment')
    alias = schema_editor.connection.alias
    fields = ('organic_treatment', 'chemical_treatment', 'prevention', 'application_guide', 'fertilizer')
    def text(value):
        return '\n'.join(str(item) for item in value) if isinstance(value, list) else str(value or '')
    for result in Result.objects.using(alias).filter(disease__isnull=False).iterator():
        data = result.analysis_json or {}
        if data.get('guidance_source') not in ('gemini_vision', 'groq_vision'):
            continue
        response = {field: data[field] for field in fields if field in data}
        Treatment.objects.using(alias).get_or_create(result_id=result.pk, defaults={
            'disease_id': result.disease_id, 'title': f'AI treatment for scan {result.session_id}',
            'response_json': response, 'organic_treatment': text(response.get('organic_treatment')),
            'chemical_treatment': text(response.get('chemical_treatment')),
            'preventive_measures': text(response.get('prevention')),
            'application_guide': text(response.get('application_guide')),
        })


class Migration(migrations.Migration):
    dependencies = [('vedanta', '0009_treatment_response_json_treatment_result')]
    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
