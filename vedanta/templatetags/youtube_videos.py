"""Render cached public YouTube metadata without network calls during diagnosis rendering."""
import re
from django.core import signing
from django import template
from django.conf import settings
from .ui_language import translate_ui
from vedanta.youtube import cache, normalize, recommendation_identity

register = template.Library()
TREATMENT_GROUPS = ('Organic Treatment','Chemical Treatment','Treatment & Disease Management','Prevention & Best Practices')


@register.simple_tag
def youtube_recommendation_input(result):
    """Resolve recommendation inputs from the saved model result and detections."""
    result = result or {}
    disease = str(result.get('disease_name') or '').strip()
    boxes = result.get('bounding_boxes') or []
    if isinstance(boxes, dict):
        boxes = [boxes]
    for detection in boxes:
        if isinstance(detection, dict) and not disease:
            disease = str(detection.get('disease') or '').strip()

    candidates = [result.get('species')]
    candidates.extend(d.get('species') for d in boxes if isinstance(d, dict))
    candidates = [str(value).strip() for value in candidates if value]
    placeholders = {'crop', 'general crop', 'unknown', 'unknown crop', 'plant', 'none'}
    for candidate in candidates:
        if candidate.casefold() in placeholders:
            continue
        try:
            crop, normalized_disease, _ = normalize(candidate, disease, 'en')
            return {'crop': crop.title(), 'disease': normalized_disease.title(),
                    'scientific_name': str(result.get('scientific_name') or '').strip()}
        except ValueError:
            continue

    return {'crop': '', 'disease': disease,
            'scientific_name': str(result.get('scientific_name') or '').strip()}


@register.simple_tag
def youtube_crop_options():
    from vedanta.youtube import CROPS
    return [crop.title() for crop in CROPS]


@register.simple_tag(takes_context=True)
def cached_diagnosis_videos(context, result):
    try:
        request = context.get('request')
        language = getattr(request,'LANGUAGE_CODE',settings.LANGUAGE_CODE).split('-')[0]
        if language not in ('en','hi','gu'):
            language='en'
        inputs = youtube_recommendation_input(result)
        if not inputs['disease']:
            return None
        crop,disease,language=normalize(inputs['crop'],inputs['disease'],language)
        data=cache().get('videos:'+recommendation_identity(crop,disease,language,
                       scientific_name=inputs['scientific_name']))
        if not data or not data.get('videos'):
            return None
        groups={}
        for video in data['videos']:
            category=video['category']
            if data.get('recommendationFocus')=='treatment' and video.get('treatmentRelevant'):
                category=next((c for c in video['categories'] if c in TREATMENT_GROUPS),'Treatment & Disease Management')
            groups.setdefault(category,[]).append(video)
        ordered=sorted(groups,key=lambda c:TREATMENT_GROUPS.index(c) if c in TREATMENT_GROUPS else 99)
        notice=''
        if data.get('matchScope')=='general_care':
            notice=translate_ui('General healthy-plant care videos; the crop was not identified.')
        elif data.get('matchScope')=='general_condition':
            notice=translate_ui('General %(disease)s videos; crop was not identified.') % {'disease':data['disease']}
        elif data.get('matchScope')=='crop_management':
            notice=translate_ui('General %(crop)s disease-management videos; these are not specific to %(disease)s.') % {'crop':data['crop'],'disease':data['disease']}
        elif data.get('matchScope')=='broader_condition':
            notice=translate_ui('Related %(topic)s videos for %(crop)s; no exact video match for %(disease)s.') % {'topic':data['matchedDisease'],'crop':data['crop'],'disease':data['disease']}
        return {'groups':[(category,groups[category]) for category in ordered],'notice':notice,'export_token':signing.dumps(data,salt='diagnosis-report-videos',compress=True)}
    except Exception:
        # Optional cache failures never interrupt the saved diagnosis page.
        return None


@register.filter
def youtube_duration(value):
    match=re.fullmatch(r'PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?',str(value or ''))
    return ' '.join(number+unit for number,unit in zip(match.groups(),('h','m','s')) if number) if match else ''
