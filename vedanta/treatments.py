"""Store AI-generated care separately for each scan."""
from copy import deepcopy
from .models import Treatment

CARE_FIELDS = ('organic_treatment', 'chemical_treatment', 'prevention', 'application_guide', 'fertilizer')


def save_ai_treatment(result, analysis):
    if analysis.get('guidance_source') not in ('gemini_vision', 'groq_vision') or not result.disease_id:
        return False
    response = {key: deepcopy(analysis[key]) for key in CARE_FIELDS if key in analysis}
    if not response:
        return Treatment.objects.filter(result_id=result.pk).exists()
    Treatment.objects.update_or_create(result=result, defaults={
        'disease_id': result.disease_id, 'title': f'AI treatment for scan {result.session_id}',
        'response_json': response,
    })
    return True


def treatment_guidance(result, analysis=None):
    data = deepcopy(result.analysis_json if analysis is None else analysis) or {}
    if result.severity:
        data['severity'] = result.severity
    record = Treatment.objects.filter(result_id=result.pk).first()
    if record:
        data.update(record.response_json)
    return data


def without_treatment(analysis):
    data = deepcopy(analysis or {})
    for field in CARE_FIELDS:
        data.pop(field, None)
    return data
