"""Website language selection using Django's safe redirect and cookie handling."""
from django.conf import settings
from django.http import HttpResponseBadRequest
from django.views.decorators.http import require_POST
from django.views.i18n import set_language


@require_POST
def set_website_language(request):
    if request.POST.get('language') not in dict(settings.LANGUAGES):
        return HttpResponseBadRequest('Unsupported website language.')
    return set_language(request)
