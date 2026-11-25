"""YouTube metadata recommendations. No images, identities or guidance sent upstream."""
import hashlib
import json
import logging
import re
import socket
import time
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

from django.conf import settings
from .youtube_cache import YouTubeCache
from django.http import JsonResponse
from django.views.decorators.http import require_GET

log = logging.getLogger(__name__)
CROPS = {
    'bell pepper': ('bell pepper', 'pepper bell', 'capsicum', 'sweet pepper', 'शिमला मिर्च', 'કેપ્સિકમ'),
    **{c: (c,) for c in ('tomato', 'potato', 'apple', 'banana', 'blueberry', 'cauliflower',
       'cherry', 'chilli', 'corn', 'grape', 'groundnut', 'orange', 'peach', 'radish',
       'raspberry', 'soybean', 'squash', 'strawberry')},
}
for crop, hi, gu in [('tomato','टमाटर','ટામેટા'), ('potato','आलू','બટાકા'),
                     ('apple','सेब','સફરજન'), ('banana','केला','કેળા')]:
    CROPS[crop] += (hi, gu)
# Same crops under common agricultural names; do not cross-map different crops.
for crop, aliases in {
    'groundnut': ('peanut', 'peanuts'), 'corn': ('maize',),
    'soybean': ('soyabean', 'soya bean'), 'bell pepper': ('pepper',),
    'cotton': ('cotton',), 'tea': ('tea',), 'wheat': ('wheat',),
}.items():
    CROPS[crop] = CROPS.get(crop, ()) + aliases

DISEASE_ALIASES = {
    # YouTube metadata commonly calls this tomato disease "leaf mold" or
    # "leaf mould"; keep the spelling variant tied to the same condition.
    'leaf mold': ('leaf mold', 'leaf mould'),
    'rust': ('rust', 'apple rust', 'cedar apple rust', '\u0930\u0924\u0941\u0906', '\u0a95\u0abe\u0a9f'),
    'leaf rust': ('leaf rust', 'rust', '\u0930\u0924\u0941\u0906', '\u0a95\u0abe\u0a9f'),
    'bacterial spot': ('bacterial spot', 'bacterial spots', 'bacterial leaf spot', 'बैक्टीरियल स्पॉट', 'બેક્ટેરિયલ સ્પોટ'),
    'early blight': ('early blight', 'अगेती झुलसा', 'વહેલો કરમાવો'),
    'late blight': ('late blight', 'पछेती झुलसा', 'મોડો કરમાવો'),
    'scab': ('scab', 'स्कैब', 'સ્કેબ'),
    'late leaf spot': ('late leaf spot', 'late leafspot', 'late tikka'),
    'early leaf spot': ('early leaf spot', 'early leafspot', 'early tikka'),
    'septoria leaf spot': ('septoria leaf spot', 'septoria leafspot', 'septoria'),
    'gray leaf spot': ('gray leaf spot', 'grey leaf spot'),
    'panama disease': ('panama disease', 'fusarium wilt', 'पनामा रोग', 'પનામા રોગ'),
}
# Search metadata often says peppers rather than the model label Bell Pepper.
MATCH_CROPS = {**CROPS, 'bell pepper': CROPS['bell pepper'] + ('pepper', 'peppers', 'bell peppers', 'sweet peppers')}

CATEGORIES = {
    'Disease Identification & Symptoms': ('identification', 'symptom', 'diagnos', 'identify', 'लक्षण', 'લક્ષણ'),
    'Organic Treatment': ('organic', 'cultural control', 'non chemical', 'biological', 'जैविक', 'જૈવિક'),
    'Chemical Treatment': ('fungicide', 'pesticide', 'chemical control', 'bactericide', 'रासायनिक', 'રાસાયણિક'),
    'Fertilizer & Nutrition': ('nutrition', 'fertili', 'soil health', 'nutrient', 'पोषण', 'પોષણ'),
    'Prevention & Best Practices': ('prevention', 'hygiene', 'management', 'crop care', 'watering', 'रोकथाम', 'પ્રબંધન', 'સંભાળ'),
}

# Metadata intent signals, not generated pesticide advice or proof of efficacy.
TREATMENT_TERMS = ('treat', 'management', 'control', 'remedy', 'remedies', 'prevent',
                   'fungicide', 'bactericide', 'cultural practice',
                   '\u0909\u092a\u091a\u093e\u0930', '\u0928\u093f\u092f\u0902\u0924\u094d\u0930\u0923',
                   '\u0a89\u0aaa\u0a9a\u0abe\u0ab0', '\u0aa8\u0abf\u0aaf\u0a82\u0aa4\u0acd\u0ab0\u0aa3')

class YouTubeError(Exception):
    def __init__(self, code, status=503):
        self.code, self.status = code, status


def cache():
    return YouTubeCache()


def clean(value):
    text = re.sub(r'\s+', ' ', re.sub(r'[_-]+', ' ', unicodedata.normalize('NFKC', value))).strip().lower()
    return re.sub(r'\bleafspot\b', 'leaf spot', text)


def contains(text, phrase):
    return bool(re.search(r'(?<!\w)' + re.escape(phrase) + r'(?!\w)', text))


def normalize(crop, disease, language):
    if disease is None or len(str(disease)) > 120:
        log.warning('YouTube recommendation validation failed: crop=%r disease=%r reason=missing_or_too_long', crop, disease)
        raise ValueError('A predicted disease or condition is required (maximum 120 characters).')
    if crop is not None and len(str(crop)) > 80:
        log.warning('YouTube recommendation validation failed: crop=%r disease=%r reason=crop_too_long', crop, disease)
        raise ValueError('Crop name must be at most 80 characters.')
    if language not in ('en', 'hi', 'gu'):
        raise ValueError('Supported languages: en, hi, gu.')
    crop = clean(str(crop or ''))
    disease = clean(str(disease or ''))
    supplied_crop = crop
    crop = next((c for c, aliases in CROPS.items() if crop in aliases), '')
    if not crop and supplied_crop in ('general plant', 'crop', 'general crop', 'unknown', 'unknown crop', 'plant', 'none') and 'healthy' in disease:
        crop = 'general plant'
    if not crop and supplied_crop not in ('', 'crop','general crop','unknown','unknown crop','plant','general plant','none'):
        log.warning('YouTube recommendation validation failed: crop=%r disease=%r reason=unrecognized_crop', supplied_crop, disease)
        raise ValueError('A recognized crop is required for relevant recommendations.')
    for alias in sorted(CROPS.get(crop, ()), key=len, reverse=True):
        disease = re.sub(r'(?<!\w)' + re.escape(alias) + r'(?!\w)', '', disease).strip()
    disease = clean(disease)
    # Dataset labels append the affected organ, e.g. Apple Rust Leaf.
    # Remove that suffix without changing condition names such as leaf spot.
    disease = re.sub(r'\s+(?:leaf|leaves)$', '', disease).strip()
    if not disease or any(x in disease for x in ('unknown', 'inconclusive', 'unconfirmed', 'no leaf')):
        log.warning('YouTube recommendation validation failed: crop=%r disease=%r reason=missing_or_inconclusive_disease', crop or 'unknown', disease)
        raise ValueError('No sufficiently specific predicted condition is available.')
    if not all(c.isalnum() or c.isspace() or unicodedata.category(c).startswith('M') or c in '()' for c in disease):
        raise ValueError('Invalid condition name.')
    return crop, disease, language


def normalize_scientific_name(value):
    """Keep an optional pathogen search hint to plain scientific-name text."""
    if not value:
        return ''
    if len(str(value)) > 120:
        raise ValueError('Scientific name must be at most 120 characters.')
    value = clean(str(value))
    if value in {'unknown', 'unconfirmed', 'not identified', 'not applicable', 'none'}:
        return ''
    if not all(c.isalnum() or c.isspace() or unicodedata.category(c).startswith('M') or c in '.-()' for c in value):
        raise ValueError('Invalid scientific name.')
    return value


def parse_search(search, selected_crop='', language='en'):
    if not search or len(search) > 160:
        raise ValueError('Enter a crop and condition, for example Apple rust (maximum 160 characters).')
    text = clean(search)
    if not all(c.isalnum() or c.isspace() or c in '()' for c in text):
        raise ValueError('Use a crop and condition name without search operators.')
    matches = {crop for crop, aliases in CROPS.items() if any(contains(text, a) for a in aliases)}
    if len(matches) > 1:
        raise ValueError('Search for one crop at a time.')
    crop = next(iter(matches), selected_crop)
    if selected_crop and crop and normalize(selected_crop, 'healthy', language)[0] != crop:
        raise ValueError('The crop in your search differs from the selected crop.')
    if not crop:
        raise ValueError('Include a crop name, for example Apple rust.')
    crop = normalize(crop, 'healthy', language)[0]
    for alias in sorted(CROPS[crop], key=len, reverse=True):
        text = re.sub(r'(?<!\w)' + re.escape(alias) + r'(?!\w)', '', text)
    text = re.sub(r'\b(?:videos?|treatments?|management|control|care|prevention|organic|chemical|symptoms?|identification|how|to|for|on|in|of)\b', ' ', text)
    text = clean(text)
    if text in ('', 'disease', 'plant', 'plant disease'):
        text = 'healthy'
    return normalize(crop, text, language)


def api(resource, params):
    key = settings.YOUTUBE_API_KEY
    if not key:
        raise YouTubeError('not_configured')
    # Header keeps the credential out of URLs and ordinary proxy access logs.
    request = Request('https://www.googleapis.com/youtube/v3/' + resource + '?' + urlencode(params),
                      headers={'X-Goog-Api-Key': key, 'Accept': 'application/json'})
    for attempt in range(2):
        try:
            with urlopen(request, timeout=settings.YOUTUBE_TIMEOUT_SECONDS) as response:
                return json.load(response)
        except HTTPError as exc:
            if resource != 'search' and exc.code >= 500 and attempt == 0:
                continue
            try:
                reason = json.loads(exc.read()).get('error', {}).get('errors', [{}])[0].get('reason', '')
            except (ValueError, IndexError, AttributeError):
                reason = ''
            code = {'quotaExceeded': 'quota_exceeded', 'dailyLimitExceeded': 'quota_exceeded',
                    'keyInvalid': 'invalid_credentials', 'accessNotConfigured': 'api_disabled',
                    'ipRefererBlocked': 'access_denied'}.get(reason, 'invalid_credentials' if exc.code == 400 else 'service_unavailable')
            raise YouTubeError(code) from None
        except (URLError, TimeoutError, socket.timeout, OSError):
            # Do not retry timeouts: the search may already have consumed quota.
            raise YouTubeError('network_timeout') from None
        except (ValueError, TypeError):
            raise YouTubeError('service_unavailable') from None


def broader_condition(disease):
    # For these model label variants, offer a broader Rust topic explicitly.
    # Keep the original diagnosis label; never claim an exact subtype match.
    return 'rust' if disease in ('early rust', 'late rust') else None


def query(crop, disease, language, alternative=False, scientific_name=''):
    healthy = 'healthy' in disease
    topic = {'en': 'crop care soil nutrition disease prevention' if healthy else 'treatment management prevention',
             'hi': 'फसल देखभाल पोषण रोकथाम' if healthy else 'रोग पहचान लक्षण प्रबंधन रोकथाम',
             'gu': 'પાક સંભાળ પોષણ' if healthy else 'રોગ ઓળખ લક્ષણ નિયંત્રણ'}[language]
    if alternative and language == 'en' and not healthy:
        topic = 'organic treatment disease control'
    aliases = CROPS.get(crop, ('plant',))
    crop_term = aliases[0] if language == 'en' else next((a for a in aliases if any(('\u0900' <= c <= '\u097f') if language == 'hi' else ('\u0a80' <= c <= '\u0aff') for c in a)), crop)
    if alternative and language == 'en':
        crop_term = {'bell pepper':'pepper', 'groundnut':'peanut', 'corn':'maize'}.get(crop, crop_term)
    ds = DISEASE_ALIASES.get(disease, (disease,))
    disease_term = '' if healthy else (ds[0] if language == 'en' else ds[-2 if language == 'hi' and len(ds) > 1 else -1])
    # Panama's extra English alias is not a translation.
    if disease == 'panama disease' and language != 'en':
        disease_term = ds[2 if language == 'hi' else 3]
    if not crop and not healthy:
        if alternative and scientific_name:
            return f'{scientific_name} {disease_term} bacterial plant disease treatment'.strip()
        topic = 'disease management' if alternative else 'disease symptoms treatment'
        return f'{disease_term} {topic}'.strip()
    if not crop and healthy:
        return 'plant disease symptoms treatment' if not alternative else 'plant disease management'
    if alternative and not healthy and 'disease' not in disease_term:
        disease_term += ' disease'
    return f'{crop_term} {disease_term} {topic}'.strip()


def rank(items, crop, disease, language, newest=False, search_context=None, treatment_focus=False, disease_terms=()):
    healthy = 'healthy' in disease or bool(search_context and 'healthy' in search_context['intent'])
    output = {}
    trusted = set(settings.YOUTUBE_EDUCATIONAL_CHANNEL_IDS)
    for item in items:
        vid = item.get('id', '')
        snippet, status = item.get('snippet', {}), item.get('status', {})
        if not re.fullmatch(r'[\w-]{11}', vid, flags=re.ASCII) or status.get('privacyStatus') != 'public' or not status.get('embeddable'):
            continue
        if status.get('uploadStatus') != 'processed' or item.get('contentDetails', {}).get('regionRestriction'):
            continue
        title = clean(snippet.get('title', ''))
        if re.search(r'research ?award|best researcher|subscribe to win|\b(?:gaming|gameplay|casino|twitch|streamer|gamer|metformin|diabetes|pills|allergy|allergies|ar101|clinical trial)\b', title):
            continue
        text = title + ' ' + clean(snippet.get('description', ''))
        # Peanut and Rust can also mean a streamer/game or food/medical topic.
        # Require plant-health context instead of trusting word overlap alone.
        general_disease_match = not crop and any(
            contains(text, alias) for alias in
            tuple(DISEASE_ALIASES.get(disease, (disease,)) if disease else ()) + tuple(disease_terms))
        if not healthy and not general_disease_match and not re.search(r'\b(?:plant|plants|leaf|leaves|crop|crops|farm|farming|agriculture|agricultural|garden|gardening|disease|diseases|fungicide|fungal|pathology|pathogen|pathogens)\b', text):
            continue
        if search_context is not None:
            from .video_search import SEARCH_CROPS
            crop_match = lambda value: any(contains(value,a) or contains(value,a+'s') for a in SEARCH_CROPS.get(crop, ()))
            plant_match = crop_match(text) if crop else any(
                contains(text,a) or contains(text,a+'s') for ds in SEARCH_CROPS.values() for a in ds)
            plant_match = plant_match or (not crop and bool(re.search(r'\b(?:plant|crop|leaf|leaves)\b',text)))
            if not plant_match or re.search(r'\b(?:metformin|diabetes|human|patient|cancer|blood sugar)\b',title):
                continue
            if crop and not crop_match(title) and any(c != crop and any(contains(title,a) for a in ds) for c,ds in SEARCH_CROPS.items()):
                continue
            if crop == 'bell pepper' and re.search(r'black pepper|peppercorn|\bchili\b|\bchilli\b',title):
                continue
            aliases = DISEASE_ALIASES.get(disease,(disease,)) if disease else ()
            if disease and not any(contains(text,a) for a in aliases):
                continue
            if disease and not any(contains(title,a) for a in aliases) and any(
                    d != disease and not set(ds).intersection(aliases) and any(contains(title,a) for a in ds)
                    for d,ds in DISEASE_ALIASES.items()):
                continue
            if not disease and not re.search(r'\b(?:diseases?|blight|rust|scab|mildew|wilt|spot|rot|virus|anthracnose)\b',text):
                continue
        elif not crop and not newest:
            aliases = tuple(DISEASE_ALIASES.get(disease, (disease,)) if disease else ()) + tuple(disease_terms)
            if not aliases or not any(contains(text, a) for a in aliases):
                continue
            if re.search(r'\b(?:metformin|diabetes|human|patient|cancer|blood sugar|medical|clinical)\b', title):
                continue
            plant_context = bool(re.search(r'\b(?:plant|plants|leaf|leaves|crop|crops|farm|farming|agriculture|agricultural|garden|gardening|fungicide|pathology|pathogen)\b', text))
            if not plant_context and not re.search(r'\b(?:symptom|treat|treatment|management|disease|control|prevention)\b', title):
                continue
            if disease and not any(contains(title, a) for a in aliases) and any(
                    d != disease and any(contains(title, a) for a in ds)
                    for d, ds in DISEASE_ALIASES.items()):
                continue
        elif crop == 'general plant' and healthy:
            if not re.search(r'\b(?:plants?|leaves|leaf|garden|gardening|soil|watering)\b',text):
                continue
            aliases = ()
        elif newest:
            if re.search(r'\b(?:metformin|diabetes|diabetic|human|patient|cancer|blood sugar|heart disease|medicinal herbs)\b', title):
                continue
            plant_match = any(contains(text, a) or contains(text, a + 's')
                              for aliases in MATCH_CROPS.values() for a in aliases)
            plant_match = plant_match or bool(re.search(r'\b(?:plant|crop|leaf|leaves)\b', text))
            disease_match = bool(re.search(r'\b(?:disease|blight|rust|scab|mildew|wilt|leaf spot|leaf curl|root rot|bacterial spot|anthracnose)\b', text))
            if not plant_match or not disease_match:
                continue
            aliases = ()
        else:
            if not any(contains(text, a) or contains(text, a + 's') for a in MATCH_CROPS[crop]):
                continue
            # Multi-crop educational videos are useful when the target crop is named
            # in the title too; a different crop title with a passing description mention is not.
            crop_in_title = any(contains(title, a) or contains(title, a + 's') for a in MATCH_CROPS[crop])
            if crop == 'bell pepper' and (re.search(r'black pepper|peppercorn', title) or
                    (re.search(r'\bchili\b|\bchilli\b|hot pepper', title) and
                     not any(contains(title, a) for a in CROPS[crop] if a not in ('pepper','peppers')))):
                continue
            if not crop_in_title and any(c != crop and any(contains(title, a) or contains(title, a + 's') for a in aliases) for c, aliases in CROPS.items()):
                continue
            aliases = DISEASE_ALIASES.get(disease, (disease,))
            if not healthy and not any(contains(text, a) for a in aliases):
                continue
            if any(d != disease and not set(ds).intersection(aliases) and any(contains(title, a) for a in ds)
                   for d, ds in DISEASE_ALIASES.items()):
                continue
            if healthy and any(contains(text, a) for ds in DISEASE_ALIASES.values() for a in ds):
                continue
        treatment_match = any(term in text for term in TREATMENT_TERMS)
        categories = [c for c, terms in CATEGORIES.items() if any(t in text for t in terms)]
        if healthy:
            categories = [c for c in categories if c in ('Fertilizer & Nutrition', 'Prevention & Best Practices')]
            if re.search(r'disease treatment|fungicide|pesticide|bactericide|blight|rot|wilt|scab|mildew|virus', title):
                continue
        if not categories:
            # A named crop and condition are enough for a disease overview;
            # do not require arbitrary treatment keywords or infer treatment type.
            if not healthy:
                categories = ['Disease Overview']
            else:
                continue
        if treatment_focus and not healthy and treatment_match and not any(c in categories for c in ('Organic Treatment','Chemical Treatment','Prevention & Best Practices')):
            categories.insert(0, 'Treatment & Disease Management')
        thumbs = snippet.get('thumbnails', {})
        thumb = next((thumbs[k].get('url', '') for k in ('high','medium','default') if k in thumbs), '')
        parsed = urlparse(thumb)
        if parsed.scheme != 'https' or parsed.hostname not in ('i.ytimg.com', 'img.youtube.com'):
            continue
        lang = snippet.get('defaultAudioLanguage', snippet.get('defaultLanguage', ''))
        educational = snippet.get('channelId') in trusted
        affiliation_hint = any(term in clean(snippet.get('channelTitle', '')) for term in ('extension', 'university', 'agricultural research'))
        score = 30 + (35 if healthy or any(contains(text, a) for a in aliases) else 0) + 15 + (10 if educational else 5 if affiliation_hint else 0) + 5 * (lang.split('-')[0] == language) + 5 * bool(snippet.get('description'))
        if search_context is not None:
            score = min(100, (30 if crop and crop_match(title) else 20) +
                        (35 if disease and any(contains(title,a) for a in aliases) else 25 if disease else 15) +
                        10 * any(t in text for t in search_context['intent']) +
                        (10 if educational else 5 if affiliation_hint else 0) +
                        5 * (lang.split('-')[0] == language) + 5 * bool(snippet.get('description')))
        output[vid] = {'videoId': vid, 'title': snippet.get('title', ''), 'channelTitle': snippet.get('channelTitle', ''),
            'thumbnail': thumb, 'publishedAt': snippet.get('publishedAt', ''),
            'duration': item.get('contentDetails', {}).get('duration', ''), 'categories': categories,
            'category': categories[0], 'language': lang or 'unknown', 'sourceRecognized': educational,
            'relevanceScore': score, 'treatmentRelevant':bool(treatment_match and not healthy), 'url': 'https://www.youtube.com/watch?v=' + vid}
    return sorted(output.values(), key=lambda v: (v['publishedAt'], v['relevanceScore']) if newest else (v.get('treatmentRelevant', False), v['relevanceScore'], v['publishedAt']) if treatment_focus else (v['relevanceScore'], v['publishedAt']), reverse=True)[:12 if newest else 9]


def recommendation_identity(crop, disease, language, newest=False, scientific_name=''):
    identity_text = f'latest:v3:{language}' if newest else f'v10:{crop}:{disease}:{scientific_name}:{language}:{settings.YOUTUBE_MAX_SEARCHES}'
    return hashlib.sha256(identity_text.encode()).hexdigest()


def recommendations(crop, disease, language, newest=False, refresh=False, scientific_name=''):
    identity = recommendation_identity(crop, disease, language, newest, scientific_name)
    key = 'videos:' + identity
    stored = cache().get(key)
    if stored is not None and not (refresh and stored.get('videos') == []):
        if 'error' in stored:
            raise YouTubeError(stored['error'])
        return stored
    if not cache().add('lock:' + identity, True, timeout=90):
        raise YouTubeError('loading', 202)
    try:
        videos = []
        matched_disease = disease
        match_scope = 'general_condition' if not crop and not newest else 'exact_condition'
        treatment_focus = not newest and 'healthy' not in disease
        for index in range(1 if newest else settings.YOUTUBE_MAX_SEARCHES):
            search_language = language if index == 0 else 'en'
            if index and len(videos) >= 3:
                break
            day = time.strftime('%Y-%m-%d', time.gmtime())
            budget = 'searches:' + day
            cache().add(budget, 0, timeout=172800)
            if cache().incr(budget) > settings.YOUTUBE_DAILY_SEARCH_LIMIT:
                raise YouTubeError('quota_exceeded')
            search_disease = broader_condition(disease) if index and not videos else None
            from .video_search import CONDITION_NAMES
            # If an exact/alternate disease search has no results, use the final
            # search for same-crop management. Result metadata labels this as
            # general crop management rather than implying an exact match.
            general_management = bool(crop and index and not videos and not search_disease and
                                      'healthy' not in disease)
            search_disease = search_disease or disease
            log.info('YouTube search issued language=%s', search_language)
            found = api('search', {'part':'snippet', 'type':'video', 'q': 'plant disease treatment' if newest else f'{crop} general disease management prevention' if general_management else query(crop, search_disease, search_language, alternative=bool(index), scientific_name=scientific_name),
                'maxResults':25 if newest else 15, 'videoEmbeddable':'true', 'safeSearch':'strict', 'order':'date' if newest else 'relevance',
                'relevanceLanguage':search_language})
            ids = list(dict.fromkeys(i.get('id', {}).get('videoId', '') for i in found.get('items', [])))
            ids = [i for i in ids if re.fullmatch(r'[A-Za-z0-9_-]{11}', i)]
            if ids:
                metadata = api('videos', {'part':'snippet,contentDetails,status', 'id':','.join(ids)})
                if general_management:
                    from .video_search import CONDITIONS
                    # Keep broad crop-health lessons, not videos dedicated to a
                    # different named disease. Description mentions are allowed in
                    # a broad overview, but are not claims of an exact match.
                    other_names = set(CONDITION_NAMES) | set(CONDITIONS.get(crop, ()))
                    other_names.update(a for ds in DISEASE_ALIASES.values() for a in ds)
                    broad_items = [item for item in metadata.get('items', []) if not any(
                        contains(clean(item.get('snippet', {}).get('title','')), name)
                        for name in other_names if name != disease)]
                    context = {'intent': ('management','prevention')}
                    candidates = rank(broad_items, crop, '', language, search_context=context, treatment_focus=True)
                    candidates = [v for v in candidates if v['treatmentRelevant']]
                    if candidates:
                        matched_disease = 'general disease management'
                        match_scope = 'crop_management'
                else:
                    candidates = rank(metadata.get('items', []), crop, search_disease, language, newest=newest,
                                      treatment_focus=treatment_focus,
                                      disease_terms=(scientific_name,) if not crop else ())
                if candidates and search_disease != disease:
                    matched_disease = search_disease
                    match_scope = 'broader_condition'
                merged = {v['videoId']: v for v in videos + candidates}
                videos = sorted(merged.values(), key=lambda v: (v['publishedAt'], v['relevanceScore']) if newest else (v.get('treatmentRelevant', False), v['relevanceScore'], v['publishedAt']) if treatment_focus else (v['relevanceScore'], v['publishedAt']), reverse=True)[:12 if newest else 9]
        result = {'crop':crop.title() if crop else '', 'cropIdentified':bool(crop),
                  'disease':disease.title(), 'language':language,
                  'diagnosisConfirmed':False, 'videos':videos,
                  'fallbackLanguage': 'en' if videos and search_language != language else None,
                  'matchScope':match_scope, 'matchedDisease':matched_disease.title()}
        if crop == 'general plant':
            result['matchScope'] = 'general_care'
            result['matchedDisease'] = 'Healthy Plant Care'
        if treatment_focus:
            result['recommendationFocus'] = 'treatment'
            result['treatmentVideoCount'] = sum(v['treatmentRelevant'] for v in videos)
        if newest:
            result['feed'] = 'latest'
        cache().set(key, result, timeout=(settings.YOUTUBE_FEED_CACHE_TTL if newest else settings.YOUTUBE_CACHE_TTL) if videos else 300)
        return result
    except YouTubeError as exc:
        cache().set(key, {'error':exc.code}, timeout=300 if exc.code in ('quota_exceeded','invalid_credentials','api_disabled','not_configured') else 30)
        raise
    finally:
        cache().delete('lock:' + identity)


def _recommendations_request(request):
    # Ignore forwarding headers: these can be forged unless a trusted proxy sanitizes them.
    address = request.META.get('REMOTE_ADDR', 'unknown')
    bucket = 'rate:' + hashlib.sha256(f'{address}:{int(time.time() // 60)}'.encode()).hexdigest()
    cache().add(bucket, 0, timeout=120)
    if cache().incr(bucket) > settings.YOUTUBE_RATE_LIMIT:
        response = JsonResponse({'error':'rate_limited'}, status=429)
        response['Retry-After'] = '60'
        return response
    try:
        if request.resolver_match and request.resolver_match.url_name == 'youtube_search':
            from .video_search import search
            response = JsonResponse(search(request.GET.get('q',''),request.GET.get('language','en')))
            response['Cache-Control'] = 'no-store'
            return response
        if request.GET.get('feed') == 'latest':
            language = request.GET.get('language', 'en')
            if language not in ('en', 'hi', 'gu'):
                raise ValueError('Supported languages: en, hi, gu.')
            response = JsonResponse(recommendations('', '', language, newest=True))
            response['Cache-Control'] = 'no-store'
            return response
        if 'q' in request.GET:
            crop, disease, language = parse_search(request.GET.get('q',''), request.GET.get('crop',''), request.GET.get('language','en'))
        else:
            crop, disease, language = normalize(request.GET.get('crop',''), request.GET.get('disease',''), request.GET.get('language','en'))
        scientific_name = normalize_scientific_name(request.GET.get('scientific_name',''))
        log.info('YouTube recommendations validated crop=%s disease=%s language=%s', crop, disease, language)
        data = recommendations(crop, disease, language, refresh=True, scientific_name=scientific_name) if request.GET.get('refresh') == '1' else recommendations(crop, disease, language, scientific_name=scientific_name)
        from django.core import signing
        data = dict(data, exportToken=signing.dumps(data,salt='diagnosis-report-videos',compress=True))
        response = JsonResponse(data)
    except ValueError as exc:
        response = JsonResponse({'error':'invalid_prediction', 'message':str(exc)}, status=400)
    except YouTubeError as exc:
        response = JsonResponse({'error':exc.code}, status=exc.status)
    response['Cache-Control'] = 'no-store'
    return response


@require_GET
def youtube_recommendations(request):
    try:
        return _recommendations_request(request)
    except Exception as exc:
        # Never expose a debug traceback with request headers or local credentials.
        log.error('YouTube recommendation failure type=%s', type(exc).__name__)
        return JsonResponse({'error':'service_unavailable'}, status=503)


class YouTubeResultSecurityMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path == '/user/result/' and 'Content-Security-Policy' not in response:
            # Existing inline Bootstrap/template scripts still work. No iframe player.
            response['Content-Security-Policy'] = "object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
        return response
