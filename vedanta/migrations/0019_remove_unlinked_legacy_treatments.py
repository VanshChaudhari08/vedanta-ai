from django.db import migrations


def remove_legacy(apps, schema_editor):
    Treatment = apps.get_model('vedanta', 'Treatment')
    Treatment.objects.using(schema_editor.connection.alias).filter(result__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [('vedanta', '0018_remove_detectionresult_bounding_box_json_and_more')]
    operations = [migrations.RunPython(remove_legacy, migrations.RunPython.noop)]
