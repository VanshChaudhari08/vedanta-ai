"""Shared, database-backed platform preferences and default website language."""
from django.conf import settings
from django.db import OperationalError,ProgrammingError
from .models import PlatformSettings

class PlatformSettingsMiddleware:
    def __init__(self,get_response):self.get_response=get_response
    def __call__(self,request):
        if request.path.startswith('/static/') or request.path=='/favicon.ico':return self.get_response(request)
        try:request.platform_settings=PlatformSettings.load()
        except (OperationalError,ProgrammingError):request.platform_settings=PlatformSettings()
        if not request.COOKIES.get(settings.LANGUAGE_COOKIE_NAME):
            request.COOKIES[settings.LANGUAGE_COOKIE_NAME]=request.platform_settings.default_language
        return self.get_response(request)

def platform_context(request):
    return {'platform_settings':getattr(request,'platform_settings',PlatformSettings())}
