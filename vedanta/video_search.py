"""Treatment-page vocabulary and live search; never an unofficial YouTube API."""
import hashlib
import json
import re
import time
import unicodedata

from django.conf import settings
from . import youtube as yt

# Curated crop/condition terms, including classes listed in ai_engine.py model metadata.
CONDITIONS = {
    'tomato': ('early blight', 'late blight', 'bacterial spot', 'septoria leaf spot',
               'leaf mold', 'leaf mould', 'leaf mold disease', 'target spot', 'yellow leaf curl virus', 'mosaic virus'),
    'potato': ('early blight', 'late blight'),
    'bell pepper': ('bacterial spot',),
    'apple': ('rust', 'scab', 'black rot'),
    'banana': ('panama disease', 'sigatoka', 'bunchy top'),
    'corn': ('common rust', 'gray leaf spot', 'northern leaf blight'),
    'groundnut': ('early leaf spot', 'late leaf spot', 'rust'),
    'grape': ('black rot', 'downy mildew', 'powdery mildew'),
    'peach': ('bacterial spot',), 'strawberry': ('leaf scorch',),
    'chilli': ('leaf curl', 'bacterial spot', 'anthracnose'),
}
SEARCH_CROPS = {**yt.CROPS,
    'bell pepper': yt.MATCH_CROPS['bell pepper'],
    'corn': yt.CROPS['corn'] + ('maize',),
    'groundnut': yt.CROPS['groundnut'] + ('peanut',),
}
TOPICS = ('treatment', 'symptoms', 'prevention', 'organic management')
GENERIC_CONDITIONS = ('blight', 'rust', 'leaf spot', 'leaf curl', 'black rot', 'mildew', 'wilt', 'anthracnose')
CONDITION_NAMES = set(GENERIC_CONDITIONS) | set(yt.DISEASE_ALIASES) | {d for ds in CONDITIONS.values() for d in ds}
INTENT_WORDS = ('organic', 'chemical', 'treatment', 'symptoms', 'prevention', 'management', 'nutrition', 'fertilizer', 'care', 'healthy')


def vocabulary():
    return {
        'crops': [{'name':c.title(), 'aliases':list(aliases), 'diseases':list(CONDITIONS.get(c, ()))}
                  for c, aliases in SEARCH_CROPS.items()],
        'diseases': sorted(CONDITION_NAMES), 'topics':list(TOPICS),
        'diseaseAliases': {name:list(aliases) for name, aliases in yt.DISEASE_ALIASES.items()},
    }


def parse(text, language='en'):
    if language not in ('en','hi','gu'):
        raise ValueError('Supported languages: en, hi, gu.')
    if len(text) > 160:
        raise ValueError('Search must be at most 160 characters.')
    text = yt.clean(text)
    if not all(c.isalnum() or c.isspace() or unicodedata.category(c).startswith('M') or c in '()' for c in text):
        raise ValueError('Enter plant, disease and treatment words without search operators.')
    empty = {'query':text, 'crop':'', 'disease':'', 'intent':(), 'language':language, 'incomplete':True}
    if len(text) < settings.YOUTUBE_SEARCH_MIN_LENGTH:
        return empty
    crops = {c for c, aliases in SEARCH_CROPS.items() if any(yt.contains(text,a) for a in aliases)}
    if len(crops) > 1:
        raise ValueError('Search one crop at a time.')
    crop = next(iter(crops), '')
    remainder = text
    if crop:
        for alias in sorted(SEARCH_CROPS[crop], key=len, reverse=True):
            remainder = re.sub(r'(?<!\w)' + re.escape(alias) + r'(?!\w)', ' ', remainder)
    aliases = {d:(d,) for d in CONDITION_NAMES}
    aliases.update(yt.DISEASE_ALIASES)
    matches = [(a,d) for d, ds in aliases.items() for a in ds if yt.contains(remainder,a)]
    # Keep explicit phrases, not generic aliases nested inside a longer match.
    # e.g. common rust must not become an ambiguous leaf-rust/rust query.
    phrases = {a for a,_ in matches if not any(a != other and a in other for other,_ in matches)}
    specific = {next((d for a,d in matches if a == phrase and d == phrase),
                     next(d for a,d in matches if a == phrase)) for phrase in phrases}
    if len(specific) > 1:
        raise ValueError('Search one condition at a time, or use a broader disease name.')
    disease = next(iter(specific), '')
    intents = tuple(i for i in INTENT_WORDS if yt.contains(text, i))
    # Reduce filler and incomplete organ words while retaining real disease terms.
    significant = re.sub(r'\b(?:leaf|leaves|diseases?|plant|plants|videos?|how|to|for|of|on|in)\b', ' ', remainder)
    for term in INTENT_WORDS + ('control',):
        significant = re.sub(r'(?<!\w)' + term + r'(?!\w)', ' ', significant)
    significant = yt.clean(significant)
    if significant and not disease:
        # Do not spend quota on a partially typed condition or a crop prefix.
        if any(d.startswith(significant) for d in CONDITION_NAMES) or any(i.startswith(significant) for i in INTENT_WORDS + ('disease','leaf disease','leaf diseases')):
            return {**empty, 'crop':crop}
        if not crop:
            return empty
        # Unknown, complete condition names still need exact metadata matching.
        disease = significant
    if not crop and not disease and not intents:
        return empty
    # A broad crop query means disease information, not a healthy diagnosis.
    canonical = ' '.join(filter(None, (crop, disease, ' '.join(intents))))
    return {'query':canonical, 'crop':crop, 'disease':disease, 'intent':intents,
            'language':language, 'incomplete':False}


def search(text, language='en'):
    context = parse(text, language)
    base = {'query':context['query'], 'crop':context['crop'].title(), 'disease':context['disease'].title(),
            'language':language, 'diagnosisConfirmed':False, 'videos':[], 'incomplete':context['incomplete']}
    if context['incomplete']:
        return base
    identity = hashlib.sha256(('live:v3:' + json.dumps(context,sort_keys=True)).encode()).hexdigest()
    key = 'videos:' + identity
    stored = yt.cache().get(key)
    if stored is not None:
        if 'error' in stored:
            raise yt.YouTubeError(stored['error'])
        return stored
    if not yt.cache().add('lock:' + identity,True,90):
        raise yt.YouTubeError('loading',202)
    try:
        budget = 'searches:' + time.strftime('%Y-%m-%d',time.gmtime())
        yt.cache().add(budget,0,172800)
        if yt.cache().incr(budget) > settings.YOUTUBE_DAILY_SEARCH_LIMIT:
            raise yt.YouTubeError('quota_exceeded')
        yt.log.info('YouTube live search issued language=%s',language)
        # Query fields are validated and normalized, never arbitrary client URLs.
        terms = ' '.join(filter(None, (context['crop'] or 'plant', context['disease'] or 'disease',
                                      ' '.join(context['intent']) or 'identification management')))
        found = yt.api('search',{'part':'snippet','type':'video','q':terms,'maxResults':15,
            'safeSearch':'strict','order':'relevance','videoEmbeddable':'true','relevanceLanguage':language})
        ids = list(dict.fromkeys(i.get('id',{}).get('videoId','') for i in found.get('items',[])))
        ids = [i for i in ids if re.fullmatch(r'[A-Za-z0-9_-]{11}',i)]
        if ids:
            items = yt.api('videos',{'part':'snippet,contentDetails,status','id':','.join(ids)}).get('items',[])
            base['videos'] = yt.rank(items,context['crop'],context['disease'],language, search_context=context)
        yt.cache().set(key,base,settings.YOUTUBE_CACHE_TTL)
        return base
    except yt.YouTubeError as exc:
        yt.cache().set(key,{'error':exc.code},300 if exc.code in ('quota_exceeded','invalid_credentials','api_disabled','not_configured') else 30)
        raise
    finally:
        yt.cache().delete('lock:' + identity)
