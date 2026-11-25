from django.conf import settings
from django.db import migrations, models
from django.db.models.functions import Lower, Trim


def constraint():
    # Django allows blank email for technical accounts; only populated emails identify a login.
    return models.UniqueConstraint(Lower(Trim('email')), condition=~models.Q(email=''), name='auth_user_unique_login_email')


def add_unique_email(apps, schema_editor):
    app_label, name = settings.AUTH_USER_MODEL.split('.')
    User = apps.get_model(app_label, name)
    alias = schema_editor.connection.alias
    duplicates = list(User.objects.using(alias).exclude(email='').annotate(
        normalized=Lower(Trim('email'))).values('normalized').annotate(n=models.Count('pk')).filter(n__gt=1))
    if duplicates:
        raise RuntimeError('Duplicate login emails must be resolved before enforcing uniqueness. No accounts have been merged or deleted.')
    for user in User.objects.using(alias).exclude(email='').iterator():
        User.objects.using(alias).filter(pk=user.pk).update(email=user.email.strip().lower())
    schema_editor.add_constraint(User, constraint())


def remove_unique_email(apps, schema_editor):
    app_label, name = settings.AUTH_USER_MODEL.split('.')
    schema_editor.remove_constraint(apps.get_model(app_label, name), constraint())


class Migration(migrations.Migration):
    dependencies = [('vedanta', '0016_normalize_treatment_and_validation')]
    operations = [migrations.RunPython(add_unique_email, remove_unique_email)]
