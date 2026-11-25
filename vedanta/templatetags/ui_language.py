"""Small server-side interface catalog; user/model text is never machine translated."""
import re
from django import template
from django.utils.translation import get_language
from vedanta.interface_translations import TEXT

register = template.Library()


def translate_ui(value):
    if value is None:
        return ''
    source = ''.join((str(value), ''))  # Strip SafeString status before output escaping.
    language = (get_language() or 'en').split('-')[0]
    if language not in ('hi','gu'):
        return source
    key = re.sub(r'\s+',' ',source).strip()
    numbered=re.fullmatch(r'(\d+\. )(.*)',key)
    if numbered:
        return numbered[1]+TEXT.get(numbered[2],(numbered[2],numbered[2]))[0 if language=='hi' else 1]
    return TEXT.get(key,(source,source))[0 if language=='hi' else 1]


register.filter('ui',translate_ui)
register.simple_tag(translate_ui,name='ui')


@register.filter
def disease_label(value):
    """Use the same cached disease-name translation as result and report views."""
    source = translate_ui(value)
    if source != str(value) or (get_language() or 'en').split('-')[0] == 'en':
        return source
    from vedanta.guidance_localization import localized_guidance
    data = localized_guidance({'disease_name': str(value)})
    return data.get('display_disease_name', source)


@register.simple_tag
def ui_catalog():
    language = (get_language() or 'en').split('-')[0]
    return {key: pair[0 if language=='hi' else 1] for key,pair in TEXT.items()} if language in ('hi','gu') else {}

@register.filter
def admin_action(value):
    from vedanta.admin_interface_translations import ACTION_LABELS
    return translate_ui(ACTION_LABELS.get(value,str(value).replace('_',' ').capitalize()))
