"""Private scan artifacts, ownership checks and transactional file cleanup."""
import logging
import re
from pathlib import Path
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET


def upload_root():
    return Path(getattr(settings, 'PRIVATE_UPLOAD_ROOT', Path(settings.BASE_DIR) / '.private/uploads')).resolve()


def image_path(url, kind=None):
    if not isinstance(url, str):
        raise ValueError('Invalid image reference')
    match = re.fullmatch(r'/scan-images/(original|annotated)/([A-Za-z0-9_-]+\.(?:jpg|jpeg|png|webp))', url)
    if not match or (kind and match[1] != kind):
        raise ValueError('Invalid image reference')
    path = (upload_root() / match[1] / match[2]).resolve()
    if not path.is_relative_to(upload_root()):
        raise ValueError('Invalid image reference')
    return path


def scan_images(scans):
    paths = set()
    for scan in scans.select_related('result'):
        values = [scan.image_path]
        if hasattr(scan, 'result'):
            data = scan.result.analysis_json or {}
            values.extend(data.get(key) for key in ('original_image_path', 'annotated_image_path'))
        paths.update(value for value in values if isinstance(value, str) and value)
    return paths


def remove_images(urls):
    from .models import DetectionSession
    for url in urls:
        try:
            path = image_path(url)
        except ValueError:
            continue
        if DetectionSession.objects.filter(Q(image_path=url) | Q(result__analysis_json__original_image_path=url)
                                           | Q(result__analysis_json__annotated_image_path=url)).exists():
            continue
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logging.getLogger(__name__).warning('Unable to remove an unreferenced scan image')


def delete_images_after_commit(urls):
    transaction.on_commit(lambda: remove_images(urls))


def publish_images(data, staging):
    published = []
    try:
        for field, kind in (('original_image_path', 'original'), ('annotated_image_path', 'annotated')):
            target = image_path(data[field], kind=kind)
            source = Path(staging) / kind / target.name
            if not source.is_file() or target.exists():
                raise ValueError('Missing or conflicting scan artifact')
            target.parent.mkdir(parents=True, exist_ok=True)
            source.rename(target)
            published.append(data[field])
        return published
    except Exception:
        remove_images(published)
        raise


@never_cache
@require_GET
def scan_image(request, kind, filename):
    from .models import DetectionSession
    if not request.user.is_authenticated or not request.user.is_active:
        return redirect('/login/')
    url = f'/scan-images/{kind}/{filename}'
    try:
        path = image_path(url, kind=kind)
    except ValueError:
        raise Http404
    scans = DetectionSession.objects.filter(Q(image_path=url) | Q(result__analysis_json__original_image_path=url)
                                           | Q(result__analysis_json__annotated_image_path=url))
    if not (request.user.is_staff and kind == 'annotated'):
        scans = scans.filter(user=request.user)
    if not scans.exists():
        raise Http404
    try:
        response = FileResponse(path.open('rb'), content_type={'jpg': 'image/jpeg', 'jpeg': 'image/jpeg',
                                'png': 'image/png', 'webp': 'image/webp'}[path.suffix[1:]])
    except OSError:
        raise Http404
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    return response
