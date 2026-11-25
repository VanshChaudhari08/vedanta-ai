"""Move legacy public uploads outside static storage and update their references."""
import hashlib
import shutil
from pathlib import Path
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from vedanta.models import DetectionSession, DetectionResult
from vedanta.private_uploads import upload_root


def rewrite(value):
    if isinstance(value, str) and value.startswith('/static/uploads/'):
        return '/scan-images/' + value[len('/static/uploads/'):]
    if isinstance(value, dict):
        return {key: rewrite(item) for key, item in value.items()}
    if isinstance(value, list):
        return [rewrite(item) for item in value]
    return value


class Command(BaseCommand):
    help = 'Privatize legacy scan images; safe to rerun after an interrupted migration.'

    def handle(self, *args, **options):
        base = Path(settings.BASE_DIR).resolve()
        source = (base / 'static/uploads').resolve()
        destination = upload_root()
        if not source.is_relative_to(base) or source == destination or source.is_relative_to(destination) or destination.is_relative_to(source):
            raise CommandError('Unsafe upload migration paths')
        copied = []
        for file in source.rglob('*') if source.exists() else []:
            if not file.is_file():
                continue
            if not file.resolve().is_relative_to(source):
                raise CommandError('Legacy uploads contain a symlink outside the upload directory')
            target = (destination / file.relative_to(source)).resolve()
            if not target.is_relative_to(destination):
                raise CommandError('Unsafe destination path')
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                if hashlib.sha256(target.read_bytes()).digest() != hashlib.sha256(file.read_bytes()).digest():
                    raise CommandError('A different private upload already exists; no files were overwritten')
            else:
                shutil.copy2(file, target)
            copied.append(file)
        with transaction.atomic():
            for scan in DetectionSession.objects.all().iterator():
                path = rewrite(scan.image_path)
                if path != scan.image_path:
                    DetectionSession.objects.filter(pk=scan.pk).update(image_path=path)
            for result in DetectionResult.objects.all().iterator():
                data = rewrite(result.analysis_json)
                if data != result.analysis_json:
                    DetectionResult.objects.filter(pk=result.pk).update(analysis_json=data)
        # Delete public copies only after private copies and database references are ready.
        for file in copied:
            file.unlink()
        self.stdout.write(self.style.SUCCESS(f'Privatized {len(copied)} upload files.'))
