"""Validated, isolated uploads and atomic scan persistence."""
import logging
import tempfile
import warnings
import base64
import json
from pathlib import Path
from PIL import Image, UnidentifiedImageError
from django.db import transaction
from django.http import JsonResponse, StreamingHttpResponse
from django.http.response import HttpResponseBase
from django.utils import translation
from django.shortcuts import render, redirect
from django.template.loader import render_to_string
from .models import UserPreferences, PlatformSettings, DetectionSession, DetectionResult, PlantSpecies, Disease, AIModel, DiagnosticReport
from .private_uploads import upload_root, publish_images, remove_images
from .treatments import save_ai_treatment, without_treatment
from .templatetags.ui_language import translate_ui as ui


def upload_error(request, message, status):
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'success': False, 'error': ui(message)}, status=status)
    return render(request, 'user/detect.html', {'error': ui(message)}, status=status)


def validate_image(path):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(path) as image:
                if image.format not in ('JPEG', 'PNG', 'WEBP') or image.width * image.height > 16000000:
                    raise ValueError('Unsupported image')
                extension = {'JPEG': '.jpg', 'PNG': '.png', 'WEBP': '.webp'}[image.format]
                image.load()
                return extension
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ValueError('Choose a valid JPG, PNG or WEBP image with no more than 16 million pixels.') from None


def detect(request, analyze):
    if request.method == 'GET':
        return render(request, 'user/detect.html')
    if request.method != 'POST':
        from django.http import HttpResponseNotAllowed
        return HttpResponseNotAllowed(['GET', 'POST'])
    leaf = request.FILES.get('leaf_image') or request.FILES.get('file')
    if not leaf:
        return upload_error(request, 'Please select or capture a plant leaf image before running AI analysis.', 400)
    config = getattr(request, 'platform_settings', None) or PlatformSettings()
    if leaf.size > config.max_upload_bytes:
        return upload_error(request, ui('Choose an image no larger than %(limit)s MB.') % {'limit': config.max_upload_mb}, 413)
    retain = UserPreferences.objects.filter(user=request.user).values_list('retain_images', flat=True).first()
    retain = True if retain is None else retain
    streaming = request.headers.get('X-Scan-Progress') == '1' and request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    events = process_scan(request, analyze, leaf, retain, save_session=not streaming)
    if not streaming:
        try:
            for event in events:
                if isinstance(event, HttpResponseBase):
                    return event
        finally:
            events.close()
    language = translation.get_language()
    def stream_events():
        try:
            with translation.override(language):
                for event in events:
                    if isinstance(event, HttpResponseBase):
                        payload = json.loads(event.content)
                        payload['type'] = 'result' if event.status_code < 400 else 'error'
                        if event.status_code < 400:
                            yield json.dumps({'type': 'progress', 'percent': 100, 'message': ui('Scan ready')}) + '\n' + json.dumps(payload) + '\n'
                        else:
                            yield json.dumps(payload) + '\n'
                    else:
                        yield json.dumps(event) + '\n'
        finally:
            events.close()
    response = StreamingHttpResponse(stream_events(), content_type='application/x-ndjson')
    response['Cache-Control'] = 'private, no-store'
    response['X-Accel-Buffering'] = 'no'
    response['X-Robots-Tag'] = 'noindex, nofollow'
    return response


def progress(percent, message):
    return {'type': 'progress', 'percent': percent, 'message': ui(message)}


def process_scan(request, analyze, leaf, retain, *, save_session=True):
    yield progress(0, 'Starting scan...')
    published = []
    try:
        temporary = upload_root() / 'temp'
        temporary.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='scan-', dir=temporary) as folder:
            source = Path(folder) / 'input'
            with source.open('wb') as stream:
                for chunk in leaf.chunks():
                    stream.write(chunk)
            yield progress(20, 'Image received')
            try:
                extension = validate_image(source)
            except ValueError as error:
                yield upload_error(request, str(error), 400)
                return
            source = source.rename(source.with_suffix(extension))
            artifacts = Path(folder) / 'artifacts'
            yield progress(40, 'Analyzing leaf...')
            data = analyze(str(source), target_crop=request.POST.get('crop', 'auto').strip().lower(),
                           include_guidance=not retain, artifact_dir=artifacts)
            yield progress(60, 'Analysis complete')
            data['images_retained'] = retain
            if retain:
                published = publish_images(data, artifacts)
            else:
                # Return the preview in this response only; never publish it or
                # put private scan content into database-backed sessions.
                preview = (artifacts / 'annotated' / Path(data.get('annotated_image_path', '')).name).resolve()
                if preview.is_relative_to(artifacts.resolve()) and preview.is_file():
                    mime = {'.png': 'image/png', '.webp': 'image/webp'}.get(preview.suffix.lower(), 'image/jpeg')
                    data['annotated_image_path'] = 'data:' + mime + ';base64,' + base64.b64encode(preview.read_bytes()).decode('ascii')
                else:
                    data['annotated_image_path'] = ''
                data['original_image_path'] = ''
                data['private_scan'] = True
                from .guidance_localization import localized_guidance
                context = {'result_data': localized_guidance(data, cache_results=False), 'private_scan': True,
                           'guidance_url': '', 'report_export_url': ''}
                yield progress(80, 'Preparing result...')
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    response = JsonResponse({'success': True, 'private_scan': True,
                        'html': render_to_string('user/private_result.html', context, request=request)})
                else:
                    response = render(request, 'user/result.html', context)
                response['Cache-Control'] = 'private, no-store'
                response['X-Robots-Tag'] = 'noindex, nofollow'
                yield response
                return
            with transaction.atomic():
                scan = DetectionSession.objects.create(user=request.user, input_type='Image',
                    image_path=data['annotated_image_path'], status='Completed')
                species, _ = PlantSpecies.objects.get_or_create(common_name=data.get('species', 'Crop'))
                disease, _ = Disease.objects.get_or_create(species=species, disease_name=data['disease_name'],
                    defaults={'scientific_name': data.get('scientific_name', 'Unconfirmed'),
                              'symptoms': '\n'.join(data.get('symptoms', []))})
                model_name = data.get('detecting_model')
                model = AIModel.objects.filter(model_name__iexact=model_name).first() if model_name else None
                data['model_name'] = model.model_name if model else (model_name or 'Vedanta AI Multi-Model Vision')
                result = DetectionResult.objects.create(session=scan, disease=disease, model=model,
                    severity=data.get('severity', 'Unknown'), confidence_score=data['confidence_score'],
                    affected_percentage=data['affected_percentage'], analysis_json=data)
                if save_ai_treatment(result, data):
                    result.analysis_json = without_treatment(data)
                    result.save(update_fields=['analysis_json'])
                DiagnosticReport.objects.create(result=result, user=request.user)
            # Streamed results are opened by their owned database ID. Session
            # middleware has already run when a streaming body is consumed.
            if save_session:
                request.session['last_result'] = data
                request.session['last_session_id'] = scan.pk
                saved = request.session.get('image_analysis_results', {})
                saved[str(scan.pk)] = data
                request.session['image_analysis_results'] = saved
            yield progress(80, 'Preparing result...')
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                yield JsonResponse({'success': True, 'session_id': scan.pk,
                    'redirect_url': f'/user/result/?session_id={scan.pk}', 'result': data})
            else:
                yield redirect(f'/user/result/?session_id={scan.pk}')
    except Exception:
        logging.getLogger(__name__).exception('Scan processing or persistence failed')
        remove_images(published)
        yield upload_error(request, 'The scan could not be completed. Please try again.', 503)
